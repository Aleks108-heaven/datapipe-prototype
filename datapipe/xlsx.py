"""Excel workbooks (.xlsx, .xlsm) -> RawTable. Read only; formulas give the result Excel last saved, macros are ignored.

Excel stores every number as a binary float and shows at most 15 digits, so a number is read as the 15-digit decimal Excel shows (1.1, not
1.1000000000000001) and a whole number as an integer. A date cell becomes ISO text (2026-01-05), with the time only when it has one.
Nothing is guessed: a cell that holds an Excel error (#DIV/0!, #N/A) sets its row aside, and a formula that was never calculated is refused.
"""
import io
import posixpath
import re
import struct
import time as clock
import zipfile
import zlib
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from xml.etree import ElementTree
from xml.parsers import expat

from .errors import IngestError
from .ingest import _MEM_CHECK_EVERY, RawTable, _check_memory, binary_kind, check_header, trimmed_warning

MAX_UNPACKED_BYTES = 2 * 1024 ** 3            # an .xlsx is a ZIP file: a tiny one can unpack to terabytes
MAX_WHOLE_BYTES = 512 * 1024 ** 2             # everything except the sheets is read into memory whole (the shared texts above all)
MAX_TYPES_BYTES = 16 * 1024 ** 2              # the list of parts, read before anything can be checked
MAX_SHEET_ROWS, MAX_SHEET_COLUMNS = 1_048_576, 16_384          # what Excel itself can hold
MAX_SHEET_CELLS = 100_000_000                 # counting the empty cells the reader has to make up to the last filled one in each row
MAX_READ_SECONDS = 600
MAX_ROW_ELEMENTS = 200_000                    # the reader builds one whole row in memory before handing it over
MAX_ROW_BYTES = 64 * 1024 ** 2                # ... and this is also the most allowed between two rows
MAX_OTHER_ELEMENTS = 2_000_000                # everything on a sheet that is not in a row: column widths, merged cells, links
MAX_OTHER_BYTES = 256 * 1024 ** 2             # ... and all the bytes of it, over the whole sheet
_WORKSHEET_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
TOO_LARGE = "this workbook is too large to read once unpacked; save the sheet as CSV UTF-8 instead (a CSV file can be any size)"
TOO_SPREAD = ("this sheet claims more rows or cells than a table can have (a few cells very far from the rest do this); delete the empty rows "
              "and columns, save the workbook, and try again, or save the sheet as CSV UTF-8")
_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main "                # as expat writes a tag: namespace, space, name
_SHEET_NAME = re.compile(r"xl/worksheets/[^/]+\.xml")
NOT_A_WORKBOOK = "this file ends in .xlsx but is not an Excel workbook (it may be damaged, or another kind of file that was renamed)"


def _read_small(z, name):
    """A part read whole, never more than the limit, whatever size it claims."""
    with z.open(name) as fh:
        data = fh.read(MAX_TYPES_BYTES + 1)
    if len(data) > MAX_TYPES_BYTES:
        raise IngestError(TOO_LARGE)
    return data


def _check_sizes(data, z):
    """Every part unpacks to exactly the size the file claims for it. The limits below rest on those sizes, and the ZIP library does not hold
    a part to its size while it is unpacking it: a part that claims 1 KB could still fill the memory."""
    for info in z.infolist():
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise IngestError(NOT_A_WORKBOOK)
        header = data[info.header_offset:info.header_offset + 30]
        if len(header) < 30 or header[:4] != b"PK\x03\x04":
            raise IngestError(NOT_A_WORKBOOK)
        name_length, extra_length = struct.unpack("<HH", header[26:30])
        start = info.header_offset + 30 + name_length + extra_length
        packed = memoryview(data)[start:start + info.compress_size]
        if info.compress_type == zipfile.ZIP_STORED:
            size = len(packed)
        else:
            unpack, size = zlib.decompressobj(-15), 0
            try:
                for at in range(0, len(packed), 1 << 16):
                    block = packed[at:at + (1 << 16)]
                    while block and size <= info.file_size:
                        size += len(unpack.decompress(block, 1 << 20))
                        block = unpack.unconsumed_tail
                    if size > info.file_size:
                        break
            except zlib.error:
                raise IngestError(NOT_A_WORKBOOK)
        if size != info.file_size:
            raise IngestError(NOT_A_WORKBOOK)


