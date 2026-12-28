"""Format parsers. Every parser returns a RawTable and fails loudly on structural problems.

'row' numbers are 1-based data-record indexes (header excluded, blank lines skipped).
"""
import codecs
import csv
import hashlib
import io
import itertools
import json
import re
import sqlite3
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .errors import IngestError

SAV_SUFFIXES = (".sav", ".zsav")                # SPSS data files
XLSX_SUFFIXES = (".xlsx", ".xlsm")           # .xlsm: the same format with macros in it; they are never run or even looked at
XLS_SUFFIXES = (".xls",)                      # the old Excel format
SQL_TIMEOUT_SECONDS = 10
SQL_MAX_DB_BYTES = 512 * 1024 * 1024          # what a dump may store in the sandbox database
SQL_MAX_VALUE_BYTES = 32 * 1024 * 1024        # largest single value/expression result


@dataclass
class RawTable:
    format: str
    columns: list
    rows: list                      # list of dict: source column -> raw value
    row_numbers: list               # parallel to rows
    structural_issues: list = field(default_factory=list)   # [(row_no, message)]
    warnings: list = field(default_factory=list)
    source_sha256: str = ""
    source_bytes: int = 0
    labels: dict = field(default_factory=dict)      # SPSS only: {column: {"label": question, "values": {code: words}}}
    weight: str = None                              # SPSS only: the column the file names as its weights


@dataclass
class ScanInfo:
    """What the pipeline needs to know about a file after ingest, whether it was loaded or only scanned."""
    format: str
    columns: list
    n_rows: int                     # records that could be split into the right number of fields
    n_structural: int               # records that could not
    warnings: list
    source_sha256: str
    source_bytes: int
    delimiter: str = None
    inferrers: list = None          # per-column ColumnInferrer, when the scan was asked to infer a schema


# ---------------------------------------------------------------- entry point
# Measured on CPython 3.14: a parsed row costs ~400 bytes plus ~170 bytes per cell (dict + str objects), and a second
# copy exists while the rows are typed. A 99 MB, 6-column file peaked at 2.4 GB; 4 million one-character rows at 2.3 GB.
MEM_PER_ROW = 400
MEM_PER_CELL = 170
_MEM_CHECK_EVERY = 20_000


def estimate_memory(rows, columns):
    return rows * (MEM_PER_ROW + MEM_PER_CELL * max(1, columns))


def _check_memory(rows, columns, limit, partial=False):
    if limit is None:
        return
    need = estimate_memory(rows, columns)
    if need > limit:
        gb = 1024 ** 3
        raise IngestError(
            f"the file has {'more than ' if partial else ''}{rows:,} rows x {columns} columns, which would need about "
            f"{need / gb:.1f} GB of memory; the policy allows {limit / gb:.1f} GB "
            "(raise it with --max-memory-gb if this computer has the RAM, or split the file)")


