"""Excel workbooks (.xlsx, .xlsm) -> RawTable. Read only; formulas give the result Excel last saved, macros are ignored.

Excel stores every number as a binary float and shows at most 15 digits, so a number is read as the 15-digit decimal Excel shows (1.1, not
1.1000000000000001) and a whole number as an integer. A date cell becomes ISO text (2026-01-05), with the time only when it has one.
Nothing is guessed: a cell that holds an Excel error (#DIV/0!, #N/A) sets its row aside, and a formula that was never calculated is refused.
"""
import io
import re
import zipfile
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from .errors import IngestError
from .ingest import _MEM_CHECK_EVERY, RawTable, _check_memory, binary_kind, check_header, trimmed_warning

MAX_UNPACKED_BYTES = 2 * 1024 ** 3            # an .xlsx is a ZIP file: a tiny one can unpack to terabytes
MAX_SHARED_TEXT_BYTES = 512 * 1024 ** 2       # the one part that is always held in memory whole
_FORMULA_TAG = re.compile(rb"<(?:[A-Za-z0-9]+:)?f[ >/]")
NOT_A_WORKBOOK = "this file ends in .xlsx but is not an Excel workbook (it may be damaged, or another kind of file that was renamed)"


def _open_zip(data):
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise IngestError("this workbook is protected with a password, or is an old .xls file; in Excel remove the password or use Save As, Excel Workbook (.xlsx)")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        kind = None if data[:2] == b"PK" else binary_kind(data[:16], b"\x00" in data[:4096])
        raise IngestError(kind or NOT_A_WORKBOOK)
    if "xl/workbook.xml" not in z.namelist():
        raise IngestError(NOT_A_WORKBOOK)
    unpacked = sum(i.file_size for i in z.infolist())
    shared = sum(i.file_size for i in z.infolist() if i.filename.endswith("sharedStrings.xml"))
    if unpacked > MAX_UNPACKED_BYTES or shared > MAX_SHARED_TEXT_BYTES:
        raise IngestError("this workbook is too large to read once unpacked; save the sheet as CSV UTF-8 instead (a CSV file can be any size)")
    return z


def _has_formulas(z):
    for name in z.namelist():
        if name.startswith("xl/worksheets/") and name.endswith(".xml"):
            tail = b""
            with z.open(name) as fh:
                while block := fh.read(1 << 20):
                    if _FORMULA_TAG.search(tail + block):
                        return True
                    tail = block[-16:]
    return False


def _value(v):
    """One cell as the rest of the program expects it: None, str, bool, int or Decimal."""
    if v is None or isinstance(v, (bool, int)):
        return v
    if isinstance(v, float):
        d = Decimal(format(v, ".15g"))
        return int(d) if d == d.to_integral_value() and abs(d) < 10 ** 15 else d
    if isinstance(v, datetime):
        if v.microsecond >= 500_000:                       # times are fractions of a day: 09:30:00 can be stored as 09:29:59.999997
            v += timedelta(seconds=1)
        v = v.replace(microsecond=0)
        return v.date().isoformat() if v.time() == time(0) else v.isoformat(sep=" ")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, time):
        return v.isoformat(timespec="seconds")
    return str(v)


def _load(data, **options):
    import openpyxl
    try:
        return openpyxl.load_workbook(io.BytesIO(data), read_only=True, keep_links=False, **options)
    except Exception as exc:                               # openpyxl raises whatever the damaged part of the file provokes
        raise IngestError(f"this Excel workbook could not be read ({type(exc).__name__}); open it in Excel, save it again, and retry")