def _sheet_parts(z):
    """(parts the reader streams as sheets, the ones among them that need not fit in memory).

    A part is left out of the memory limit only when everything says it is a sheet: it lies where sheets lie, the list of types calls it a
    worksheet and nothing else, and the workbook points at it as a worksheet and as nothing else. Which part is which is decided by those
    lists, as the reader decides it: a name alone proves nothing, and neither does one of the lists."""
    try:
        types = {}
        for el in ElementTree.fromstring(_read_small(z, "[Content_Types].xml")).iter():
            if el.tag.endswith("}Override"):
                part = el.get("PartName", "")
                if not part.startswith("/") or part.startswith("//") or posixpath.normpath(part) != part or part[1:] in types:
                    raise IngestError(NOT_A_WORKBOOK)          # an odd or repeated name can be read one way here and another by the reader
                types[part[1:]] = {el.get("ContentType", "")}
        pointed = {}
        for el in ElementTree.fromstring(_read_small(z, "xl/_rels/workbook.xml.rels")).iter():
            if el.tag.endswith("}Relationship") and el.get("TargetMode") != "External":
                target = el.get("Target", "")
                target = target[1:] if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
                pointed.setdefault(target, set()).add(el.get("Type", "").rsplit("/", 1)[-1])
    except (KeyError, ElementTree.ParseError, zipfile.BadZipFile, OSError):
        raise IngestError(NOT_A_WORKBOOK)
    # the reader finds the workbook by its type: if that is somewhere else, the list of relationships read above is not the one it uses
    if any(name != "xl/workbook.xml" for name, kinds in types.items() if any(k.endswith(".main+xml") for k in kinds)):
        raise IngestError(NOT_A_WORKBOOK)
    streamed = {name for name, kinds in pointed.items() if "worksheet" in kinds and name in z.NameToInfo}
    exempt = {name for name in streamed
              if _SHEET_NAME.fullmatch(name) and types.get(name) == {_WORKSHEET_TYPE} and pointed[name] == {"worksheet"}}
    return streamed, exempt


def _scan_sheet(z, name, deadline):
    """Read a sheet once without keeping it, before the reader builds it row by row. Returns (how many formulas have no saved result, the
    first such cell). A formula whose result is an empty text was calculated: Excel saves it as a text cell with an empty value."""
    parser = expat.ParserCreate(namespace_separator=" ")
    in_row, in_data, cells, elements, other, outside, mark, fed = False, False, 0, 0, 0, 0, 0, 0
    cell, in_value, uncalculated, first = None, False, 0, None          # cell: [its name, its type, has a formula, has a value, the value is not empty]

    def start(tag, attributes):
        nonlocal in_row, in_data, cells, elements, other, outside, mark, cell, in_value
        if tag == _MAIN + "row":
            if in_row:
                raise IngestError(NOT_A_WORKBOOK)          # a row inside a row would start the counting anew
            outside += parser.CurrentByteIndex - mark
            if outside > MAX_OTHER_BYTES:
                raise IngestError(TOO_SPREAD)
            in_row, cells, elements, mark = True, 0, 0, parser.CurrentByteIndex
        elif in_row:
            elements += 1
            cells += tag == _MAIN + "c"
            if tag == _MAIN + "c":
                cell = [attributes.get("r", "?"), attributes.get("t"), False, False, False]
            elif cell is not None and tag == _MAIN + "f":
                cell[2] = True
            elif cell is not None and tag == _MAIN + "v":
                cell[3], in_value = True, True
            if cells > MAX_SHEET_COLUMNS or elements > MAX_ROW_ELEMENTS:
                raise IngestError(TOO_SPREAD)
        else:
            if tag == _MAIN + "c":
                raise IngestError(NOT_A_WORKBOOK)          # a cell outside a row
            in_data = in_data or tag == _MAIN + "sheetData"
            other += 1
            if other > MAX_OTHER_ELEMENTS:
                raise IngestError(TOO_SPREAD)

    def end(tag):
        nonlocal in_row, in_data, mark, cell, in_value, uncalculated, first
        if tag == _MAIN + "row" and in_row:
            in_row, mark = False, parser.CurrentByteIndex
        elif tag == _MAIN + "sheetData":
            in_data = False
        elif tag == _MAIN + "v":
            in_value = False
        elif tag == _MAIN + "c" and cell is not None:
            name, kind, formula, value, text = cell
            if formula and not text and not (kind == "str" and value):
                uncalculated, first = uncalculated + 1, first or name
            cell = None

    def data(text):
        if in_data and not in_row and text.strip():
            raise IngestError(NOT_A_WORKBOOK)
        if in_value and cell is not None and text:
            cell[4] = True

    def doctype(*_):
        raise IngestError(NOT_A_WORKBOOK)                  # Excel never writes one, and it is how a small file declares enormous text

    parser.StartElementHandler, parser.EndElementHandler, parser.StartDoctypeDeclHandler = start, end, doctype
    parser.CharacterDataHandler = data
    try:
        with z.open(name) as fh:
            while block := fh.read(1 << 16):
                fed += len(block)
                parser.Parse(block, False)
                if fed - mark > MAX_ROW_BYTES or outside + (0 if in_row else fed - mark) > MAX_OTHER_BYTES:
                    raise IngestError(TOO_SPREAD)
                if clock.monotonic() > deadline:
                    raise IngestError(TOO_SPREAD)
            parser.Parse(b"", True)
    except (expat.ExpatError, zipfile.BadZipFile):
        raise IngestError("this Excel sheet could not be read (it is damaged); open it in Excel, save it again, and retry")
    return uncalculated, first