def read_source(path, *, max_bytes, fmt=None, encoding=None, delimiter=None,
                table=None, records_path=None, max_memory_bytes=None) -> RawTable:
    path = Path(path)
    if not path.is_file():
        raise IngestError(f"input is not a regular file: {path.name}")
    size = path.stat().st_size
    if size > max_bytes:
        raise IngestError(f"file is {size} bytes; policy limit is {max_bytes} (raise it with --max-file-mb)")
    if size == 0:
        raise IngestError("file is empty")
    data = path.read_bytes()
    if fmt == "xlsx" or (fmt is None and path.suffix.lower() in XLSX_SUFFIXES):
        from .xlsx import parse_xlsx                    # only an Excel file pays for loading the Excel reader
        tbl = parse_xlsx(data, sheet=table, max_memory_bytes=max_memory_bytes)
        _check_memory(len(tbl.rows) + len(tbl.structural_issues), len(tbl.columns), max_memory_bytes)
        tbl.source_sha256 = hashlib.sha256(data).hexdigest()
        tbl.source_bytes = size
        return tbl
    if fmt == "xls" or (fmt is None and path.suffix.lower() in XLS_SUFFIXES):
        from .xls import parse_xls
        tbl = parse_xls(data, sheet=table, max_memory_bytes=max_memory_bytes)
        _check_memory(len(tbl.rows) + len(tbl.structural_issues), len(tbl.columns), max_memory_bytes)
        tbl.source_sha256, tbl.source_bytes = hashlib.sha256(data).hexdigest(), len(data)
        return tbl
    if fmt == "sav" or (fmt is None and path.suffix.lower() in SAV_SUFFIXES):
        from .sav import parse_sav
        tbl = parse_sav(data, max_memory_bytes=max_memory_bytes)
        _check_memory(len(tbl.rows) + len(tbl.structural_issues), len(tbl.columns), max_memory_bytes)
        tbl.source_sha256 = hashlib.sha256(data).hexdigest()
        tbl.source_bytes = size
        return tbl
    has_nul = b"\x00" in data
    kind = binary_kind(data[:16], has_nul)
    if kind:
        raise IngestError(kind)
    if has_nul:
        raise IngestError(nul_message([data]))
    text = _decode(data, encoding)
    fmt = fmt or detect_format(path, text)
    if fmt == "csv":
        tbl = parse_csv(text, delimiter=delimiter or ("\t" if path.suffix.lower() == ".tsv" else None),
                        max_memory_bytes=max_memory_bytes)
    elif fmt == "json":
        tbl = parse_json(text, records_path=records_path)
    elif fmt == "jsonl":
        tbl = parse_jsonl(text)
    elif fmt == "sql":
        tbl = parse_sql_dump(text, table=table)
    else:
        raise IngestError(f"unsupported format {fmt!r}")
    # CSV was already checked while streaming; the exact total is checked once more for every format
    _check_memory(len(tbl.rows) + len(tbl.structural_issues), len(tbl.columns), max_memory_bytes)
    tbl.source_sha256 = hashlib.sha256(data).hexdigest()
    tbl.source_bytes = size
    return tbl


def detect_format(path, text):
    ext = path.suffix.lower()
    by_ext = {".csv": "csv", ".tsv": "csv", ".json": "json", ".jsonl": "jsonl", ".ndjson": "jsonl", ".sql": "sql"}
    if ext in by_ext:
        return by_ext[ext]
    head = text.lstrip()[:1]
    if head in "[{":
        return "json"
    raise IngestError("cannot detect format from extension or content; pass --format")


NUL_MESSAGE = "file contains NUL bytes (binary or UTF-16/32 data); convert to UTF-8 first"
ENCODING_MESSAGE = "file is not valid in the expected encoding (default UTF-8); pass --encoding explicitly"

# What a file that is not text really is, from its first bytes. "NUL bytes" tells nobody what to do; "this is an Excel file" does.
# Only used for a file that is refused anyway, so it can never reject a file that would have been read.
_UTF16_32 = "this file is UTF-16 or UTF-32 text (for example Excel's Unicode Text); save it as UTF-8 first (in Excel: Save As, CSV UTF-8)"
_COMPRESSED = "this is a compressed archive, not a text file; unpack it first, then choose the unpacked file"
_SIGNATURES = (
    (b"\xff\xfe\x00\x00", _UTF16_32), (b"\x00\x00\xfe\xff", _UTF16_32), (b"\xff\xfe", _UTF16_32), (b"\xfe\xff", _UTF16_32),
    (b"\x1f\x8b", "this is a gzip-compressed file, not a text file; unpack it first (for example gunzip data.csv.gz), then choose the unpacked file"),
    (b"PK\x03\x04", "this is a ZIP-based file (an Excel .xlsx, a Word document or a ZIP archive), not a text file; "
                    "give an Excel file its .xlsx ending back, and unpack a ZIP archive first"),
    (b"PK\x05\x06", _COMPRESSED), (b"\xfd7zXZ\x00", _COMPRESSED), (b"\x28\xb5\x2f\xfd", _COMPRESSED), (b"7z\xbc\xaf\x27\x1c", _COMPRESSED),
    (b"Rar!\x1a\x07", _COMPRESSED),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "this is an old Excel or Word file (.xls, .doc), not a text file; give an Excel file its .xls ending back"),
    (b"$FL2", "this is an SPSS data file, not a text file; give it its .sav ending back"),
    (b"$FL3", "this is a compressed SPSS data file, not a text file; give it its .zsav ending back"),
    (b"SQLite format 3\x00", "this is a SQLite database file, not an SQL text dump; make a dump with: sqlite3 your.db .dump > dump.sql, and choose that"),
    (b"\x89PNG", "this is an image, not a table of data"), (b"\xff\xd8\xff", "this is an image, not a table of data"),
)


