"""Loopback-only HTTP server for the review UI.

Defences: binds to 127.0.0.1 only; secret link -> HttpOnly SameSite=Strict cookie; per-run CSRF header on every POST;
Host and Origin checks (DNS-rebinding / cross-site requests); strict CSP with per-response nonce; JSON-only API;
size-limited bodies; no wildcard CORS; generic 500s (no stack traces to the browser).
"""
import hmac
import html
import json
import os
import re
import secrets
import sys
import threading
import traceback
from pathlib import Path
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

from .lifetime import PageWatch
from .page import render_page
from .runner import RunService
from .service import ApiError, ReviewService
from .settings import SettingsStore

MAX_BODY = 64 * 1024
_PAGE_ID = re.compile(r"[A-Za-z0-9_-]{8,64}\Z")
_ID = r"[0-9a-f]{64}"
# \Z, not $: a "$" also matches just before a trailing newline, and these patterns decide what may reach a file name and a header
_ROUTE_ONE = re.compile(rf"^/api/proposals/({_ID})\Z")
_ROUTE_ACT = re.compile(rf"^/api/proposals/({_ID})/(approve|reject|check)\Z")
_ROUTE_DOWNLOAD = re.compile(r"^/api/run/download/([0-9]{8}T[0-9]{6}Z-[0-9a-f]{6})/([a-z_.]+)\Z")
_ROUTE_EXCEL = re.compile(r"^/api/run/excel/([0-9]{8}T[0-9]{6}Z-[0-9a-f]{6})\.xlsx\Z")
_ROUTE_SAV = re.compile(r"^/api/run/sav/([0-9]{8}T[0-9]{6}Z-[0-9a-f]{6})\.sav\Z")
_ROUTE_METRIC = re.compile(r"^/api/run/metrics/([0-9]{8}T[0-9]{6}Z-[0-9a-f]{6})/(?:([A-Za-z0-9_-]{1,80})\.csv|(all)\.zip)\Z")


def _header_value(value):
    """A header value never carries a control character: a line break would end the header and let what follows be read as another one
    (HTTP response splitting). Percent-encoding turns any control character (and any non-ASCII one) into %XX, so a line break can never reach
    the wire, while everything a real value contains (letters, digits and  space ! # $ & ' ( ) * + , / : ; = ? @ [ ] " - _ . ~) is left as it is.
    Today every value is built from checked names; this keeps it true if a future one is not."""
    return quote(str(value), safe=" !#$&'()*+,/:;=?@[]\"")
COOKIE = "dp_session"


class ReviewServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Linux/macOS SO_REUSEADDR only lets a restart reuse a port in TIME_WAIT. On Windows it lets a SECOND server bind a
    # port that is already being served, so the printed link silently talks to the wrong process (401 on every try).
    allow_reuse_address = os.name != "nt"

    def __init__(self, addr, service, token, csrf, verbose=False, runner=None, settings=None):
        self.service, self.token, self.csrf, self.verbose, self.runner = service, token, csrf, verbose, runner
        self.settings = settings
        self.watch = PageWatch()            # which pages are open; only the Mac app (no window of its own) acts on it
        super().__init__(addr, Handler)
        self.port = self.server_address[1]
        self.allowed_hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    def settings_info(self):
        import platform
        import duckdb
        from .. import __version__
        from ..policy import POLICIES
        runner = self.runner
        return {"version": __version__, "python": platform.python_version(), "duckdb": duckdb.__version__,
                "system": f"{platform.system()} {platform.release()}", "frozen": bool(getattr(sys, "frozen", False)),
                "workdir": str(runner.workdir) if runner else "", "folders": [str(d) for d in runner.data_dirs] if runner else [],
                "policies": {p.name: {"max_file_mb": p.max_file_bytes // 1024 ** 2, "max_memory_gb": p.max_memory_bytes // 1024 ** 3,
                                      "max_stream_gb": p.max_stream_bytes // 1024 ** 3, "mask_pii": p.mask_pii} for p in POLICIES.values()}}

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/?t={self.token}"


class Handler(BaseHTTPRequestHandler):
    server_version = "datapipe-review"
    sys_version = ""
    timeout = 15                      # a client that declares a body and never sends it must not hold a thread forever

    # ------------------------------------------------------------ plumbing
    def log_message(self, fmt, *args):
        if self.server.verbose:
            sys.stderr.write("review: " + (fmt % args) + "\n")

    def _headers(self, ctype, extra=None, csp="default-src 'none'; frame-ancestors 'none'"):
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", csp)
        for k, v in (extra or {}).items():
            self.send_header(k, _header_value(v))

    def _send(self, status, body: bytes, ctype, extra=None, csp="default-src 'none'; frame-ancestors 'none'"):
        self.send_response(status)
        self._headers(ctype, extra, csp)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status, obj):
        self._send(status, json.dumps(obj).encode(), "application/json; charset=utf-8")

    def _error(self, status, message):
        self._json(status, {"error": message})

    def _host_ok(self):
        return (self.headers.get("Host") or "") in self.server.allowed_hosts

    def _authed(self):
        raw = self.headers.get("Cookie")
        if not raw:
            return False
        try:
            jar = SimpleCookie(raw)
        except Exception:
            return False
        morsel = jar.get(COOKIE)
        return bool(morsel) and hmac.compare_digest(morsel.value.encode(), self.server.token.encode())

    # ------------------------------------------------------------ GET
    def do_GET(self):
        try:
            if not self._host_ok():
                return self._error(421, "unexpected Host header")
            url = urlsplit(self.path)
            if url.path == "/":
                supplied = parse_qs(url.query).get("t", [""])[0]
                if supplied and hmac.compare_digest(supplied.encode(), self.server.token.encode()):
                    return self._redirect_with_cookie(parse_qs(url.query).get("go", [""])[0])
                if not self._authed():
                    return self._send(401, b"Open the link printed by 'datapipe review' to use this page.\n",
                                      "text/plain; charset=utf-8")
                nonce = secrets.token_urlsafe(16)
                fixed = self.server.service.fixed_reviewer or ""
                shown = self.server.settings.get() if self.server.settings else {}
                theme, language = shown.get("theme", "system"), shown.get("language", "system")
                page = render_page(nonce, self.server.csrf, html.escape(fixed, quote=True), theme, language)
                csp = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                       "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
                return self._send(200, page.encode(), "text/html; charset=utf-8", csp=csp)
            if not self._authed():
                return self._error(401, "not authenticated")
            if url.path.startswith("/api/run/"):
                return self._run_get(url)
            if url.path in ("/api/settings", "/api/settings/audit"):
                return self._settings_get(url.path)
            if url.path == "/api/proposals":
                return self._json(200, self.server.service.list_proposals())
            m = _ROUTE_ONE.match(url.path)
            if m:
                return self._json(200, self.server.service.get(m.group(1)))
            return self._error(404, "not found")
        except ApiError as exc:
            self._error(exc.status, exc.message)
        except ConnectionError:
            self.close_connection = True              # the page was reloaded or closed before the answer was out: nobody is left to tell
        except Exception:
            self._internal()

    def _run_get(self, url):
        runner = self.server.runner
        if runner is None:
            return self._error(404, "not found")
        if url.path == "/api/run/options":
            return self._json(200, runner.options())
        if url.path == "/api/run/status":
            return self._json(200, runner.status())
        if url.path == "/api/run/result":
            return self._json(200, runner.result(parse_qs(url.query).get("run", [""])[0]))
        if url.path == "/api/run/preview":
            return self._json(200, runner.preview(parse_qs(url.query).get("run", [""])[0]))
        m = _ROUTE_METRIC.match(url.path)
        if m:
            run_id, name, zipped = m.groups()
            if zipped:
                body = runner.metrics_zip(run_id)
                return self._send(200, body, "application/zip",
                                  {"Content-Disposition": f'attachment; filename="{runner.download_name(run_id, "zip")}"'})
            body = runner.metric_csv(run_id, name)
            return self._send(200, body, "text/csv; charset=utf-8",
                              {"Content-Disposition": f'attachment; filename="{runner.download_name(run_id, "metric", name)}"'})
        m = _ROUTE_EXCEL.match(url.path)
        if m:
            return self._send(200, runner.excel(m.group(1)), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                              {"Content-Disposition": f'attachment; filename="{runner.download_name(m.group(1), "excel")}"'})
        m = _ROUTE_SAV.match(url.path)
        if m:
            return self._send(200, runner.sav(m.group(1)), "application/x-spss-sav",
                              {"Content-Disposition": f'attachment; filename="{runner.download_name(m.group(1), "sav")}"'})
        m = _ROUTE_DOWNLOAD.match(url.path)
        if m:
            path, ctype = runner.download_path(m.group(1), m.group(2))
            return self._send_file(path, ctype, runner.download_name(m.group(1), "file", m.group(2)))
        return self._error(404, "not found")

    def _settings_get(self, path):
        if self.server.settings is None:
            return self._error(404, "not found")
        if path == "/api/settings":
            return self._json(200, {"settings": self.server.settings.get(), "info": self.server.settings_info(),
                                    "llm_key": self.server.settings.llm_key_status(),      # saved or not: never the key itself
                                    "llm": self.server.settings.llm_connection()})
        from ..audit import AuditLog
        ok, n, msg = AuditLog(self.server.settings.path.parent / "audit.jsonl").verify()
        return self._json(200, {"ok": ok, "records": n, "message": msg})

    def _send_file(self, path, ctype, download_name):
        """Stream a file (a cleaned dataset can be hundreds of MB, so never read it into memory)."""
        size = path.stat().st_size
        self.send_response(200)
        self._headers(ctype, {"Content-Disposition": f'attachment; filename="{download_name}"'})
        self.send_header("Content-Length", str(size))
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as fh:
            while True:
                block = fh.read(1024 * 1024)
                if not block:
                    break
                self.wfile.write(block)

    def _redirect_with_cookie(self, go=None):
        self.send_response(303)
        self._headers("text/plain; charset=utf-8", {
            "Location": "/#/run" if go == "run" else "/",
            "Set-Cookie": f"{COOKIE}={self.server.token}; HttpOnly; SameSite=Strict; Path=/"})
        self.send_header("Content-Length", "0")
        self.end_headers()

    # ------------------------------------------------------------ POST
    def _slurp(self):
        """Read the declared body (bounded) before any check, so an early 4xx never closes the socket with unread
        bytes - on Windows that sends a reset that can destroy the response. Validation still happens afterwards."""
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return b""
        if length <= 0 or length > 2 * MAX_BODY:
            return b""
        try:
            return self.rfile.read(length)
        except OSError:
            return b""

    def do_POST(self):
        try:
            raw = self._slurp()
            if not self._host_ok():
                return self._error(421, "unexpected Host header")
            if not self._authed():
                return self._error(401, "not authenticated")
            origin = self.headers.get("Origin")
            if origin is not None and origin not in {f"http://{h}" for h in self.server.allowed_hosts}:
                return self._error(403, "cross-origin request refused")
            supplied = self.headers.get("X-DataPipe-CSRF") or ""
            if not hmac.compare_digest(supplied.encode(), self.server.csrf.encode()):
                return self._error(403, "missing or wrong CSRF token")
            if not (self.headers.get("Content-Type") or "").lower().startswith("application/json"):
                return self._error(415, "JSON body required")
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                return self._error(411, "Content-Length required")
            if length < 0 or length > MAX_BODY:
                return self._error(413, "request too large")
            try:
                payload = json.loads(raw or b"null")
            except ValueError:
                return self._error(400, "body is not valid JSON")
            path = urlsplit(self.path).path
            if path in ("/api/page/alive", "/api/page/bye"):
                page_id = payload.get("id") if isinstance(payload, dict) else None
                if not isinstance(page_id, str) or not _PAGE_ID.match(page_id):
                    return self._error(400, "invalid request")
                (self.server.watch.alive if path.endswith("alive") else self.server.watch.bye)(page_id)
                return self._json(200, {"ok": True})
            if path == "/api/quit":
                if self.server.runner is not None and self.server.runner.busy():
                    return self._error(409, "a run is in progress; wait for it to finish, then stop datapipe")
                self._json(200, {"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()          # after the answer is out; shutdown() waits for the loop
                return
            if path == "/api/settings" and self.server.settings is not None:
                return self._json(200, {"settings": self.server.settings.update(payload)})
            if path == "/api/settings/llm-key" and self.server.settings is not None:
                return self._json(200, {"llm_key": self.server.settings.set_llm_key(payload)})
            if path == "/api/settings/llm-key/clear" and self.server.settings is not None:
                return self._json(200, {"llm_key": self.server.settings.clear_llm_key()})
            if path in ("/api/settings/llm", "/api/settings/llm/clear", "/api/settings/llm/check") and self.server.settings is not None:
                store = self.server.settings
                return self._json(200, {"/api/settings/llm": store.save_llm_connection, "/api/settings/llm/check": store.check_llm_connection,
                                        "/api/settings/llm/clear": lambda _payload: store.clear_llm_connection()}[path](payload))
            if path in ("/api/run/start", "/api/run/draft-schema", "/api/run/check", "/api/run/sample", "/api/run/add-file", "/api/run/forget-files", "/api/run/open-folder",
                        "/api/run/save-schema", "/api/run/signoff", "/api/run/table", "/api/run/deck", "/api/run/form") \
                    and self.server.runner is not None:
                runner = self.server.runner
                action = {"/api/run/start": runner.start, "/api/run/draft-schema": runner.draft_schema, "/api/run/check": runner.check,
                          "/api/run/add-file": runner.add_file, "/api/run/forget-files": runner.forget_files, "/api/run/open-folder": runner.open_folder,
                          "/api/run/save-schema": runner.save_schema, "/api/run/table": runner.table, "/api/run/deck": runner.deck, "/api/run/form": runner.form, "/api/run/signoff": lambda p: runner.sign_off(p, self.server.service.fixed_reviewer),
                          "/api/run/sample": lambda _payload: runner.make_sample()}[path]
                return self._json(200, action(payload))
            if path == "/api/proposals" and self.server.runner is not None:         # a new mapping proposal; the lists it picks from are the runner's
                return self._json(200, self.server.runner.create_proposal(payload))
            m = _ROUTE_ACT.match(path)
            if not m:
                return self._error(404, "not found")
            pid, action = m.groups()
            svc = self.server.service
            handler = {"approve": svc.approve, "reject": svc.reject, "check": svc.check_manual}[action]
            return self._json(200, handler(pid, payload))
        except ApiError as exc:
            self._error(exc.status, exc.message)
        except ConnectionError:
            self.close_connection = True              # the page was reloaded or closed before the answer was out: nobody is left to tell
        except Exception:
            self._internal()

    def _internal(self):
        traceback.print_exc(file=sys.stderr)          # details stay in the server log
        try:
            self._error(500, "internal error")
        except Exception:
            pass

    def _method_not_allowed(self):
        self._error(405, "method not allowed")

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _method_not_allowed


def make_server(workdir, *, port=0, extra_dirs=(), reviewer=None, token=None, verbose=False, data_dirs=(), config_dirs=()):
    settings = SettingsStore(Path(workdir).resolve())
    runner = RunService(workdir, data_dirs=data_dirs, config_dirs=config_dirs, settings=settings)
    service = ReviewService(workdir, extra_dirs=extra_dirs, fixed_reviewer=reviewer, data_dirs=data_dirs, sources=runner.data_paths)
    return ReviewServer(("127.0.0.1", port), service, token or secrets.token_urlsafe(24),
                        secrets.token_urlsafe(24), verbose=verbose, runner=runner, settings=settings)