def _open_zip(data, max_memory_bytes=None):
    """(the ZIP file, the names of its sheet parts), after everything that can be checked without unpacking into memory."""
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise IngestError("this workbook is protected with a password, or is an old .xls file; in Excel remove the password or use Save As, Excel Workbook (.xlsx)")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        kind = None if data[:2] == b"PK" else binary_kind(data[:16], b"\x00" in data[:4096])
        raise IngestError(kind or NOT_A_WORKBOOK)
    if "xl/workbook.xml" not in z.namelist():
        raise IngestError(NOT_A_WORKBOOK)
    if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED_BYTES:
        raise IngestError(TOO_LARGE)
    _check_sizes(data, z)
    streamed, exempt = _sheet_parts(z)
    whole = MAX_WHOLE_BYTES if max_memory_bytes is None else min(MAX_WHOLE_BYTES, max_memory_bytes // 8)     # parsed XML takes several times its size
    held = sum(i.file_size for i in z.infolist()
               if i.filename not in exempt and not (i.filename.startswith("xl/media/") and i.filename.endswith((".png", ".jpg", ".jpeg", ".gif", ".emf", ".wmf"))))
    if held > whole:
        raise IngestError(TOO_LARGE)
    return z, streamed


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


def _require_scanned(wb, scans):
    """Every sheet the reader found must be one that was checked. If the two ever disagree about which part a sheet is, refuse."""
    if any(ws._worksheet_path not in scans for ws in wb.worksheets):
        raise IngestError(NOT_A_WORKBOOK)


def _rows(ws, deadline):
    """The rows of a sheet, within limits. A file of a few hundred bytes can name row 2,000,000,000, and the reader then makes up every empty
    row before it, so each row counts, empty or not."""
    ws.reset_dimensions()                                  # some programs write a wrong size into the file; count the cells that are there
    cells = 0
    for n, row in enumerate(ws.iter_rows(), start=1):
        cells += len(row)
        if n > MAX_SHEET_ROWS or len(row) > MAX_SHEET_COLUMNS or cells > MAX_SHEET_CELLS or (n % 4096 == 0 and clock.monotonic() > deadline):
            raise IngestError(TOO_SPREAD)
        yield row


def _choose_sheet(wb, wanted, warnings, deadline):
    if wanted is not None:
        for ws in wb.worksheets:
            if ws.title == wanted:
                return ws
        raise IngestError(f"sheet not found in the workbook; available: {[ws.title for ws in wb.worksheets]}")
    shown = [ws for ws in wb.worksheets if ws.sheet_state == "visible"]
    filled = []
    for ws in shown:
        if any(c.value is not None for row in _rows(ws, deadline) for c in row):
            filled.append(ws)
            if len(filled) > 1:
                break
    if not filled:
        raise IngestError("the workbook has no visible sheet with data in it")
    if len(filled) > 1:
        warnings.append(f"the workbook has several sheets with data; only the first one, {filled[0].title!r}, was read "
                        "(for another one, make it the first sheet, or use --table on the command line)")
    return filled[0]


def parse_xlsx(data, sheet=None, max_memory_bytes=None) -> RawTable:
    deadline = clock.monotonic() + MAX_READ_SECONDS
    z, sheets = _open_zip(data, max_memory_bytes)
    with z:
        scans = {name: _scan_sheet(z, name, deadline) for name in sheets}             # every sheet is checked, read or not
    wb = _load(data, data_only=True)
    try:
        _require_scanned(wb, scans)
        warnings = []
        ws = _choose_sheet(wb, sheet, warnings, deadline)
        uncalculated, first = scans[ws._worksheet_path]
        if uncalculated:
            raise IngestError(f"{uncalculated} cell(s) hold a formula whose result was never saved (the first is {first}); "
                              "open the workbook in Excel, save it, and try again")
        return _read(ws, warnings, max_memory_bytes, deadline)
    except IngestError:
        raise
    except Exception as exc:
        raise IngestError(f"this Excel sheet could not be read ({type(exc).__name__}); open it in Excel, save it again, and retry")
    finally:
        wb.close()


def _read(ws, warnings, max_memory_bytes, deadline):
    header, width, trimmed = None, 0, 0
    rows, numbers, issues, n = [], [], [], 0
    for cells in _rows(ws, deadline):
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
    deadline = clock.monotonic() + MAX_READ_SECONDS
    z, sheets = _open_zip(data)
    with z:
        scans = {name: _scan_sheet(z, name, deadline) for name in sheets}
    wb = _load(data, data_only=True)
    try:
        _require_scanned(wb, scans)
        for cells in _rows(_choose_sheet(wb, None, [], deadline), deadline):
            names = ["" if c.value is None else str(_value(c.value)).strip() for c in cells]
            if any(names):
                while names and not names[-1]:
                    names.pop()
                return names
    finally:
        wb.close()
    return []
