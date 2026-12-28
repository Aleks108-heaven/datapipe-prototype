"""The old Excel format (.xls), read with xlrd. Pure Python on purpose: a compiled reader is refused on computers where Windows allows only
signed code. The rows mean the same as in an .xlsx file (datapipe/xlsx.py builds the table for both). Formulas are never evaluated, the value
saved in the file is read; macros are not looked at.

A file nobody has checked is read here, so it is held to limits: its size (the whole sheet is in memory at once, and xlrd cannot be stopped half
way), the number of sheets, the text its cells show (one long text can be shown by every cell), the time, and no formula of a defined name is
evaluated."""
import io
import time as clock

from .errors import IngestError
from .xlsx import (HEADER_SECONDS, MAX_CELL_CHARS, MAX_READ_SECONDS, MAX_UNPACKED_BYTES, TOO_LARGE, TableRows, _ERROR, _HEADER_LOCK,
                   _value, format_kinds, moment)

MAX_XLS_BYTES = 64 * 1024 ** 2                # an .xls holds 65,536 rows at most; a real one is far smaller than this
MAX_HEADER_BYTES = 16 * 1024 ** 2             # the look at the column names while a form is being filled in
MAX_SHEETS = 1_000
_DURATION = 100                               # our own kind of cell beside xlrd's (0 to 6): a duration, such as 36:00 in the format [h]:mm
_TOO_BIG = "this .xls file is larger than 64 MB; open it in Excel and save it as .xlsx or CSV UTF-8"
_TOO_SLOW = "this .xls file takes too long to read; open it in Excel and save it as .xlsx or CSV UTF-8"

_UNREADABLE = ("this file ends in .xls but cannot be read as an old Excel workbook (it may be damaged, protected with a password, or another "
               "kind of file that was renamed); open it in Excel and save it as .xlsx")


def _open(data):
    import xlrd
    if len(data) > MAX_XLS_BYTES:
        raise IngestError(_TOO_BIG)
    # Opening a workbook, xlrd works out the formula of every defined name. Nothing here uses names, and a few bytes of them can ask for
    # enormous work, so that step is switched off (datapipe is the only user of xlrd in its process).
    xlrd.book.Book.names_epilogue = lambda self: None
    if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":            # xlrd would also take a bare BIFF stream; a workbook saved by a program is this
        raise IngestError(_UNREADABLE)
    try:
        book = xlrd.open_workbook(file_contents=data, on_demand=True, ragged_rows=True, logfile=io.StringIO())
    except Exception:                                                  # a library reading a file nobody has checked
        raise IngestError(_UNREADABLE)
    if len(book.sheet_names()) > MAX_SHEETS:
        raise IngestError(TOO_LARGE)
    _mark_durations(book)
    return book


def _mark_durations(book):
    """xlrd calls a duration a date and hands out its number only, so 36:00 would read as noon on 1 January 1900. The sheets, which are read after
    this, take the kind of a number from this table of the workbook."""
    codes = {key: known.format_str or "" for key, known in book.format_map.items()}
    kinds = format_kinds(codes.values())
    durations = {key for key, code in codes.items() if kinds[code] == (True, True)}
    for xf in book.xf_list:
        if xf.format_key in durations:
            book._xf_index_to_xl_type_map[xf.xf_index] = _DURATION


class _Limits:
    """What one reading may still use."""

    def __init__(self, max_memory_bytes, seconds):
        self.text = MAX_UNPACKED_BYTES if max_memory_bytes is None else max_memory_bytes // 8      # text takes several times its size
        self.until = clock.monotonic() + seconds

    def check_time(self):
        if clock.monotonic() > self.until:
            raise IngestError(_TOO_SLOW)

    def count(self, value):
        self.text -= len(value)
        if len(value) > MAX_CELL_CHARS or self.text < 0:
            raise IngestError(TOO_LARGE)


def _rows(sheet, datemode, limits):
    """(cells, columns holding an error) for each row that has anything in it."""
    import xlrd
    for r in range(sheet.nrows):
        if not r % 1000:
            limits.check_time()
        cells, errors = [], set()
        for c, (kind, value) in enumerate(zip(sheet.row_types(r), sheet.row_values(r))):
            if kind in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK) or value == "":
                cells.append(None)
            elif kind in (xlrd.XL_CELL_DATE, _DURATION):
                when = moment(value, bool(datemode), kind == _DURATION)
                cells.append(when)
                if when is _ERROR:
                    errors.add(c)
            elif kind == xlrd.XL_CELL_BOOLEAN:
                cells.append(bool(value))
            elif kind == xlrd.XL_CELL_ERROR:
                cells.append(None)
                errors.add(c)
            else:
                if isinstance(value, str):
                    limits.count(value)                # before anything makes a copy of it
                cells.append(value)
        while cells and cells[-1] is None and len(cells) - 1 not in errors:
            cells.pop()
        if cells:
            yield cells, errors


def _choose(book, wanted, warnings, limits):
    """The sheet to read: the one asked for, or the first visible one with anything in it."""
    names = book.sheet_names()
    if wanted is not None:
        if wanted not in names:
            raise IngestError(f"sheet not found in the workbook; available: {names}")
        return book.sheet_by_name(wanted)
    chosen = []
    for number, name in enumerate(names):
        limits.check_time()
        sheet = book.sheet_by_index(number)
        probe = _Limits(None, limits.until - clock.monotonic())       # looking for the sheet does not use up the text allowance
        if not sheet.visibility and next(_rows(sheet, book.datemode, probe), None):
            chosen.append(sheet)
            if len(chosen) > 1:
                break
        if not chosen or sheet is not chosen[0]:
            book.unload_sheet(number)                                   # only the one that is read stays in memory
    if not chosen:
        raise IngestError("the workbook has no visible sheet with data in it")
    if len(chosen) > 1:
        warnings.append(f"the workbook has several sheets with data; only the first one, {chosen[0].name[:60]!r}, was read "
                        "(for another one, make it the first sheet, or use --table on the command line)")
    return chosen[0]


def _guarded(work):
    try:
        return work()
    except IngestError:
        raise
    except Exception:
        raise IngestError(_UNREADABLE)


def parse_xls(data, sheet=None, max_memory_bytes=None):
    limits = _Limits(max_memory_bytes, MAX_READ_SECONDS)
    book, warnings, found = _open(data), [], TableRows(max_memory_bytes)

    def work():
        for cells, errors in _rows(_choose(book, sheet, warnings, limits), book.datemode, limits):
            found.add(cells, errors)
        return found.table("xls", warnings)
    return _guarded(work)


def read_header(path, *, max_bytes, max_memory_bytes):
    """Only the column names, for the check that a schema fits the file. One at a time, and with tighter limits than a run."""
    with _HEADER_LOCK:
        with open(path, "rb") as fh:
            data = fh.read(min(max_bytes, MAX_HEADER_BYTES) + 1)
        if len(data) > min(max_bytes, MAX_HEADER_BYTES):
            raise IngestError(TOO_LARGE)                    # no look ahead for a file this big; the run itself reads it
        limits = _Limits(max_memory_bytes, HEADER_SECONDS)
        book = _open(data)

        def work():
            sheet = _choose(book, None, [], limits)
            cells, _ = next(_rows(sheet, book.datemode, limits), ([], set()))
            names = ["" if v is None else str(_value(v)).strip() for v in cells]
            while names and not names[-1]:
                names.pop()
            return names
        return _guarded(work)
