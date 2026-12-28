"""Orchestration: ingest -> schema -> validate -> analyze -> report, with policy gates and audit at every step."""
import csv
import hashlib
import json
import os
import re
import traceback
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from . import __version__
from .analyze import AnalysisSpec, load_analysis, run_analysis
from .audit import AuditLog, default_actor
from .errors import DataPipeError
from .identity import clean_name, same_person
from .ingest import ScanInfo, read_source
from .outputs import clean_cell as _clean_cell, csv_safe as _csv_safe, file_sha256 as _file_sha256
from .outputs import formula_risk as _formula_risk, write_quarantine_files
from .policy import get_policy
from .schema import compare_columns, infer_schema, load_schema
from .stream import StreamBackend
from .validate import Validated, validate

STREAM_MODES = ("auto", "always", "never")
STREAM_AUTO_BYTES = 100 * 1024 * 1024      # CSV files above this are streamed (memory stays flat); smaller ones are loaded
RUN_ID_RE = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{6}\Z")      # ASCII digits only (\d also matches other scripts) and \Z, not $ (which allows a trailing newline)
EXIT_CODES = {"COMPLETED": 0, "COMPLETED_WITH_WARNINGS": 0, "PENDING_SIGNOFF": 0,
              "FAILED": 1, "BLOCKED": 2, "NEEDS_SCHEMA_CONFIRMATION": 3}