def binary_kind(head, has_nul):
    """The sentence that names what a non-text file is, from its first bytes (None when it is not recognised). Signatures that are plain
    letters (a PDF, a Parquet file, bzip2) could also begin a real text file, so they count only when the file holds NUL bytes."""
    for magic, message in _SIGNATURES:
        if head.startswith(magic):
            return message
    if has_nul:
        if head.startswith(b"%PDF-"):
            return "this is a PDF document, not a table of data; export the table to CSV first"
        if head.startswith(b"PAR1"):
            return "this is a Parquet file, which datapipe does not read yet; export it to CSV first"
        if head.startswith(b"BZh") and head[3:4].isdigit():
            return _COMPRESSED
        if head.startswith(b"GIF8"):
            return "this is an image, not a table of data"
    return None


def _decode(data, encoding):
    try:
        return data.decode(encoding) if encoding else data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise IngestError(encoding_message([data], encoding))
    except LookupError:
        raise IngestError(ENCODING_MESSAGE)


# Where in the file: the line number, counted the same way for a file read whole (one chunk) and one read in pieces. Never the content.
def _breaks(part, after_cr):
    """Line ends in part (bytes or text); after_cr: what came before ended in a carriage return, which a leading line feed belongs to."""
    cr, lf = ("\r", "\n") if isinstance(part, str) else (b"\r", b"\n")
    return part.count(lf) + part.count(cr) - part.count(cr + lf) - int(after_cr and part.startswith(lf))


def nul_message(chunks):
    line, after_cr = 1, False
    for chunk in chunks:
        at = chunk.find(b"\x00")
        line += _breaks(chunk if at < 0 else chunk[:at], after_cr)
        if at >= 0:
            return (f"file contains NUL bytes (binary or UTF-16/32 data), the first on line {line}; convert to UTF-8 first")
        after_cr = chunk.endswith(b"\r") if chunk else after_cr
    return NUL_MESSAGE


def encoding_message(chunks, encoding):
    encoding = encoding or "utf-8-sig"
    line, after_cr = 1, False
    try:
        decoder = codecs.getincrementaldecoder(encoding)()
        for chunk, last in itertools.chain(((c, False) for c in chunks), [(b"", True)]):
            try:
                text = decoder.decode(chunk, last)
            except UnicodeDecodeError as exc:
                line += _breaks(exc.object[:exc.start].decode(encoding, errors="replace"), after_cr)
                return f"file is not valid in the expected encoding (default UTF-8), first on line {line}; pass --encoding explicitly"
            line += _breaks(text, after_cr)
            after_cr = text.endswith("\r") if text else after_cr
    except (LookupError, UnicodeError):                  # a codec that cannot be asked this way: the sentence without the place
        pass
    return ENCODING_MESSAGE


# ---------------------------------------------------------------- CSV / TSV
def sniff_delimiter(first_line):
    """(delimiter, warning or None) from the header line."""
    counts = {d: first_line.count(d) for d in ",;\t|"}
    delimiter = max(counts, key=counts.get) if max(counts.values()) > 0 else ","
    warning = None
    if sum(1 for c in counts.values() if c > 0) > 1:   # only flag genuinely ambiguous headers
        warning = (f"delimiter auto-detected as {delimiter!r} but the header contains other "
                   "candidate delimiters; pass --delimiter to make it explicit")
    return delimiter, warning


