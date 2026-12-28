"""'Run a file' logic behind the web UI - no HTTP in here, so it is unit-testable.

The browser never sends a path: it picks from lists this module builds from folders the user named, and every pick is
checked against a fresh scan of those folders. One run at a time (a run can use gigabytes of RAM). Results are read back
from the run folder, so a finished run can be reopened later.
"""
import base64
import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from ..analyze import AnalysisError, _check_single_select, _run_query, build_engine, load_analysis
from ..errors import AuditError, DataPipeError
from ..identity import clean_name
from ..ingest import SAV_SUFFIXES, XLS_SUFFIXES, XLSX_SUFFIXES, read_source
from ..audit import AuditLog, default_actor
from ..llm.heuristic import HeuristicProvider
from ..mapping import propose_mapping
from ..pipeline import RUN_ID_RE, STREAM_AUTO_BYTES, _formula_risk, run_pipeline, signoff
from ..policy import POLICIES, get_policy
from ..schema import draft_schema, load_schema, schema_from_dict
from .. import deck, formout, savout
from ..tables import column_kinds, make_table
from . import filedialog, workbook
from .service import ApiError
from .settings import SettingsStore

MAX_METRIC_CHECKS = 12              # metrics files tested against the chosen schema before a run
MAX_PICKED = 20                    # files the person chose from anywhere that the app remembers, newest first
RECENT_FILE = "recent-files.json"  # in the work folder: just the paths, so the list is still there after a restart
DATA_SUFFIXES = {".csv", ".tsv", ".jsonl", ".json", ".sql", *XLSX_SUFFIXES, *XLS_SUFFIXES, *SAV_SUFFIXES}
DOWNLOADS = {"clean.csv": "text/csv; charset=utf-8", "quarantine.csv": "text/csv; charset=utf-8",
             "report.md": "text/markdown; charset=utf-8", "result.json": "application/json; charset=utf-8",
             "issues.json": "application/json; charset=utf-8"}
MAX_LISTED = 300
MAX_CONFIG_BYTES = 2_000_000
MAX_METRIC_ROWS = 200
PREVIEW_ROWS, PREVIEW_COLUMNS, PREVIEW_CELL = 20, 40, 80      # how much of the cleaned data the page shows: a taste, never the whole file


def _kind_of_json(path):
    """'schema' | 'analysis' | 'proposal' | None for a small JSON file."""
    try:
        if path.stat().st_size > MAX_CONFIG_BYTES:
            return None
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    if isinstance(doc.get("metrics"), list):
        return "analysis"
    if isinstance(doc.get("columns"), list) and isinstance(doc.get("name"), str):
        return "schema"
    if "proposal_sha256" in doc:
        return "proposal"
    return None


def _rel_size(n):
    return f"{n / 1024 ** 2:.1f} MB" if n >= 1024 ** 2 else f"{max(1, n // 1024)} KB"


def _open_in_file_manager(path):
    """Show a folder in the system's file manager (Explorer, Finder, ...). OSError when this machine has none."""
    if sys.platform == "win32":
        os.startfile(str(path))                                 # only exists on Windows
        return
    if sys.platform == "darwin":
        command = ["open", str(path)]
    else:
        tool = shutil.which("xdg-open")
        if not tool:
            raise OSError("no file manager is available")
        command = [tool, str(path)]
    child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=child.wait, daemon=True).start()     # reaped when it ends, so no zombie and no warning