@dataclass
class RunResult:
    status: str
    run_id: str
    run_dir: Path
    reasons: list = field(default_factory=list)
    document: dict = field(default_factory=dict)

    @property
    def exit_code(self):
        return EXIT_CODES[self.status]


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_of(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


class MemoryBackend:
    """The reference implementation: the whole file is parsed into memory. The streaming backend must give the same results."""
    streaming = False

    def __init__(self, path, run_dir, policy, *, fmt=None, encoding=None, delimiter=None, table=None, records_path=None):
        self.path, self.run_dir, self.policy = path, run_dir, policy
        self.options = dict(fmt=fmt, encoding=encoding, delimiter=delimiter, table=table, records_path=records_path)

    def ingest(self):
        self.tbl = tbl = read_source(self.path, max_bytes=self.policy.max_file_bytes,
                                     max_memory_bytes=self.policy.max_memory_bytes, **self.options)
        return ScanInfo(tbl.format, tbl.columns, len(tbl.rows), len(tbl.structural_issues), tbl.warnings,
                        tbl.source_sha256, tbl.source_bytes)

    def infer_schema(self, name):
        return infer_schema(self.tbl, name=name)

    def validate(self, schema):
        self.schema = schema
        self.vr = vr = validate(self.tbl, schema, self.policy)
        return Validated(vr.rows_total, len(vr.valid_rows), len(vr.quarantined), vr.counts_by_rule())

    def write_quarantine(self):
        write_quarantine_files(self.run_dir, self.tbl.columns, self.schema, self.policy, self.vr.quarantined)

    def analyze(self, schema, spec):
        return run_analysis(schema, self.vr.valid_rows, spec, self.policy, tmp_dir=self.run_dir)

    def write_clean(self, schema):
        """clean.csv: the rows that passed every check, in file order, one column per schema column (schema names,
        canonical values: ISO dates, plain decimals, true/false, empty = missing). PII follows the policy (masked in
        business/regulated). Its SHA-256 goes into result.json and the audit log, and sign-off re-checks it."""
        cols = schema.columns
        path = self.run_dir / "clean.csv"
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow([c.name for c in cols])
            for row in self.vr.valid_rows:
                writer.writerow([_clean_cell(c, row[c.name], self.policy) for c in cols])
        return {"file": path.name, "rows": len(self.vr.valid_rows), "sha256": _file_sha256(path)}

    def cleanup(self):
        pass


def _make_backend(input_path, run_dir, policy, stream, *, fmt, encoding, delimiter, table, records_path, infer):
    if stream not in STREAM_MODES:
        raise DataPipeError(f"stream must be one of {list(STREAM_MODES)}")
    csv_like = fmt == "csv" or (fmt is None and input_path.suffix.lower() in (".csv", ".tsv"))
    try:
        size = input_path.stat().st_size
    except OSError:
        size = 0                                   # the backend reports a missing file in its own words
    if stream == "always" and not csv_like and input_path.is_file():
        raise DataPipeError("streaming only works for CSV and TSV files; use --stream auto or never for this format")
    if csv_like and (stream == "always" or (stream == "auto" and size > STREAM_AUTO_BYTES)):
        return StreamBackend(input_path, run_dir, policy, encoding=encoding, delimiter=delimiter, infer=infer)
    return MemoryBackend(input_path, run_dir, policy, fmt=fmt, encoding=encoding, delimiter=delimiter,
                         table=table, records_path=records_path)


def run_pipeline(input_path, *, workdir, policy_name, schema_path=None, analysis_path=None, fmt=None,
                 encoding=None, delimiter=None, table=None, records_path=None,
                 accept_inferred=False, actor=None, max_file_mb=None, max_memory_gb=None, stream="auto") -> RunResult:
    policy = get_policy(policy_name).with_limits(max_file_mb, max_memory_gb)
    actor = clean_name(actor) or default_actor()
    workdir = Path(workdir)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
    run_dir = workdir / "runs" / run_id
    audit = AuditLog(workdir / "audit.jsonl")
    input_path = Path(input_path)

    doc = {"run_id": run_id, "status": None, "reasons": [], "actor": actor, "policy": policy.as_dict(),
           "engine": {"datapipe": __version__, "duckdb": duckdb.__version__},
           "source": {"name": input_path.name}, "schema": None, "counts": None, "warnings": [],
           "results": None, "results_sha256": None, "outputs": None}

    def finish(status, reasons=()):
        doc["status"] = status
        doc["reasons"] = list(reasons)
        audit_rec = audit.append("run_finished", run_id, {"status": status, "reasons": doc["reasons"],
                                                          "results_sha256": doc["results_sha256"]}, actor)
        doc["audit_head"] = audit_rec["hash"]
        (run_dir / "result.json").write_text(json.dumps(doc, indent=2, default=str) + "\n", encoding="utf-8")
        _write_report(run_dir, doc)
        return RunResult(status, run_id, run_dir, doc["reasons"], doc)

    audit.append("run_started", run_id, {"input": input_path.name, "policy": policy.name,
                                          "max_file_bytes": policy.max_file_bytes, "max_memory_bytes": policy.max_memory_bytes,
                                          "schema_file": Path(schema_path).name if schema_path else None,
                                          "analysis_file": Path(analysis_path).name if analysis_path else None}, actor)
    run_dir.mkdir(parents=True)                       # only after the audit log accepted the run: a refused start leaves no empty folder
    backend = None
    try:
        # ---- ingest
        backend = _make_backend(input_path, run_dir, policy, stream, fmt=fmt, encoding=encoding, delimiter=delimiter,
                                table=table, records_path=records_path, infer=not schema_path and policy.schema_mode != "registered")
        info = backend.ingest()
        doc["source"].update({"format": info.format, "bytes": info.source_bytes, "sha256": info.source_sha256})
        streamed = {"streamed": True} if backend.streaming else {}
        doc["source"].update(streamed)
        doc["warnings"].extend(info.warnings)
        audit.append("ingest_done", run_id, {"format": info.format, "bytes": info.source_bytes,
                                              "sha256": info.source_sha256, "rows": info.n_rows,
                                              "structural_issues": info.n_structural, **streamed}, actor)

        # ---- schema
        if schema_path:
            schema = load_schema(schema_path)
        else:
            if policy.schema_mode == "registered":
                return finish("BLOCKED", ["policy requires a registered, versioned schema (--schema)"])
            schema = backend.infer_schema(input_path.stem)
            (run_dir / "proposed_schema.json").write_text(
                json.dumps(schema.to_dict(), indent=2) + "\n", encoding="utf-8")
            if policy.schema_mode == "confirm" and not accept_inferred:
                doc["schema"] = {"name": schema.name, "inferred": True, "fingerprint": schema.fingerprint()}
                return finish("NEEDS_SCHEMA_CONFIRMATION",
                              ["schema was inferred; review proposed_schema.json, then re-run with --schema "
                               "(or --accept-inferred to accept it as is)"])
            doc["warnings"].append("schema was inferred automatically; PII flags and constraints are guesses")
        doc["schema"] = {"name": schema.name, "version": schema.version, "inferred": schema.inferred,
                         "fingerprint": schema.fingerprint(), "provenance": schema.provenance}

        missing, extra = compare_columns(schema, info.columns)
        audit.append("schema_resolved", run_id, {**doc["schema"], "missing": [c.name for c in missing],
                                                  "extra": extra}, actor)
        missing_required = [c.name for c in missing if c.required]
        if missing_required:
            return finish("BLOCKED", [f"required columns missing from file: {missing_required}"])
        for c in missing:
            doc["warnings"].append(f"optional column {c.name!r} not present in file (treated as empty)")
        if extra:
            if policy.extra_columns == "block":
                return finish("BLOCKED", [f"unexpected columns not in schema (schema drift): {extra}"])
            doc["warnings"].append(f"columns not in schema were ignored: {extra}")

        # ---- what an SPSS file says about its columns: the questions, the words behind codes, the weights. Never for personal columns.
        table_read, survey = getattr(backend, "tbl", None), {}
        if table_read is not None and (table_read.labels or table_read.weight):
            shown = [c for c in schema.columns if not c.pii]
            labels = {c.name: table_read.labels[c.src] for c in shown if c.src in table_read.labels}
            weight = next((c.name for c in shown if c.src == table_read.weight), None)
            survey = {key: value for key, value in (("labels", labels), ("weight_column", weight)) if value}

        # ---- validate
        vr = backend.validate(schema)
        counts = {"rows_total": vr.rows_total, "valid": vr.n_valid,
                  "quarantined": vr.n_quarantined, "issues_by_rule": vr.counts_by_rule()}
        doc["counts"] = counts
        audit.append("validation_done", run_id, counts, actor)
        if vr.n_quarantined:
            backend.write_quarantine()

        reasons = []
        if vr.rows_total == 0:
            reasons.append("file contains no data rows")
        elif not vr.n_valid:
            reasons.append("no valid rows")
        elif vr.n_quarantined and policy.row_errors == "block":
            reasons.append(f"{vr.n_quarantined} row(s) failed validation and this policy allows none")
        elif vr.rows_total and vr.n_quarantined / vr.rows_total > policy.max_error_rate:
            reasons.append(f"error rate {vr.n_quarantined / vr.rows_total:.1%} exceeds policy limit "
                           f"{policy.max_error_rate:.1%}")
        if reasons:
            return finish("BLOCKED", reasons)
        if vr.n_quarantined:
            doc["warnings"].append(f"{vr.n_quarantined} row(s) quarantined and excluded from results")

        # ---- analyze
        spec = load_analysis(analysis_path) if analysis_path else AnalysisSpec(metrics=[])
        results, recon = backend.analyze(schema, spec)
        results["reconciliation"] = recon
        if survey:
            results["survey"] = survey                    # inside the hashed results: what a person signs off covers them
        doc["results"] = results
        doc["results_sha256"] = sha256_of(results)
        audit.append("analysis_done", run_id, {"metrics": [m.name for m in spec.metrics],
                                               "reconciliation_checks": recon["checks"],
                                               "reconciliation_mismatches": len(recon["mismatches"]),
                                               "results_sha256": doc["results_sha256"]}, actor)
        if recon["mismatches"]:
            return finish("BLOCKED", ["independent reconciliation of built-in statistics failed: "
                                      f"{recon['mismatches']}"])

        # ---- cleaned dataset: the valid rows, in file order, typed and normalised (only reached when every check passed)
        clean = backend.write_clean(schema)
        doc["outputs"] = {"clean_csv": clean}
        audit.append("export_done", run_id, {"file": clean["file"], "rows": clean["rows"], "sha256": clean["sha256"]}, actor)

        if policy.require_signoff:
            return finish("PENDING_SIGNOFF", ["under this policy the result has to be checked and confirmed before it is used"])
        return finish("COMPLETED_WITH_WARNINGS" if doc["warnings"] else "COMPLETED")

    except DataPipeError as exc:
        return finish("FAILED", [str(exc)[:300]])
    except MemoryError:
        return finish("FAILED", ["ran out of memory; raise the RAM available, split the file, or lower --max-memory-gb "
                                 "so the run is refused earlier"])
    except Exception as exc:        # a bug or an input nobody predicted: still leave a result and a closed audit record
        if os.environ.get("DATAPIPE_DEBUG"):
            traceback.print_exc()   # off by default: a traceback can quote data values
        return finish("FAILED", [f"unexpected internal error ({type(exc).__name__}); set DATAPIPE_DEBUG=1 and run "
                                 "again to see the details on screen"])
    finally:
        if backend is not None:
            backend.cleanup()


# ------------------------------------------------------------------ outputs
def _scope_lines(doc):
    """What the numbers rest on and what was not checked, so that a report is not read as more than it is."""
    out = ["", "## Checks and limits"]
    counts, results, policy = doc.get("counts"), doc.get("results"), doc.get("policy") or {}
    if counts and results is not None and counts["rows_total"]:
        total, valid, bad = counts["rows_total"], counts["valid"], counts["quarantined"]
        if bad:
            out.append(f"- Coverage: the metrics use {valid:,} of {total:,} rows ({valid / total:.1%}); the {bad:,} quarantined rows are not in them.")
            if bad / total > 0.05:
                out.append("- Look at quarantine.csv before relying on these numbers: more than 5% of the rows were set aside.")
        else:
            out.append(f"- Coverage: all {total:,} rows passed the checks and are in the metrics.")
        recon = results.get("reconciliation") or {}
        if recon.get("checks"):
            out.append(f"- Built-in column statistics were computed twice, in DuckDB and in plain Python: {recon['checks']:,} comparisons, "
                       f"{len(recon.get('mismatches') or [])} disagreements.")
        elif results.get("profile") is None:
            out.append("- Built-in column statistics were not requested by the analysis file, so none were cross-checked.")
        skipped = recon.get("not_checked") or []
        if skipped:
            names = ", ".join(sorted({f"{s['statistic']} of {s['column']}" for s in skipped}))
            out.append(f"- Not cross-checked (too many different values to track): {names}. The other statistics were.")
    if policy:
        action = "refused" if policy.get("row_errors") == "block" else "set aside in quarantine.csv"
        out.append(f"- Policy {policy.get('name')}: a row that fails a check is {action}; the run stops if more than "
                   f"{policy.get('max_error_rate', 0):.0%} of the rows fail; personal data is {'masked' if policy.get('mask_pii') else 'not masked'}. "
                   f"Limits: {policy.get('max_file_bytes', 0) // 1024 ** 2:,} MB per file, about {policy.get('max_memory_bytes', 0) / 1024 ** 3:.0f} GB of memory.")
    engine = doc.get("engine") or {}
    out.append(f"- Produced by datapipe {engine.get('datapipe', '?')} with DuckDB {engine.get('duckdb', '?')}"
               + (f"; this run closes at audit record {doc['audit_head'][:12]} (check the chain with: datapipe verify-audit)." if doc.get("audit_head") else "."))
    return out


def _column_lines(doc):
    """The built-in statistics as a table: what is in each column of the cleaned data, and above all how much of it is empty. An empty value in a
    column the schema does not require is not an error, so nothing else in the report would mention it."""
    profile = (doc.get("results") or {}).get("profile")
    if not profile:
        return []

    def cell(stats, key):
        if key in stats:
            return "-" if stats[key] is None else str(stats[key])
        return "masked" if "note" in stats and key != "sum" else "-"
    lines = ["", "## Columns", "What is in each column of the cleaned data (the rows that passed every check).", "",
             "| column | filled | empty | different values | smallest | largest | sum |", "|---|---|---|---|---|---|---|"]
    for name, s in profile.items():
        lines.append(f"| {name} | {s['rows'] - s['nulls']} | {s['nulls']} | " + " | ".join(cell(s, k) for k in ("distinct", "min", "max", "sum")) + " |")
    gaps = [f"{name} ({s['nulls']})" for name, s in profile.items() if s["nulls"]]
    if gaps:
        lines += ["", f"Empty values: {', '.join(gaps)}. The schema allows them; mark a column as required in the schema to have such rows set aside."]
    return lines


def _md(value):
    """A value inside a Markdown table: a | would start a new cell, a line break would end the table."""
    return re.sub(r"[\r\n]+", " ", str(value)).replace("|", "\\|")


def _write_report(run_dir, doc):
    lines = [f"# Run {doc['run_id']}", "", f"**Status:** {doc['status']}", ""]
    for r in doc["reasons"]:
        lines.append(f"- {r}")
    src = doc["source"]
    lines += ["", "## Source", f"- file: {src.get('name')}  format: {src.get('format', '?')}  sha256: {src.get('sha256', '?')}"]
    if doc["schema"]:
        s = doc["schema"]
        lines.append(f"- schema: {s.get('name')} v{s.get('version', '?')} fingerprint {s.get('fingerprint', '')[:12]}"
                     f"{' (INFERRED)' if s.get('inferred') else ''}")
    if doc["counts"]:
        c = doc["counts"]
        lines += ["", "## Rows", f"- total {c['rows_total']}, valid {c['valid']}, quarantined {c['quarantined']}"]
        if c["issues_by_rule"]:
            lines.append("- problems found, by kind:")
            lines += [f"  - {rule}: {n}" for rule, n in sorted(c["issues_by_rule"].items())]
    if doc["warnings"]:
        lines += ["", "## Warnings"] + [f"- {w}" for w in doc["warnings"]]
    lines += _scope_lines(doc)
    if doc["counts"] and doc["counts"]["quarantined"]:
        lines += ["", "## Bad rows", "- see quarantine.csv (the rows and why) and issues.json.",
                  "- \"row N\" is the N-th data record after the header (blank lines are skipped, and a value that spans several "
                  "lines counts once), so it is not a line number in a text editor. In a spreadsheet with a header row, row N is sheet row N+1."]
    if doc.get("outputs"):
        c = doc["outputs"]["clean_csv"]
        lines += ["", "## Cleaned data", f"- {c['file']}: {c['rows']} rows that passed every check, sha256 {c['sha256']}"]
    lines += _column_lines(doc)
    if doc["results"]:
        lines += ["", "## Metrics"]
        if not doc["results"]["metrics"]:
            lines += ["No metrics file was chosen for this run, so there are no totals or groupings here. The table above describes each column; "
                      "to get totals, choose a metrics file (for example examples/analysis_sales.json) and run again."]
        for name, m in doc["results"]["metrics"].items():
            lines += ["", f"### {name}", "| " + " | ".join(map(_md, m["columns"])) + " |",
                      "|" + "---|" * len(m["columns"])]
            lines += ["| " + " | ".join(map(_md, row)) + " |" for row in m["rows"]]
        lines += ["", f"results sha256: {doc['results_sha256']}"]
    (run_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ sign-off
def _refuse_signoff(workdir, run_id, reviewer, message):
    """Leave a trace of a refused sign-off (who tried, which run, why), then refuse. Never lets logging hide the refusal."""
    try:
        AuditLog(Path(workdir) / "audit.jsonl").append("signoff_refused", run_id, {"reason": message[:300]}, actor=reviewer or None)
    except Exception:
        pass
    raise DataPipeError(message)


def signoff(workdir, run_id, reviewer, note=""):
    if not RUN_ID_RE.match(run_id):
        raise DataPipeError("invalid run id")
    run_dir = Path(workdir) / "runs" / run_id
    result_file = run_dir / "result.json"
    if not result_file.is_file():
        raise DataPipeError("run not found")
    reviewer = clean_name(reviewer)
    doc = json.loads(result_file.read_text(encoding="utf-8"))
    if doc["status"] != "PENDING_SIGNOFF":
        _refuse_signoff(workdir, run_id, reviewer, f"run status is {doc['status']}; only PENDING_SIGNOFF runs can be signed off")
    if (run_dir / "signoff.json").exists():
        _refuse_signoff(workdir, run_id, reviewer, "run has already been signed off")
    if not reviewer:
        _refuse_signoff(workdir, run_id, reviewer, "the name of the person who checked is required")
    if sha256_of(doc["results"]) != doc["results_sha256"]:
        _refuse_signoff(workdir, run_id, reviewer, "results were modified after the run (hash mismatch); refusing to sign off")
    clean = (doc.get("outputs") or {}).get("clean_csv")
    if clean and (not (run_dir / clean["file"]).is_file() or _file_sha256(run_dir / clean["file"]) != clean["sha256"]):
        _refuse_signoff(workdir, run_id, reviewer, "the cleaned data file is missing or was modified after the run; refusing to sign off")
    # The person who ran the file may be the one who checks it; the record says so, so nobody reads it as an independent check.
    same = same_person(reviewer, doc["actor"])
    taken = []

    def only_once(records):
        # asked while the log is locked: two confirmations sent at the same moment cannot both pass the file check above
        earlier = next((r for r in records if r["event"] == "signoff" and r["run_id"] == run_id), None)
        if earlier is not None:
            taken.append(earlier)
            raise DataPipeError("run has already been signed off")

    try:
        rec = AuditLog(Path(workdir) / "audit.jsonl").append(
            "signoff", run_id, {"results_sha256": doc["results_sha256"], "note": note[:500], "same_person": same},
            actor=reviewer, guard=only_once)
    except DataPipeError:
        if taken:
            if taken[0]["data"].get("results_sha256") == doc["results_sha256"]:
                try:
                    _write_signoff(run_dir, taken[0])       # the program was stopped between the log and this file: the run is confirmed, so show it
                except OSError:
                    pass
            _refuse_signoff(workdir, run_id, reviewer, "run has already been signed off")
        raise
    return _write_signoff(run_dir, rec)


def _write_signoff(run_dir, rec):
    """signoff.json, from the audit record that decides it. Written whole and put in place in one step; what it says can always be made again from
    the log, so when another process is doing the same at this moment, one of the two is enough."""
    data = rec["data"]
    out = {"run_id": rec["run_id"], "reviewer": rec["actor"], "ts": rec["ts"], "results_sha256": data["results_sha256"],
           "audit_hash": rec["hash"], "note": data.get("note", ""), "same_person": bool(data.get("same_person"))}
    target = run_dir / "signoff.json"
    tmp = run_dir / f"signoff-{uuid.uuid4().hex}.tmp"
    try:
        tmp.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, target)
    except OSError:
        if not target.exists():
            raise
    finally:
        tmp.unlink(missing_ok=True)
    return out