def _choose_sheet(wb, wanted, warnings):
    if wanted is not None:
        for ws in wb.worksheets:
            if ws.title == wanted:
                return ws
        raise IngestError(f"sheet not found in the workbook; available: {[ws.title for ws in wb.worksheets]}")
    shown = [ws for ws in wb.worksheets if ws.sheet_state == "visible"]
    filled = []
    for ws in shown:
        ws.reset_dimensions()                              # some programs write a wrong size into the file; count the cells that are there
        if any(c is not None for row in ws.iter_rows(values_only=True) for c in row):
            filled.append(ws)
            if len(filled) > 1:
                break
    if not filled:
        raise IngestError("the workbook has no visible sheet with data in it")
    if len(filled) > 1:
        warnings.append(f"the workbook has several sheets with data; only the first one, {filled[0].title!r}, was read "
                        "(for another one, make it the first sheet, or use --table on the command line)")
    return filled[0]


def _rows(ws):
    ws.reset_dimensions()
    return ws.iter_rows()


def parse_xlsx(data, sheet=None, max_memory_bytes=None) -> RawTable:
    with _open_zip(data) as z:
        formulas = _has_formulas(z)
    wb = _load(data, data_only=True)
    twin = None
    try:
        warnings = []
        ws = _choose_sheet(wb, sheet, warnings)
        title = ws.title
        if formulas:                                       # the same sheet with the formulas themselves, to find the ones without a saved result
            twin = _load(data, data_only=False)
            _refuse_uncalculated(ws, twin[title])
        return _read(ws, warnings, max_memory_bytes)
    except IngestError:
        raise
    except Exception as exc:
        raise IngestError(f"this Excel sheet could not be read ({type(exc).__name__}); open it in Excel, save it again, and retry")
    finally:
        wb.close()
        if twin is not None:
            twin.close()


def _refuse_uncalculated(ws, formulas):
    n, first = 0, None
    for values, sources in zip(_rows(ws), _rows(formulas)):
        for i, cell in enumerate(sources):
            if cell.data_type == "f" and (i >= len(values) or values[i].value is None):
                n += 1
                first = first or cell.coordinate
    if n:
        raise IngestError(f"{n} cell(s) hold a formula whose result was never saved (the first is {first}); "
                          "open the workbook in Excel, save it, and try again")


def _read(ws, warnings, max_memory_bytes):
    header, width, trimmed = None, 0, 0
    rows, numbers, issues, n = [], [], [], 0
    for cells in _rows(ws):
        values = [_value(c.value) for c in cells]
        while values and (values[-1] is None or values[-1] == ""):
            values.pop()
        if not values:                                     # an empty row is skipped, like a blank line in a CSV file
            continue
        if header is None:
            names = ["" if v is None else str(v) for v in values]
            if any(not name.strip() for name in names):
                raise IngestError("the first filled row of the sheet must hold a name for every column, and one is empty; "
                                  "delete title rows above the table, or give the column a name")
            header, trimmed = check_header(names)
            width = len(header)
            continue
        n += 1
        if n % _MEM_CHECK_EVERY == 0:
            _check_memory(n, width, max_memory_bytes, partial=True)
        if len(values) > width:
            issues.append((n, f"expected {width} fields, found {len(values)}"))
            continue
        bad = next((i for i, c in enumerate(cells[:width]) if c.data_type == "e"), None)
        if bad is not None:
            issues.append((n, f"the cell in column {header[bad]!r} holds an Excel error instead of a value"))
            continue
        clean = [v.strip() if isinstance(v, str) else v for v in values]
        if any(isinstance(a, str) and a != b for a, b in zip(values, clean)):
            trimmed += 1
        clean += [None] * (width - len(clean))
        rows.append(dict(zip(header, clean)))
        numbers.append(n)
    if trimmed:
        warnings.append(trimmed_warning(trimmed))
    if not rows and not issues:
        warnings.append("file has a header but no data rows")
    return RawTable("xlsx", header, rows, numbers, issues, warnings)


def read_header(path):
    """Only the column names, for the check that a schema fits the file."""
    with open(path, "rb") as fh:
        data = fh.read()
    _open_zip(data).close()
    wb = _load(data, data_only=True)
    try:
        for cells in _rows(_choose_sheet(wb, None, [])):
            names = ["" if c.value is None else str(_value(c.value)).strip() for c in cells]
            if any(names):
                while names and not names[-1]:
                    names.pop()
                return names
    finally:
        wb.close()
    return []
