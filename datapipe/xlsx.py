"""Excel workbooks (.xlsx, .xlsm) -> RawTable. Read only; formulas give the result Excel last saved, macros are ignored.

Excel stores every number as a binary float and shows at most 15 digits, so a number is read as the 15-digit decimal Excel shows (1.1, not
1.1000000000000001) and a whole number as an integer. A date cell becomes ISO text (2026-01-05), with the time only when it has one.
Nothing is guessed: a cell that holds an Excel error (#DIV/0!, #N/A) sets its row aside, and a formula that was never calculated is refused.

A workbook is a ZIP file that anyone can craft, so it is read here, by one reader, piece by piece: only the parts that are needed (the list of
sheets, the shared texts, the cell formats and one sheet), each with a limit on what is really unpacked, and nothing kept of a sheet but its
rows. An earlier version checked the file and then handed it to a library that read it by rules of its own; every difference between the two
was a way around the check."""
import io
import posixpath
import re
import threading
import time as clock
import zipfile
import zlib
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from xml.parsers import expat

from .errors import IngestError
from .ingest import _MEM_CHECK_EVERY, RawTable, _check_memory, binary_kind, check_header, trimmed_warning

MAX_UNPACKED_BYTES = 2 * 1024 ** 3            # an .xlsx is a ZIP file: a tiny one can unpack to terabytes
MAX_WHOLE_BYTES = 512 * 1024 ** 2             # the shared texts and the formats are held in memory
MAX_LIST_BYTES = 16 * 1024 ** 2               # the list of sheets and where they are
MAX_SHEET_ROWS, MAX_SHEET_COLUMNS = 1_048_576, 16_384          # what Excel itself can hold
MAX_SHEET_CELLS = 100_000_000                 # cells in the file plus the gaps up to the last filled one in each row
MAX_ROW_BYTES = 64 * 1024 ** 2                # text of one row, and the most the XML reader may be given without finishing anything
MAX_CELL_CHARS = 1_000_000                    # Excel itself stops at 32,767
MAX_NUMBER_CHARS = 100                        # Excel writes a number in about two dozen; thousands of digits are only there to fill memory
MAX_FORMAT_CHARS = 255                        # Excel's own limit for a number format
MAX_FORMATS = 10_000                          # different ones in a workbook; Excel itself stops at a few hundred
MAX_READ_SECONDS = 600
HEADER_SECONDS = 60                           # the look at the column names that the page asks for while a form is being filled in
_HEADER_LOCK = threading.Lock()               # one at a time: each holds a whole workbook
NOT_A_WORKBOOK = "this file ends in .xlsx but is not an Excel workbook (it may be damaged, or another kind of file that was renamed)"
TOO_LARGE = "this workbook is too large to read once unpacked; save the sheet as CSV UTF-8 instead (a CSV file can be any size)"
TOO_SPREAD = ("this sheet claims more rows or cells than a table can have (a few cells very far from the rest do this); delete the empty rows "
              "and columns, save the workbook, and try again, or save the sheet as CSV UTF-8")
_OLD_OFFICE = bytes.fromhex("d0cf11e0 a1b11ae1")     # how every file of the old Office formats (and an encrypted workbook) begins
_REF = re.compile(r"([A-Z]{1,3})[0-9]{1,7}")


# Every character that XML, and so an .xlsx file, cannot hold. The files datapipe writes are kept clear of them (workbook.py, formout.py).
_FORBIDDEN = [*range(0x00, 0x09), 0x0B, 0x0C, *range(0x0E, 0x20), *range(0xD800, 0xE000), 0xFFFE, 0xFFFF]
NOT_IN_XML = re.compile("[" + "".join(map(chr, _FORBIDDEN)) + "]")
_ESCAPE = re.compile(r"_x([0-9A-Fa-f]{4})_")


def _unescape(text):
    """The text as Excel shows it. A character that XML cannot hold is written as _xHHHH_ (_x000D_ is a carriage return), and a text that itself
    looks like that has its underscore written as _x005F_. Half a character and the NUL stay as they are written."""
    if "_x" not in text:
        return text

    def char(found):
        code = int(found.group(1), 16)
        return found.group(0) if code == 0 or 0xD800 <= code <= 0xDFFF else chr(code)
    return _ESCAPE.sub(char, text)


class _Error(str):
    """Its one instance stands for any Excel error value, so that the cell counts as filled. No text in a file can be it."""


_ERROR = _Error("#ERROR")


class _Enough(Exception):
    """Stops the reading of a part once what was wanted is known."""