def check_header(header):
    """(header with spaces removed, how many names had them). Refuses empty and duplicate names."""
    trimmed = sum(1 for h in header if h != h.strip())
    header = [h.strip() for h in header]
    if any(h == "" for h in header):
        raise IngestError("header contains an empty column name")
    if len(set(header)) != len(header):
        raise IngestError("header contains duplicate column names")
    return header, trimmed


def trimmed_warning(trimmed):
    return (f"{trimmed} record(s) or header(s) had spaces at the start or end of a value removed before checking "
            "(for example ' 5 ' is read as '5')")


def parse_csv(text, delimiter=None, max_memory_bytes=None) -> RawTable:
    warnings = []
    if delimiter is None:
        delimiter, warning = sniff_delimiter(text.split("\n", 1)[0])
        if warning:
            warnings.append(warning)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        header = next(reader)
    except StopIteration:
        raise IngestError("no header row found")
    except csv.Error as exc:
        raise IngestError(f"malformed CSV header: {exc}")
    header, trimmed = check_header(header)
    rows, numbers, issues = [], [], []
    n = 0
    try:
        for record in reader:
            if not record:          # blank line
                continue
            n += 1
            if n % _MEM_CHECK_EVERY == 0:
                _check_memory(n, len(header), max_memory_bytes, partial=True)    # stop early, before RAM runs out
            if len(record) != len(header):
                issues.append((n, f"expected {len(header)} fields, found {len(record)}"))
                continue
            stripped = [v.strip() for v in record]
            if stripped != record:
                trimmed += 1
            rows.append(dict(zip(header, stripped)))
            numbers.append(n)
    except csv.Error as exc:
        raise IngestError(f"malformed CSV near record {n + 1}: {exc}")
    if trimmed:
        warnings.append(trimmed_warning(trimmed))
    if not rows and not issues:
        warnings.append("file has a header but no data rows")
    return RawTable("csv", header, rows, numbers, issues, warnings)


# ---------------------------------------------------------------- JSON / JSONL
MAX_JSON_NUMBER = 1000          # digits, or the size of the exponent: a real number needs a few dozen, and "1e900000000" would fill the memory


def _json_integer(digits):
    if len(digits) > MAX_JSON_NUMBER:
        raise IngestError(f"invalid JSON: a number with more than {MAX_JSON_NUMBER:,} digits")
    return int(digits)


def _json_decimal(digits):
    try:
        value = Decimal(digits) if len(digits) <= MAX_JSON_NUMBER else None
    except InvalidOperation:                             # an exponent beyond what even Decimal can hold
        value = None
    if value is None or abs(value.adjusted()) > MAX_JSON_NUMBER:
        raise IngestError("invalid JSON: a number too long, too large or too small to be read exactly")
    return value


def _strict_loads(text):
    def pairs(items):
        keys = [k for k, _ in items]
        if len(keys) != len(set(keys)):
            raise IngestError("JSON object contains duplicate keys")
        return dict(items)

    def bad_constant(name):
        raise IngestError(f"non-standard JSON constant {name} is not allowed")

    try:
        return json.loads(text, object_pairs_hook=pairs, parse_float=_json_decimal, parse_int=_json_integer,
                          parse_constant=bad_constant)
    except json.JSONDecodeError as exc:
        raise IngestError(f"invalid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}")
    except RecursionError:
        raise IngestError("JSON nesting too deep")


class _KeyCollision(Exception):
    pass


class _TooDeep(Exception):
    pass


def _half_character(flat):
    """Does a name or a text hold half of a surrogate pair ("\\ud800" on its own)? JSON can spell one, but it is no character: it cannot be
    written to any file."""
    for text in itertools.chain(flat, flat.values()):
        if isinstance(text, str) and not text.isascii():
            try:
                text.encode("utf-8")
            except UnicodeEncodeError:
                return True
    return False