class RunService:
    def __init__(self, workdir, data_dirs=(), config_dirs=(), settings=None, chooser=None, opener=None):
        self.workdir = Path(workdir).resolve()
        self.settings = settings or SettingsStore(self.workdir)
        self.data_dirs = [Path(d).resolve() for d in data_dirs]
        self.config_dirs = [self.workdir / "schemas"] + [Path(d).resolve() for d in list(config_dirs) + list(data_dirs)]
        self._lock = threading.Lock()
        self._proposing = threading.Lock()                     # one proposal at a time: each reads its whole file into memory
        self._job = {"state": "idle"}
        self._chooser = chooser or filedialog.choose_file      # the native window; tests pass a stand-in
        self._opener = opener or _open_in_file_manager         # shows a folder; tests pass a stand-in
        self._can_browse = filedialog.available() if chooser is None else True
        self._dialog_open = threading.Lock()
        self._picked = self._load_recent()                     # files the person chose from anywhere, oldest first (the last one is the newest)

    # ------------------------------------------------------------ the files the person chose, remembered between runs of the app
    def _load_recent(self):
        """The saved paths. A missing, damaged or hand-edited file means fewer paths, never an error. Whether a file still exists is
        not decided here: a file on a USB stick that is not plugged in is hidden until it is back, and every listed file is checked
        again by _scan like any other."""
        try:
            doc = json.loads((self.workdir / RECENT_FILE).read_text(encoding="utf-8"))
            raw = doc["files"]
        except (OSError, ValueError, KeyError, TypeError):
            return []
        out = []
        for entry in raw[:200] if isinstance(raw, list) else []:
            if not isinstance(entry, str) or not entry or len(entry) > 1000 or "\0" in entry:
                continue
            path = Path(entry)
            if path.is_absolute() and path.suffix.lower() in DATA_SUFFIXES and path not in out:
                out.append(path)
        return out[-MAX_PICKED:]

    def _save_recent(self):
        """Caller holds the lock. Written whole and replaced in one step, so a crash cannot leave half a file. Failing to save
        costs only the memory between runs, so it is not an error for the person."""
        try:
            self.workdir.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.workdir, suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps({"files": [str(p) for p in self._picked]}, indent=1) + "\n")
                os.replace(tmp, self.workdir / RECENT_FILE)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
        except OSError:
            pass

    def forget_files(self, payload=None):
        """Empty the list of chosen files. Only the list: the files themselves are not touched."""
        with self._lock:
            n = len(self._picked)
            self._picked.clear()
            self._save_recent()
        return {"forgotten": n}

    # ------------------------------------------------------------ listing
    def _scan(self):
        data, schemas, analyses = [], [], []
        seen, count = set(), 0

        def add(path, where, as_data, chosen=False):
            nonlocal count
            if path.is_symlink() or not path.is_file() or path.suffix.lower() not in DATA_SUFFIXES:
                return
            if path.name.startswith("~$"):                     # Excel's lock file, there while the workbook of the same name is open
                return
            count += 1
            st = path.stat()
            item = {"id": self._id_of(path), "name": path.name, "where": where,
                    "size": _rel_size(st.st_size), "bytes": st.st_size, "_path": path,
                    "chosen": chosen, "folder": (path.parent.name or str(path.parent)) if chosen else ""}
            kind = _kind_of_json(path) if path.suffix.lower() == ".json" else None
            if kind == "schema":
                schemas.append(item)
            elif kind == "analysis":
                analyses.append(item)
            elif kind == "proposal":
                return
            elif as_data:
                data.append(item)

        listed = set()
        for d in self.config_dirs + self.data_dirs:
            if not d.is_dir() or d in seen:
                continue
            seen.add(d)
            for path in sorted(d.iterdir()):
                if count >= MAX_LISTED:
                    break
                listed.add(path)
                add(path, d.name or str(d), d in self.data_dirs)
        with self._lock:
            picked = list(reversed(self._picked))              # newest first
        for path in picked:                                    # chosen by the person, possibly outside every folder above
            if path not in listed:
                add(path, "chosen by you", True, chosen=True)
        return data, schemas, analyses

    @staticmethod
    def _public(items):
        return [{"id": x["id"], "name": x["name"], "where": x["where"], "size": x["size"], "bytes": x["bytes"],
                 "chosen": x["chosen"], "folder": x["folder"]} for x in items]

    def data_paths(self):
        """Every data file the lists offer (the data folders and the files chosen from anywhere). The review looks here for the file a
        proposal was made from, so that a column can be re-chosen on a proposal made from a file that is in no data folder."""
        return [x["_path"] for x in self._scan()[0]]

    def options(self):
        data, schemas, analyses = self._scan()
        gb = 1024 ** 3
        return {"files": self._public(data), "schemas": self._public(schemas), "analyses": self._public(analyses),
                "policies": [{"name": p.name, "max_file_mb": p.max_file_bytes // 1024 ** 2, "mask_pii": p.mask_pii,
                              "needs_signoff": p.require_signoff, "max_memory_gb": round(p.max_memory_bytes / gb, 2)}
                             for p in POLICIES.values()],
                "stream_above_mb": STREAM_AUTO_BYTES // 1024 ** 2, "can_browse": self._can_browse,
                "chosen_count": len(self._picked), "max_chosen": MAX_PICKED,
                "default_actor": default_actor(), "recent": self.recent(), "workdir": str(self.workdir),
                "folders": [str(d) for d in self.data_dirs if d.is_dir()], "settings": self.settings.get()}

    # ------------------------------------------------------------ a file from anywhere on this computer
    def add_file(self, payload):
        """Add one file the person points at. Either a typed/pasted full path, or (no path given) the native file window.
        The file then gets an id like every other listed file; running still takes only ids, never a path."""
        if not isinstance(payload, dict):
            raise ApiError(400, "invalid request")
        typed = payload.get("path")
        if typed is None:
            path = self._ask_window()
            if path is None:
                return {"added": None}                         # cancelled: not an error
        else:
            if not isinstance(typed, str) or not typed.strip() or len(typed) > 1000 or "\0" in typed:
                raise ApiError(400, "type or paste the full path of a file")
            path = Path(typed.strip().strip('"'))
        if not path.is_absolute():
            raise ApiError(400, "use the full path, starting with the drive letter (for example C:\\Users\\you\\file.csv)")
        if path.is_symlink() or not path.is_file():
            raise ApiError(400, "that is not a regular file on this computer")
        if path.suffix.lower() not in DATA_SUFFIXES:
            raise ApiError(400, "only " + ", ".join(sorted(DATA_SUFFIXES)) + " files can be used")
        path = path.resolve()
        if path.suffix.lower() == ".json" and _kind_of_json(path) == "proposal":
            raise ApiError(400, "that file does not look like a data, schema or metrics file")
        with self._lock:
            if path in self._picked:
                self._picked.remove(path)
            self._picked.append(path)                          # the newest goes last
            del self._picked[:-MAX_PICKED]
            self._save_recent()
        data, schemas, analyses = self._scan()
        for kind, items in (("file", data), ("schema", schemas), ("analysis", analyses)):
            item = next((x for x in items if x["_path"] == path), None)
            if item:
                return {"added": {"kind": kind, "id": item["id"], "name": item["name"]}}
        raise ApiError(400, "that file does not look like a data, schema or metrics file")

    def _ask_window(self):
        if not self._can_browse:
            raise ApiError(409, "no file window is available on this computer; paste the full path instead")
        if not self._dialog_open.acquire(blocking=False):
            raise ApiError(409, "a file window is already open; look for it behind this page")
        try:
            return self._chooser()
        except filedialog.DialogUnavailable as exc:
            self._can_browse = False
            raise ApiError(409, str(exc))
        finally:
            self._dialog_open.release()

    @staticmethod
    def _pick(items, ident, what):
        for x in items:
            if x["id"] == ident:
                return x["_path"]
        raise ApiError(400, f"choose a {what} from the list")

    # ------------------------------------------------------------ results
    def _runs_dir(self):
        return self.workdir / "runs"

    def recent(self, limit=8):
        out = []
        d = self._runs_dir()
        if not d.is_dir():
            return out
        for run in sorted((p for p in d.iterdir() if RUN_ID_RE.match(p.name)), reverse=True)[:limit]:
            f = run / "result.json"
            try:
                doc = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            out.append({"run_id": run.name, "status": doc.get("status"), "file": (doc.get("source") or {}).get("name"),
                        "counts": doc.get("counts"), "signoff": self._signoff_of(run)})
        return out

    def result(self, run_id):
        if not RUN_ID_RE.match(run_id or ""):
            raise ApiError(404, "run not found")
        run = self._runs_dir() / run_id
        try:
            doc = json.loads((run / "result.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ApiError(404, "run not found")
        metrics = {}
        for name, m in ((doc.get("results") or {}).get("metrics") or {}).items():
            metrics[name] = {"columns": m["columns"], "rows": [[("" if v is None else str(v)) for v in r] for r in m["rows"][:MAX_METRIC_ROWS]],
                             "total_rows": len(m["rows"])}
        recon = (doc.get("results") or {}).get("reconciliation") or {}
        files = [n for n in DOWNLOADS if (run / n).is_file()]
        survey = (doc.get("results") or {}).get("survey") or {}
        return {"run_id": run_id, "status": doc.get("status"), "reasons": doc.get("reasons") or [],
                "warnings": doc.get("warnings") or [], "counts": doc.get("counts"), "source": (doc.get("source") or {}).get("name"),
                "policy": (doc.get("policy") or {}).get("name"), "actor": doc.get("actor"),
                "outputs": doc.get("outputs"), "metrics": metrics, "results_sha256": doc.get("results_sha256"),
                "reconciliation": {"checks": recon.get("checks"), "mismatches": len(recon.get("mismatches") or [])},
                "files": files, "excel": workbook.possible(run), "sav": savout.possible(run), "folder": str(run), "signoff": self._signoff_of(run), "profile": (doc.get("results") or {}).get("profile"),
                "weight_column": survey.get("weight_column"), "labels": {k: v.get("label") for k, v in (survey.get("labels") or {}).items() if v.get("label")},
                "designs": [{"id": self._id_of(p), "name": p.name} for p in self._designs()],
                "kinds": column_kinds(doc) if (doc.get("outputs") or {}).get("clean_csv") and (run / "clean.csv").is_file() else {}}

    @staticmethod
    def _signoff_of(run):
        """Who signed this run off and when, or None."""
        try:
            doc = json.loads((run / "signoff.json").read_text(encoding="utf-8"))
            return {"reviewer": str(doc["reviewer"]), "ts": str(doc["ts"]), "note": str(doc.get("note", "")),
                    "same_person": bool(doc.get("same_person"))}
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def sign_off(self, payload, fixed_reviewer=None):
        """What `datapipe signoff` does, for a person who has only this page: the same function, so the same rules (a name, unchanged results,
        once per run) and the same audit record."""
        run_id = payload.get("run") if isinstance(payload, dict) else None
        if not isinstance(run_id, str) or not RUN_ID_RE.match(run_id):
            raise ApiError(404, "run not found")
        reviewer, note = fixed_reviewer or payload.get("reviewer"), payload.get("note", "")
        if not isinstance(reviewer, str) or not clean_name(reviewer) or len(reviewer) > 80:
            raise ApiError(400, "enter your name (1-80 characters)")
        if not isinstance(note, str) or len(note) > 500:
            raise ApiError(400, "the note must be text of at most 500 characters")
        try:
            signoff(self.workdir, run_id, reviewer, note)
        except AuditError as exc:
            raise ApiError(500, str(exc)[:300])
        except DataPipeError as exc:
            raise ApiError(409, str(exc)[:300])
        return {"signoff": self._signoff_of(self._runs_dir() / run_id)}

    def preview(self, run_id):
        """The first rows of the cleaned data, to look at on the page. Only the start of the file is read (it can be gigabytes), cells
        and columns are cut to a sensible size, and the rows are exactly what is in clean.csv, so a masked column is masked here too."""
        if not RUN_ID_RE.match(run_id or ""):
            raise ApiError(404, "run not found")
        run = self._runs_dir() / run_id
        path = run / "clean.csv"
        if path.is_symlink() or not path.is_file():
            raise ApiError(404, "this run has no cleaned data")
        try:
            with open(path, encoding="utf-8-sig", newline="") as fh:
                reader = csv.reader(fh)
                header = next(reader, [])
                rows = []
                for row in reader:
                    rows.append([c[:PREVIEW_CELL] for c in row[:PREVIEW_COLUMNS]])
                    if len(rows) >= PREVIEW_ROWS:
                        break
        except (OSError, UnicodeError, csv.Error):
            raise ApiError(409, "the cleaned data could not be read for a preview")
        try:
            total = int(((json.loads((run / "result.json").read_text(encoding="utf-8")).get("counts")) or {}).get("valid"))
        except (OSError, ValueError, TypeError):
            total = None
        return {"columns": [c[:PREVIEW_CELL] for c in header[:PREVIEW_COLUMNS]], "rows": rows, "total_rows": total,
                "all_columns": len(header), "policy": self._policy_of(run)}

    @staticmethod
    def _policy_of(run):
        try:
            return (json.loads((run / "result.json").read_text(encoding="utf-8")).get("policy") or {}).get("name")
        except (OSError, ValueError):
            return None

    def open_folder(self, payload):
        """Open a run's folder in the file manager. Takes a run id, never a path: the folder is always one of this app's own."""
        run_id = payload.get("run") if isinstance(payload, dict) else None
        if not isinstance(run_id, str) or not RUN_ID_RE.match(run_id):
            raise ApiError(404, "run not found")
        folder = self._runs_dir() / run_id
        if folder.is_symlink() or not folder.is_dir():
            raise ApiError(404, "run not found")
        try:
            self._opener(folder)
        except OSError:
            raise ApiError(409, "the folder could not be opened here; its path is shown on the page")
        return {"opened": True}

    def download_name(self, run_id, kind, name=None):
        """The file name a download is offered under (it goes into a response header). It is built only from names this app holds: the run's
        folder name as the file system lists it, and either the fixed table of downloadable files or the metric names that run recorded. The
        text of the request is only ever used to FIND one of those, never copied into the name, so no request can put its own characters there.
        kind: "file" (a name from DOWNLOADS), "metric" (one metric as CSV), "zip" (all metrics) or "excel" (the whole result as a workbook) or "sav" (the cleaned data for SPSS)."""
        runs = self._runs_dir()
        run = next((entry.name for entry in (runs.iterdir() if runs.is_dir() else ())
                    if RUN_ID_RE.match(entry.name) and entry.name == run_id and entry.is_dir() and not entry.is_symlink()), None)
        if run is None:
            raise ApiError(404, "run not found")
        if kind == "zip":
            return f"{run}-metrics.zip"
        if kind == "sav":
            return f"{run}-clean.sav"
        if kind == "excel":
            return f"{run}-result.xlsx"
        if kind == "file":
            own = next((key for key in DOWNLOADS if key == name), None)
            if own is not None:
                return f"{run}-{own}"
            raise ApiError(404, "not found")
        own = next((key for key in self._metrics(run) if key == name), None)
        if own is not None and isinstance(own, str):
            return f"{run}-{own}.csv"
        raise ApiError(404, "metric not found")

    def download_path(self, run_id, name):
        if not RUN_ID_RE.match(run_id or "") or name not in DOWNLOADS:
            raise ApiError(404, "not found")
        path = self._runs_dir() / run_id / name
        if path.is_symlink() or not path.is_file():
            raise ApiError(404, "not found")
        return path, DOWNLOADS[name]

    # ------------------------------------------------------------ metrics as CSV (opens in Excel / Numbers)
    def _metrics(self, run_id):
        if not RUN_ID_RE.match(run_id or ""):
            raise ApiError(404, "run not found")
        try:
            doc = json.loads((self._runs_dir() / run_id / "result.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ApiError(404, "run not found")
        return (doc.get("results") or {}).get("metrics") or {}

    @staticmethod
    def _csv_bytes(metric):
        """UTF-8 with a byte-order mark (Excel on Windows otherwise garbles non-ASCII text). Numbers are written exactly;
        text that a spreadsheet would run as a formula gets a leading apostrophe."""
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(metric["columns"])
        for row in metric["rows"]:
            w.writerow(["" if v is None else ("'" + v if isinstance(v, str) and _formula_risk(v) else v) for v in row])
        return ("\ufeff" + buf.getvalue()).encode("utf-8")

    def metric_csv(self, run_id, name):
        metrics = self._metrics(run_id)
        if name not in metrics:
            raise ApiError(404, "metric not found")
        return self._csv_bytes(metrics[name])

    def metrics_zip(self, run_id):
        metrics = self._metrics(run_id)
        if not metrics:
            raise ApiError(404, "this run has no metrics")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, metric in metrics.items():
                z.writestr(f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name)[:80]}.csv", self._csv_bytes(metric))
        return out.getvalue()

    def sav(self, run_id):
        """The cleaned data as an SPSS file (datapipe/savout.py), made when it is asked for."""
        if not RUN_ID_RE.match(run_id or "") or not (self._runs_dir() / run_id / "result.json").is_file():
            raise ApiError(404, "run not found")
        try:
            return savout.build(self._runs_dir() / run_id)
        except DataPipeError as exc:
            raise ApiError(409, str(exc)[:300])
        except (OSError, ValueError, csv.Error):
            raise ApiError(409, "the SPSS file could not be made from this run")

    def excel(self, run_id):
        if not RUN_ID_RE.match(run_id or ""):
            raise ApiError(404, "run not found")
        run = self._runs_dir() / run_id
        if (run / "clean.csv").is_symlink() or not workbook.possible(run):
            raise ApiError(404, "this run has no cleaned data, or too much of it for an Excel file")
        try:
            return workbook.build(run)
        except workbook.TooBig as exc:
            raise ApiError(409, str(exc))
        except (OSError, ValueError, csv.Error):
            raise ApiError(409, "the Excel file could not be made from this run")

    def table(self, payload):
        """One analyst's table of a finished run (datapipe/tables.py). The request names a run and columns; every one of them is looked up."""
        if not isinstance(payload, dict) or not isinstance(payload.get("run"), str) or not RUN_ID_RE.match(payload["run"]):
            raise ApiError(404, "run not found")
        run = self._runs_dir() / payload["run"]
        try:
            doc = json.loads((run / "result.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ApiError(404, "run not found")
        try:
            return make_table(run, doc, payload.get("kind"), payload.get("column"), payload.get("by"), payload.get("value"), payload.get("weight"))
        except DataPipeError as exc:
            raise ApiError(400, str(exc)[:300])
        except (OSError, csv.Error, UnicodeError):
            raise ApiError(409, "the cleaned data could not be read")

    def _designs(self):
        """Presentations in the data folders that can lend a deck its design."""
        found = []
        for d in self.data_dirs:
            if d.is_dir():
                found += [p for p in sorted(d.glob("*.pptx"))[:50] if p.is_file() and not p.is_symlink() and not p.name.startswith("~$")]
        return found

    def deck(self, payload):
        """The chosen tables of a finished run as a PowerPoint file (datapipe/deck.py), sent back inside the answer."""
        if not isinstance(payload, dict) or not isinstance(payload.get("run"), str) or not RUN_ID_RE.match(payload["run"]):
            raise ApiError(404, "run not found")
        run = self._runs_dir() / payload["run"]
        try:
            doc = json.loads((run / "result.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ApiError(404, "run not found")
        template = None
        if payload.get("design"):
            chosen = next((p for p in self._designs() if self._id_of(p) == payload["design"]), None)
            if chosen is None:
                raise ApiError(400, "choose a design from the list")
        try:
            if payload.get("design"):
                with open(chosen, "rb") as fh:
                    template = fh.read(deck.MAX_TEMPLATE_BYTES + 1)
            data = deck.from_run(run, doc, payload.get("tables"), language="uk" if payload.get("language") == "uk" else "en", template=template)
        except DataPipeError as exc:
            raise ApiError(400, str(exc)[:300])
        except (OSError, csv.Error, UnicodeError):
            raise ApiError(409, "the cleaned data could not be read")
        return {"name": f"{run.name}.pptx", "data": base64.b64encode(data).decode("ascii")}

    def form(self, payload):
        """An empty Excel form for a schema from the list (datapipe/formout.py), sent back inside the answer."""
        if not isinstance(payload, dict):
            raise ApiError(400, "invalid request")
        _, schemas, _ = self._scan()
        path = self._pick(schemas, str(payload.get("schema", "")), "schema")
        try:
            data = formout.build(load_schema(path), language="uk" if payload.get("language") == "uk" else "en")
        except DataPipeError as exc:
            raise ApiError(400, str(exc)[:300])
        return {"name": f"{path.stem}-form.xlsx", "data": base64.b64encode(data).decode("ascii")}

    # ------------------------------------------------------------ starting
    def busy(self):
        """Is there work that stopping the program would cut off (a run, or a mapping proposal being made)?"""
        with self._lock:
            running = self._job["state"] == "running"
        return running or self._proposing.locked()

    def status(self):
        with self._lock:
            job = dict(self._job)
        if job["state"] == "running":
            job["elapsed"] = int(time.time() - job["started"])
        job.pop("started", None)
        return job

    def start(self, payload):
        if not isinstance(payload, dict):
            raise ApiError(400, "invalid request")
        data, schemas, analyses = self._scan()
        file = self._pick(data, str(payload.get("file", "")), "file")
        schema = self._pick(schemas, str(payload.get("schema", "")), "schema")
        analysis = self._pick(analyses, str(payload.get("analysis", "")), "metrics file") if payload.get("analysis") else None
        policy = payload.get("policy")
        if not isinstance(policy, str) or policy not in POLICIES:                    # a list or object is unhashable: refuse it, do not crash on it
            raise ApiError(400, "choose a policy")
        actor = payload.get("actor")
        if not isinstance(actor, str) or len(actor) > 80:
            raise ApiError(400, "enter your name (1-80 characters)")
        actor = clean_name(actor) or default_actor()
        with self._lock:
            if self._job["state"] == "running":
                raise ApiError(409, "a run is already in progress; wait for it to finish (one at a time keeps memory use predictable)")
            self._job = {"state": "running", "started": time.time(), "file": file.name}
        limits = self.settings.get()
        threading.Thread(target=self._work, args=(file, schema, analysis, policy, actor, limits), daemon=True).start()
        return {"state": "running"}

    def _work(self, file, schema, analysis, policy, actor, limits=None):
        limits = limits or {}
        try:
            res = run_pipeline(file, workdir=self.workdir, policy_name=policy, schema_path=schema, analysis_path=analysis, actor=actor,
                               max_file_mb=limits.get("max_file_mb"), max_memory_gb=limits.get("max_memory_gb"))
            outcome = {"state": "done", "file": file.name, "run_id": res.run_id}
        except DataPipeError as exc:
            outcome = {"state": "error", "file": file.name, "error": str(exc)[:400]}
        except Exception as exc:
            outcome = {"state": "error", "file": file.name, "error": f"unexpected internal error ({type(exc).__name__}); see the terminal"}
        with self._lock:
            self._job = outcome

    # ------------------------------------------------------------ does this schema fit this file?
    @staticmethod
    def _header(path):
        """Column names of a CSV/TSV file from its first line only (cheap even for a 1 GB file), or of an Excel sheet; None for other formats."""
        if path.suffix.lower() in SAV_SUFFIXES:
            from ..sav import read_header as sav_header
            try:
                return sav_header(path, max_bytes=get_policy("low").max_file_bytes)
            except (OSError, DataPipeError):
                return None
        if path.suffix.lower() in XLS_SUFFIXES:
            from ..xls import read_header as xls_header
            low = get_policy("low")
            try:
                return xls_header(path, max_bytes=low.max_file_bytes, max_memory_bytes=low.max_memory_bytes)
            except (OSError, DataPipeError):
                return None
        if path.suffix.lower() in XLSX_SUFFIXES:
            from ..xlsx import read_header
            low = get_policy("low")
            try:
                return read_header(path, max_bytes=low.max_file_bytes, max_memory_bytes=low.max_memory_bytes)
            except (OSError, DataPipeError):
                return None                                    # the run itself says what is wrong with the file
        if path.suffix.lower() not in (".csv", ".tsv"):
            return None
        try:
            with open(path, encoding="utf-8-sig", errors="replace", newline="") as fh:
                first = fh.readline()
        except OSError:
            return None
        counts = {d: first.count(d) for d in ",;\t|"}
        delim = max(counts, key=counts.get) if max(counts.values()) > 0 else ","
        try:
            return [h.strip() for h in next(csv.reader([first], delimiter=delim))]
        except (csv.Error, StopIteration):
            return None

    @staticmethod
    def _metrics_problem(schema, spec, policy):
        """None when every metric of the file can be set up against the schema's columns, else which metric cannot and why.
        Each query runs on an EMPTY table with the schema's columns (as the real run would build it, with personal columns left out
        when the policy masks them), so nothing is read from the person's data. Only a missing column or table, or SQL that does not
        parse, counts: that is a mismatch the run would stop on. Anything else is not our business here."""
        con, _ = build_engine(schema, [], policy)
        try:
            for m in spec.metrics:
                try:
                    _check_single_select(con, m.sql)
                    _run_query(con, m.sql)
                except AnalysisError as exc:
                    text = str(exc)
                    if "Binder Error" in text or "Catalog Error" in text or "does not parse" in text:
                        col = re.search(r'Referenced column "([^"]{1,80})" not found', text)
                        col = col.group(1) if col else None
                        return {"metric": str(m.name)[:80], "column": col,
                                "hidden": bool(col and col in {c.name for c in schema.columns}),      # the schema has it, the policy keeps it out
                                "message": text[:200]}
        finally:
            con.close()
        return None

    def _check_metrics(self, schemas, analyses, payload):
        """Does the chosen metrics file fit the chosen schema, and which other one does? None until a schema is chosen."""
        schema_item = next((s for s in schemas if s["id"] == str(payload.get("schema", ""))), None)
        if schema_item is None or not analyses:
            return None
        policy_name = payload.get("policy")
        policy = POLICIES[policy_name] if isinstance(policy_name, str) and policy_name in POLICIES else get_policy("business")
        try:
            schema = load_schema(schema_item["_path"])
        except DataPipeError:
            return None
        problems = {}
        for item in analyses[:MAX_METRIC_CHECKS]:
            try:
                problems[item["id"]] = self._metrics_problem(schema, load_analysis(item["_path"]), policy)
            except DataPipeError:
                continue                                                   # a metrics file that cannot even be read is not offered
        chosen_id = str(payload.get("analysis", ""))
        chosen = {"id": chosen_id, "ok": problems[chosen_id] is None, **(problems[chosen_id] or {})} if chosen_id in problems else None
        fitting = [a for a in analyses if a["id"] in problems and problems[a["id"]] is None]
        twin = "analysis_" + schema_item["name"][len("schema_"):] if schema_item["name"].startswith("schema_") else None
        best = next((a for a in fitting if a["name"] == twin), None) or (fitting[0] if fitting else None)
        return {"chosen": chosen, "best": {"id": best["id"], "name": best["name"]} if best else None}

    def check(self, payload):
        """Compare the file's header with each schema: how many schema columns the file has, which required ones are missing,
        and which schema fits best; and whether the chosen metrics file fits the chosen schema. Statistics and column names of
        the schema only - no file values."""
        if not isinstance(payload, dict):
            raise ApiError(400, "invalid request")
        data, schemas, analyses = self._scan()
        metrics = self._check_metrics(schemas, analyses, payload)           # needs the schema, not the file
        if not str(payload.get("file", "")):
            return {"known": False, "metrics": metrics}
        file = self._pick(data, str(payload.get("file", "")), "file")
        header = self._header(file)
        if header is None:
            return {"known": False, "metrics": metrics}
        have = set(header)
        fits = []
        for item in schemas:
            try:
                sch = load_schema(item["_path"])
            except DataPipeError:
                continue
            cols = sch.columns
            missing = [c.name for c in cols if c.src not in have]
            required_missing = [c.name for c in cols if c.required and c.src not in have]
            known = {c.src for c in cols}
            fits.append({"id": item["id"], "name": item["name"], "schema_columns": len(cols), "matched": len(cols) - len(missing),
                         "missing_required": required_missing[:12], "missing_required_count": len(required_missing),
                         "extra_in_file": sum(1 for h in header if h not in known)})
        fits.sort(key=lambda f: (f["missing_required_count"], -f["matched"], f["extra_in_file"], "-DRAFT" in f["name"], f["name"]))   # on a tie, a reviewed schema beats a machine draft
        by_id = {f["id"]: f for f in fits}
        chosen = by_id.get(str(payload.get("schema", "")))
        best = fits[0] if fits else None
        return {"known": True, "file_columns": len(header), "chosen": chosen, "best": best, "metrics": metrics}

    # ------------------------------------------------------------ a fake file to try the app with
    def make_sample(self):
        from ..sample import generate
        folders = [d for d in self.data_dirs if d.is_dir()]
        if not folders:
            raise ApiError(409, "there is no data folder to put the sample file in")
        target, n = folders[0], 1
        out = target / "buyers_sample.csv"
        while out.exists():
            n += 1
            out = target / f"buyers_sample-{n}.csv"
        try:
            rows, _ = generate(out, mb=2)
        except OSError as exc:
            raise ApiError(409, f"could not write the sample file: {exc.strerror or exc}")
        data, _, _ = self._scan()
        item = next((x for x in data if x["name"] == out.name), None)
        return {"name": out.name, "id": item["id"] if item else "", "rows": rows}

    # ------------------------------------------------------------ drafting a schema
    def draft_schema(self, payload):
        if not isinstance(payload, dict):
            raise ApiError(400, "invalid request")
        data, _, _ = self._scan()
        file = self._pick(data, str(payload.get("file", "")), "file")
        low = get_policy("low")
        try:
            tbl = read_source(file, max_bytes=low.max_file_bytes, max_memory_bytes=low.max_memory_bytes)
            schema, findings = draft_schema(tbl, file.stem)
        except DataPipeError as exc:
            raise ApiError(400, str(exc)[:300])
        out = self.workdir / "schemas" / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', file.stem)[:60] or 'schema'}-DRAFT.json"
        self._write_schema(out, schema)
        return {"saved_as": str(out), "id": self._id_of(out), "name": out.name, "columns": len(schema.columns), "findings": findings}

    @staticmethod
    def _id_of(path):
        return hashlib.sha256(str(path).encode()).hexdigest()[:16]

    @staticmethod
    def _write_schema(path, schema):
        """Whole or not at all: a run that starts at this moment never reads half a schema."""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps(schema.to_dict(), indent=2) + "\n")
                os.replace(tmp, path)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
        except OSError as exc:
            raise ApiError(409, f"could not save the schema: {exc.strerror or exc}")

    def save_schema(self, payload):
        """The draft after a person has looked at it on the page. Only a draft this app made itself can be changed, and only these four things
        about its own columns; the result is a new schema file (never written over an existing one) and the draft it replaces is removed."""
        if not isinstance(payload, dict) or not isinstance(payload.get("columns"), list):
            raise ApiError(400, "invalid request")
        _, schemas, _ = self._scan()
        draft = self._pick(schemas, str(payload.get("schema", "")), "schema")
        if draft.parent != self.workdir / "schemas" or not draft.name.endswith("-DRAFT.json"):
            raise ApiError(400, "only a draft made on this page can be changed here")
        try:
            doc = load_schema(draft).to_dict()
            by_name = {c["name"]: c for c in doc["columns"]}
            for change in payload["columns"]:
                col = by_name.pop(change["name"])              # each column once; an unknown or repeated name is refused below
                col["type"] = change["type"]
                for key in ("required", "pii", "unique"):
                    col[key] = change[key]
            if by_name:
                raise KeyError
            doc["version"] = 1
            schema = schema_from_dict(doc)
        except (KeyError, TypeError):
            raise ApiError(400, "invalid request")
        except DataPipeError as exc:
            raise ApiError(400, str(exc)[:300])
        stem, n = draft.name[:-len("-DRAFT.json")], 1
        out = draft.with_name(f"{stem}-schema.json")
        while out.exists():
            n += 1
            out = draft.with_name(f"{stem}-schema-{n}.json")
        self._write_schema(out, schema)
        try:
            draft.unlink()
        except OSError:
            pass                                               # a draft that stays behind is only untidy
        return {"id": self._id_of(out), "name": out.name, "saved_as": str(out)}

    # ------------------------------------------------------------ a mapping proposal, from the lists
    def create_proposal(self, payload):
        """What `datapipe map` does, from the lists: the built-in offline matcher guesses which file column is which schema column,
        every guess is checked against the file's real values, and the proposal is saved in <work folder>/mappings for a second person
        to review. Nothing leaves this computer, and the browser sends ids from the lists, never a path."""
        if not isinstance(payload, dict):
            raise ApiError(400, "invalid request")
        data, schemas, _ = self._scan()
        file = self._pick(data, str(payload.get("file", "")), "file")
        schema = self._pick(schemas, str(payload.get("schema", "")), "schema")
        policy_name = payload.get("policy")
        if not isinstance(policy_name, str) or policy_name not in POLICIES:          # not text at all (a list is unhashable) is the same refusal, not a crash
            raise ApiError(400, "choose a policy")
        actor = payload.get("actor")
        if not isinstance(actor, str) or len(actor) > 80:
            raise ApiError(400, "enter your name (1-80 characters)")
        actor = clean_name(actor) or default_actor()
        limits = self.settings.get()
        if not self._proposing.acquire(blocking=False):
            raise ApiError(409, "a proposal is already being created; wait for it to finish")
        try:
            try:
                policy = get_policy(policy_name).with_limits(limits.get("max_file_mb"), limits.get("max_memory_gb"))
                target = load_schema(schema)
                table = read_source(file, max_bytes=policy.max_file_bytes, max_memory_bytes=policy.max_memory_bytes)
                proposal = propose_mapping(table, target, HeuristicProvider(), policy, input_name=file.name, actor=actor,
                                           audit=AuditLog(self.workdir / "audit.jsonl"))
            except AuditError as exc:
                raise ApiError(500, str(exc)[:300])
            except DataPipeError as exc:
                raise ApiError(400, str(exc)[:300])
            out = self.workdir / "mappings" / f"mapping-{proposal['proposal_sha256'][:10]}.json"
            try:
                out.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=out.parent, suffix=".tmp")
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as fh:
                        fh.write(json.dumps(proposal, indent=2) + "\n")
                    os.replace(tmp, out)                       # whole or not at all: the review never sees half a proposal
                finally:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
            except OSError as exc:
                raise ApiError(409, f"could not save the proposal: {exc.strerror or exc}")
        finally:
            self._proposing.release()
        return {"id": proposal["proposal_sha256"], "name": file.name, "actor": actor, "summary": proposal["summary"],
                "required_unmapped": sum(1 for u in proposal["unmapped_targets"] if u["required"])}