def _stream(z, name, start, end=None, text=None, *, limit, deadline):
    """Feed one part to the XML reader in pieces. Handlers get local element names; what is unpacked is counted, whatever the file claims."""
    parser = expat.ParserCreate(namespace_separator=" ")
    fed = mark = 0

    def on_start(tag, attributes):
        nonlocal mark
        mark = fed
        start(tag.rsplit(" ", 1)[-1], attributes)

    def on_end(tag):
        nonlocal mark
        mark = fed
        if end:
            end(tag.rsplit(" ", 1)[-1])

    def on_text(data):
        nonlocal mark
        mark = fed
        if text:
            text(data)

    def doctype(*_):
        raise IngestError(NOT_A_WORKBOOK)                  # Excel never writes one, and it is how a small file declares enormous text

    parser.StartElementHandler, parser.EndElementHandler, parser.CharacterDataHandler = on_start, on_end, on_text
    parser.StartDoctypeDeclHandler = doctype
    with z.open(name) as fh:
        while block := fh.read(1 << 16):
            fed += len(block)
            if fed > limit:
                raise IngestError(TOO_LARGE)
            parser.Parse(block, False)
            if fed - mark > MAX_ROW_BYTES or clock.monotonic() > deadline:
                raise IngestError(TOO_SPREAD)
        parser.Parse(b"", True)