# Real records are a handful of levels deep. The limit is ours, not Python's: how deep the json module itself will go before it raises
# RecursionError differs between Python versions and operating systems (3.14 on Linux and macOS parses 100,000 levels, Windows refuses),
# and the code below recurses too, so a limit that depends on the platform is not a limit.
MAX_JSON_DEPTH = 100


def _nested_deeper_than(value, limit):
    """Is this list or object nested more than `limit` levels deep? Walks with a stack of its own, not by recursion, so the answer is the
    same on every Python and platform and a hostile value cannot exhaust the interpreter's stack while it is being measured."""
    stack = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        if depth > limit:
            return True
        children = item.values() if isinstance(item, dict) else item
        stack.extend((child, depth + 1) for child in children if isinstance(child, (list, dict)))
    return False


def _flatten(obj, prefix="", out=None, depth=0):
    """Nested objects become dotted column names. Two different fields that end up with the same name (for example
    {"a": {"b": 1}, "a.b": 2}) would silently overwrite each other, so that record is refused instead. A record nested deeper than
    MAX_JSON_DEPTH is refused too."""
    if depth > MAX_JSON_DEPTH:
        raise _TooDeep()
    out = {} if out is None else out
    for key, value in obj.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            _flatten(value, name + ".", out, depth + 1)
            continue
        if name in out:
            raise _KeyCollision(name)
        if isinstance(value, list):
            if _nested_deeper_than(value, MAX_JSON_DEPTH - depth):
                raise _TooDeep()
            try:
                out[name] = json.dumps(value, default=str, sort_keys=True)
            except RecursionError:                      # not expected after the check above; kept so that it can never escape as a crash
                raise _TooDeep()
        else:
            out[name] = value
    return out


def _records_to_table(numbered_records, fmt, warnings, issues=None):
    columns, rows, numbers = [], [], []
    issues = list(issues or [])
    seen = set()
    for i, rec in numbered_records:
        if not isinstance(rec, dict):
            issues.append((i, "record is not a JSON object"))
            continue
        try:
            flat = _flatten(rec)
        except _KeyCollision as exc:
            issues.append((i, f"two fields of this record flatten to the same column name {str(exc)[:80]!r}; the record was not loaded"))
            continue
        except _TooDeep:
            issues.append((i, f"this record is nested more than {MAX_JSON_DEPTH} levels deep; the record was not loaded"))
            continue
        if _half_character(flat):
            issues.append((i, "a text in this record holds half of a character (a broken \\u escape); the record was not loaded"))
            continue
        for k in flat:
            if k not in seen:
                seen.add(k)
                columns.append(k)
        rows.append(flat)
        numbers.append(i)
    if not rows and not issues:
        warnings.append("no records found")
    return RawTable(fmt, columns, rows, numbers, sorted(issues), warnings)


def parse_json(text, records_path=None) -> RawTable:
    doc = _strict_loads(text)
    warnings = []
    if records_path:
        for key in records_path.split("."):
            if not isinstance(doc, dict) or key not in doc:
                raise IngestError("records path not found in document")
            doc = doc[key]
    elif isinstance(doc, dict):
        candidates = [k for k, v in doc.items() if isinstance(v, list) and v and all(isinstance(x, dict) for x in v)]
        if len(candidates) != 1:
            raise IngestError("top-level JSON object: pass --records-path to say where the record list is")
        warnings.append(f"records taken from key {candidates[0]!r} (auto-detected)")
        doc = doc[candidates[0]]
    if not isinstance(doc, list):
        raise IngestError("expected a JSON array of objects")
    return _records_to_table(list(enumerate(doc, start=1)), "json", warnings)


def parse_jsonl(text) -> RawTable:
    records, issues, n = [], [], 0
    # Only a real line end separates records. str.splitlines() would also cut at characters that JSON allows inside a text (U+2028, U+0085).
    for line in re.split(r"\r\n|\r|\n", text):
        if not line.strip():
            continue
        n += 1
        try:
            records.append((n, _strict_loads(line)))
        except IngestError as exc:
            issues.append((n, str(exc)))
    return _records_to_table(records, "jsonl", [], issues)