class _Book:
    """What is needed from a workbook before a sheet can be read."""

    def __init__(self, data, max_memory_bytes, deadline):
        if data[:8] == _OLD_OFFICE:
            raise IngestError("this workbook is protected with a password, or is an old .xls file; in Excel remove the password or use Save As, Excel Workbook (.xlsx)")
        try:
            self.zip = zipfile.ZipFile(io.BytesIO(data))
        except Exception:                                   # a damaged ZIP fails in more ways than BadZipFile (NotImplementedError among them)
            kind = None if data[:2] == b"PK" else binary_kind(data[:16], b"\x00" in data[:4096])
            raise IngestError(kind or NOT_A_WORKBOOK)
        names = self.zip.NameToInfo
        if "xl/workbook.xml" not in names or "xl/_rels/workbook.xml.rels" not in names:
            raise IngestError(NOT_A_WORKBOOK)
        if sum(i.file_size for i in self.zip.infolist()) > MAX_UNPACKED_BYTES:
            raise IngestError(TOO_LARGE)
        self.deadline = deadline
        self.memory = max_memory_bytes
        held = MAX_WHOLE_BYTES if max_memory_bytes is None else min(MAX_WHOLE_BYTES, max_memory_bytes // 8)     # text takes several times its size
        try:
            relations = self._relations()
            self.sheets = []                                # (title, part, shown) of the worksheets, in the order of the tabs
            self.date1904 = False
            self._list_sheets(relations)
            shared = next((part for kind, part in relations.values() if kind == "sharedStrings"), "xl/sharedStrings.xml")
            styles = next((part for kind, part in relations.values() if kind == "styles"), "xl/styles.xml")
            self.strings = self._strings(shared, held) if shared in names else []
            self.dates, self.durations = self._formats(styles, held) if styles in names else (set(), set())
        except IngestError:
            raise
        except Exception as exc:                            # a damaged part fails in the ZIP or XML library in many ways
            raise IngestError(f"this Excel workbook could not be read ({type(exc).__name__}); open it in Excel, save it again, and retry")

    def _relations(self):
        found = {}

        def start(tag, attributes):
            if tag == "Relationship" and attributes.get("TargetMode") != "External":
                target = attributes.get("Target", "")
                target = target[1:] if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
                found[attributes.get("Id")] = (attributes.get("Type", "").rsplit("/", 1)[-1], target)

        _stream(self.zip, "xl/_rels/workbook.xml.rels", start, limit=MAX_LIST_BYTES, deadline=self.deadline)
        return found

    def _list_sheets(self, relations):
        def start(tag, attributes):
            if tag == "workbookPr":
                self.date1904 = attributes.get("date1904") in ("1", "true")
            elif tag == "sheet":
                link = next((v for k, v in attributes.items() if k.endswith(" id")), None)          # r:id, whatever the namespace
                kind, part = relations.get(link, (None, None))
                if kind == "worksheet" and part in self.zip.NameToInfo:
                    self.sheets.append((attributes.get("name", ""), part, attributes.get("state", "visible") == "visible"))

        _stream(self.zip, "xl/workbook.xml", start, limit=MAX_LIST_BYTES, deadline=self.deadline)

    def _strings(self, part, limit):
        strings, pieces, inside, phonetic, length = [], [], False, False, 0

        def start(tag, _):
            nonlocal inside, phonetic, length
            if tag == "si":
                pieces.clear()
                length = 0
            elif tag == "rPh":                             # the reading aid of East Asian text, not part of the value
                phonetic = True
            elif tag == "t":
                inside = not phonetic

        def end(tag):
            nonlocal inside, phonetic
            if tag == "t":
                inside = False
            elif tag == "rPh":
                phonetic = False
            elif tag == "si":
                strings.append(_unescape("".join(pieces)))

        def data(text):
            nonlocal length
            if inside:
                length += len(text)
                if length > MAX_CELL_CHARS:
                    raise IngestError(TOO_LARGE)
                pieces.append(text)

        _stream(self.zip, part, start, end, data, limit=limit, deadline=self.deadline)
        return strings

    def _formats(self, part, limit):
        """(numbers of the cell styles that show a date or time, those that show a duration)."""
        from openpyxl.styles.numbers import BUILTIN_FORMATS
        custom, styles, inside = {}, [], None

        def start(tag, attributes):
            nonlocal inside
            if tag in ("numFmts", "cellXfs"):
                inside = tag
            elif tag == "numFmt" and inside == "numFmts":
                custom[int(attributes.get("numFmtId", -1))] = attributes.get("formatCode", "")
            elif tag == "xf" and inside == "cellXfs":
                styles.append(int(attributes.get("numFmtId", 0)))

        def end(tag):
            nonlocal inside
            if tag == inside:
                inside = None

        _stream(self.zip, part, start, end, limit=limit, deadline=self.deadline)
        codes = [custom.get(n, BUILTIN_FORMATS.get(n, "General")) for n in styles]
        kinds = format_kinds(codes)
        return ({i for i, code in enumerate(codes) if kinds[code][0]}, {i for i, code in enumerate(codes) if kinds[code][1]})

    def _cell(self, kind, style, raw, inline):
        """The value of one cell, or _ERROR."""
        if kind == "inlineStr":
            return inline or None
        if raw == "":
            return None
        if kind == "s":
            if int(raw) < 0:                               # Python would count from the end and hand out another cell's text
                raise ValueError("negative shared text number")
            return self.strings[int(raw)]
        if kind == "b":
            return raw in ("1", "true")
        if kind == "e":
            return _ERROR
        if kind == "str":
            return _unescape(raw)
        if kind == "d":
            return datetime.fromisoformat(raw.rstrip("Z"))
        if len(raw) > MAX_NUMBER_CHARS:
            raise ValueError("a number with more digits than a spreadsheet writes")
        number = float(raw) if any(c in raw for c in ".eEnN") else int(raw)
        if isinstance(number, float) and not (-1e308 < number < 1e308):
            return _ERROR
        if style in self.dates:
            return moment(number, self.date1904, style in self.durations)
        return number

    def rows(self, part, on_row):
        """Call on_row(values, columns holding an error) for each row of a sheet that has anything in it; values end at the last filled cell.
        Returns (how many formulas have no saved result, the first such cell). A formula whose result is an empty text was calculated: Excel
        saves it as a text cell with an empty value."""
        previous, total, uncalculated, first = 0, 0, 0, None
        reached = None                                      # the last cell begun: says where to look when the sheet is damaged
        title = next((name for name, p, _ in self.sheets if p == part), "")[:60]
        row, cell, buffer = None, None, None               # cell: [reference, column, type, style, formula?, value?, {"v": [...], "t": [...]}]
        held = in_cell = 0                                  # characters of the row and of the cell, counted as they arrive
        texts_held = 0                                      # characters of text in the cells so far, counted for every cell that shows it
        # A workbook stores a repeated text once, but the table, the copies made while cleaning it and clean.csv hold it for every cell
        text_budget = MAX_UNPACKED_BYTES if self.memory is None else self.memory // 8
        phonetic = False

        def start(tag, attributes):
            nonlocal previous, row, cell, buffer, held, in_cell, phonetic, reached
            if tag == "row":
                if row is not None:
                    raise IngestError(NOT_A_WORKBOOK)
                number = int(attributes.get("r", previous + 1))
                if number <= previous or number > MAX_SHEET_ROWS:
                    raise IngestError(TOO_SPREAD)
                previous, row, held = number, {"values": {}, "errors": set(), "column": -1, "cells": 0}, 0
            elif tag == "c":
                if row is None or cell is not None:
                    raise IngestError(NOT_A_WORKBOOK)
                ref = attributes.get("r")
                column = row["column"] + 1
                if ref is not None:
                    letters = _REF.fullmatch(ref)
                    if not letters:
                        raise IngestError(NOT_A_WORKBOOK)
                    column = -1
                    for letter in letters.group(1):
                        column = (column + 1) * 26 + ord(letter) - ord("A")
                row["column"], row["cells"] = column, row["cells"] + 1
                if column >= MAX_SHEET_COLUMNS or row["cells"] > MAX_SHEET_COLUMNS:
                    raise IngestError(TOO_SPREAD)
                in_cell = 0
                reached = ref
                cell = [ref or "?", column, attributes.get("t", "n"), int(attributes.get("s", 0)), False, False, {"v": [], "t": []}]
            elif cell is not None:
                if tag == "f":
                    cell[4] = True
                elif tag == "v":
                    cell[5], buffer = True, cell[6]["v"]
                elif tag == "rPh":
                    phonetic = True
                elif tag == "t" and not phonetic:
                    buffer = cell[6]["t"]

        def data(text):
            nonlocal held, in_cell
            if buffer is not None:
                held, in_cell = held + len(text), in_cell + len(text)
                if held > MAX_ROW_BYTES or in_cell > MAX_CELL_CHARS:
                    raise IngestError(TOO_LARGE)
                buffer.append(text)

        def end(tag):
            nonlocal row, cell, buffer, total, uncalculated, first, phonetic, texts_held
            if tag in ("v", "t"):
                buffer = None
            elif tag == "rPh":
                phonetic = False
            elif tag == "c" and cell is not None:
                ref, column, kind, style, formula, has_value, texts = cell
                raw = "".join(texts["v"])
                if formula and not raw and not (kind == "str" and has_value):
                    uncalculated, first = uncalculated + 1, first or ref
                value = self._cell(kind, style, raw, _unescape("".join(texts["t"])))
                if value is not None and value != "":
                    if isinstance(value, str) and value is not _ERROR:
                        texts_held += len(value)
                        if texts_held > text_budget:
                            raise IngestError(TOO_LARGE)
                    row["values"][column] = value
                    if value is _ERROR:
                        row["errors"].add(column)
                cell, buffer = None, None
            elif tag == "row" and row is not None:
                width = max(row["values"], default=-1) + 1
                total += max(width, row["cells"])
                if total > MAX_SHEET_CELLS:
                    raise IngestError(TOO_SPREAD)
                if width:
                    values = [None] * width
                    for column, value in row["values"].items():
                        values[column] = value
                    on_row(values, row["errors"])
                row = None

        try:
            _stream(self.zip, part, start, end, data, limit=MAX_UNPACKED_BYTES, deadline=self.deadline)
        except (IngestError, _Enough):
            raise
        except (zipfile.BadZipFile, zlib.error, EOFError) as exc:        # the stored bytes are damaged: no cell to point at
            raise IngestError(f"this Excel sheet could not be read ({type(exc).__name__}); open it in Excel, save it again, and retry")
        except Exception as exc:
            where = f" at or just after cell {reached}" if reached else ""
            raise IngestError(f"the sheet {title!r} could not be read{where} ({type(exc).__name__}); open it in Excel, save it again, and retry")
        return uncalculated, first

    def choose(self, wanted, warnings):
        """The part of the sheet to read: the one asked for, or the first visible one with anything in it."""
        if wanted is not None:
            for title, part, _ in self.sheets:
                if title == wanted:
                    return part
            raise IngestError(f"sheet not found in the workbook; available: {[title for title, _, _ in self.sheets]}")

        def filled(part):
            def found(*_):
                raise _Enough
            try:
                self.rows(part, found)
            except _Enough:
                return True
            return False

        chosen = []
        for title, part, shown in self.sheets:
            if shown and filled(part):
                chosen.append((title, part))
                if len(chosen) > 1:
                    break
        if not chosen:
            raise IngestError("the workbook has no visible sheet with data in it")
        if len(chosen) > 1:
            warnings.append(f"the workbook has several sheets with data; only the first one, {chosen[0][0]!r}, was read "
                            "(for another one, make it the first sheet, or use --table on the command line)")
        return chosen[0][1]


def format_kinds(codes):
    """{format: (shows a date or time, shows a duration)}, each different format looked at once: a small file can have millions of cell styles that
    all name the same one. Excel allows 255 characters in a format; a longer one is not taken for a date."""
    from openpyxl.styles.numbers import is_date_format, is_timedelta_format
    different = set(codes)
    if len(different) > MAX_FORMATS:                       # with this and the length, the work below stays under a second or two
        raise IngestError(TOO_LARGE)
    return {code: (is_date_format(code), is_timedelta_format(code)) if len(code) <= MAX_FORMAT_CHARS else (False, False) for code in different}


def moment(number, date1904, duration):
    """The date, time or duration behind the number of a cell, or _ERROR where there is none (Excel shows ##### for those). For both formats."""
    from openpyxl.utils.datetime import MAC_EPOCH, WINDOWS_EPOCH, from_excel
    if number < 0 and not duration:
        return _ERROR
    try:
        return from_excel(number, MAC_EPOCH if date1904 else WINDOWS_EPOCH, timedelta=duration)
    except (ValueError, OverflowError):
        return _ERROR


def _duration(v):
    """36:00:00, the way Excel shows it, not Python's "1 day, 12:00:00"."""
    seconds = round(v.total_seconds())
    minutes, second = divmod(abs(seconds), 60)
    return f"{'-' if seconds < 0 else ''}{minutes // 60:02}:{minutes % 60:02}:{second:02}"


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
    if isinstance(v, timedelta):
        return _duration(v)
    return str(v)


class TableRows:
    """What the rows of a sheet become, for both Excel formats: the first filled row names the columns, every later one is a record."""

    def __init__(self, max_memory_bytes):
        self.max_memory_bytes = max_memory_bytes
        self.header, self.width, self.trimmed, self.n = None, 0, 0, 0
        self.rows, self.numbers, self.issues = [], [], []

    def add(self, cells, errors):
        values = [_value(v) for v in cells]
        if self.header is None:
            names = ["" if v is None else str(v) for v in values]
            if any(not name.strip() for name in names):
                raise IngestError("the first filled row of the sheet must hold a name for every column, and one is empty; "
                                  "delete title rows above the table, or give the column a name")
            self.header, self.trimmed = check_header(names)
            self.width = len(self.header)
            return
        self.n += 1
        n, header, width = self.n, self.header, self.width
        if n % max(1, min(_MEM_CHECK_EVERY, 200_000 // width)) == 0:          # a row takes the header's width however little of it is filled
            _check_memory(n, width, self.max_memory_bytes, partial=True)
        if n * width > MAX_SHEET_CELLS:
            raise IngestError(TOO_LARGE)
        if len(values) > width:
            self.issues.append((n, f"expected {width} fields, found {len(values)}"))
            return
        if errors:
            self.issues.append((n, f"the cell in column {header[min(errors)][:80]!r} holds an Excel error or an impossible date instead of a value"))     # repeated per row
            return
        clean = [v.strip() if isinstance(v, str) else v for v in values]
        if any(isinstance(a, str) and a != b for a, b in zip(values, clean)):
            self.trimmed += 1
        clean += [None] * (width - len(clean))
        self.rows.append(dict(zip(header, clean)))
        self.numbers.append(n)

    def table(self, format_, warnings):
        if self.trimmed:
            warnings.append(trimmed_warning(self.trimmed))
        if not self.rows and not self.issues:
            warnings.append("file has a header but no data rows")
        return RawTable(format_, self.header or [], self.rows, self.numbers, self.issues, warnings)


def parse_xlsx(data, sheet=None, max_memory_bytes=None) -> RawTable:
    book = _Book(data, max_memory_bytes, clock.monotonic() + MAX_READ_SECONDS)
    warnings, found = [], TableRows(max_memory_bytes)

    with book.zip:
        part = book.choose(sheet, warnings)
        failed = []

        def checked(cells, errors):                    # a formula without a result says more than whatever its empty cell would cause
            if not failed:
                try:
                    found.add(cells, errors)
                except IngestError as exc:
                    failed.append(exc)

        uncalculated, first = book.rows(part, checked)
        title = next(name for name, p, _ in book.sheets if p == part)[:60]
    if uncalculated:
        raise IngestError(f"{uncalculated} cell(s) hold a formula whose result was never saved (the first is {first} on the sheet {title!r}); "
                          "open the workbook in Excel, save it, and try again")
    if failed:
        raise failed[0]
    return found.table("xlsx", warnings)


def read_header(path, *, max_bytes, max_memory_bytes):
    """Only the column names, for the check that a schema fits the file."""
    with _HEADER_LOCK:
        with open(path, "rb") as fh:
            data = fh.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise IngestError("this workbook is too large to read once unpacked; save the sheet as CSV UTF-8 instead (a CSV file can be any size)")
        return _header(data, max_memory_bytes)


def _header(data, max_memory_bytes):
    book = _Book(data, max_memory_bytes, clock.monotonic() + HEADER_SECONDS)
    names = []

    def first(cells, _):
        names.extend("" if v is None else str(_value(v)).strip() for v in cells)
        if any(names):
            raise _Enough
        names.clear()

    with book.zip:
        try:
            book.rows(book.choose(None, []), first)
        except _Enough:
            pass
    while names and not names[-1]:
        names.pop()
    return names