# ---------------------------------------------------------------- SQL dumps
_S = sqlite3
_ALLOWED_ACTIONS = {
    _S.SQLITE_CREATE_TABLE, _S.SQLITE_CREATE_INDEX, _S.SQLITE_DROP_TABLE, _S.SQLITE_DROP_INDEX,
    _S.SQLITE_INSERT, _S.SQLITE_UPDATE, _S.SQLITE_DELETE, _S.SQLITE_TRANSACTION, _S.SQLITE_SAVEPOINT,
    _S.SQLITE_SELECT, _S.SQLITE_READ, _S.SQLITE_RECURSIVE,
}
_DENIED_FUNCTIONS = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer"}


def _authorizer(action, arg1, arg2, dbname, source):
    if action == _S.SQLITE_FUNCTION:
        return _S.SQLITE_DENY if (arg2 or "").lower() in _DENIED_FUNCTIONS else _S.SQLITE_OK
    return _S.SQLITE_OK if action in _ALLOWED_ACTIONS else _S.SQLITE_DENY


def parse_sql_dump(text, table=None) -> RawTable:
    """Run a SQLite-compatible dump inside a locked-down in-memory database, then read a table.

    Denied: ATTACH/DETACH/PRAGMA/VIEW/TRIGGER/virtual tables/extension loading. A time limit stops runaway queries.
    """
    conn = sqlite3.connect(":memory:")
    # The size limit applies to the dump FILE, but a tiny dump can expand: INSERT ... SELECT hex(randomblob(500000000)) builds
    # a 1 GB value from 70 bytes. Cap the stored database and every single value.
    conn.execute(f"PRAGMA max_page_count = {SQL_MAX_DB_BYTES // 4096}")      # runs before the authorizer is installed
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, SQL_MAX_VALUE_BYTES)
    deadline = time.monotonic() + SQL_TIMEOUT_SECONDS
    conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    conn.set_authorizer(_authorizer)
    try:
        conn.executescript(text)
    except sqlite3.Error as exc:
        conn.close()
        # SQLite messages can quote tokens from the dump (which may be personal data), so only the
        # error class name is reported.
        raise IngestError(
            "SQL dump could not be executed in the sandbox (SQLite-compatible dumps only; forbidden, "
            f"unsupported or malformed statement; sqlite error: {getattr(exc, 'sqlite_errorname', type(exc).__name__)})"
        )
    conn.set_authorizer(lambda *_: _S.SQLITE_OK)       # an allow-all callback (set_authorizer(None) would clear it too)
    conn.set_progress_handler(None, 0)
    try:
        names = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        if not names:
            raise IngestError("SQL dump defines no tables")
        if table is None:
            if len(names) > 1:
                raise IngestError(f"dump contains several tables {names}; pass --table")
            table = names[0]
        elif table not in names:
            raise IngestError(f"table not found in dump; available: {names}")
        quoted = '"' + table.replace('"', '""') + '"'
        cur = conn.execute(f"SELECT * FROM {quoted}")
        columns = [d[0] for d in cur.description]
        rows, numbers, warnings = [], [], []
        for i, values in enumerate(cur, start=1):
            converted = []
            for v in values:
                if isinstance(v, float):
                    v = Decimal(repr(v))      # shortest round-trip repr, avoids binary noise
                elif isinstance(v, bytes):
                    v = v.hex()
                converted.append(v)
            rows.append(dict(zip(columns, converted)))
            numbers.append(i)
        warnings.append("SQLite stores decimals as binary floats: values were converted via their shortest "
                        "decimal representation; verify money columns against the source system")
        return RawTable("sql", columns, rows, numbers, [], warnings)
    finally:
        conn.close()


_ = re  # re kept for future format sniffing
