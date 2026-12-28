"""The old Excel format (.xls), read with xlrd. Pure Python on purpose: a compiled reader is refused on computers where Windows allows only
signed code. The rows mean the same as in an .xlsx file (datapipe/xlsx.py builds the table for both). Formulas are never evaluated, the value
saved in the file is read; macros are not looked at."""
import io

from .errors import IngestError
from .xlsx import TableRows, _value

_UNREADABLE = ("this file ends in .xls but cannot be read as an old Excel workbook (it may be damaged, protected with a password, or another "
               "kind of file that was renamed); open it in Excel and save it as .xlsx")


def _open(data):
    import xlrd
    if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":            # xlrd would also take a bare BIFF stream; a workbook saved by a program is this
        raise IngestError(_UNREADABLE)
    try:
        return xlrd.open_workbook(file_contents=data, on_demand=True, ragged_rows=True, logfile=io.StringIO())
    except Exception:                                                  # a library reading a file nobody has checked
        raise IngestError(_UNREADABLE)


def _rows(book, sheet):
    """(cells, columns holding an error) for each row that has anything in it."""
    import xlrd
    from openpyxl.utils.datetime import MAC_EPOCH, WINDOWS_EPOCH, from_excel
    epoch = MAC_EPOCH if book.datemode else WINDOWS_EPOCH
    for r in range(sheet.nrows):
        cells, errors = [], set()
        for c, (kind, value) in enumerate(zip(sheet.row_types(r), sheet.row_values(r))):
            if kind in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK) or value == "":
                cells.append(None)
            elif kind == xlrd.XL_CELL_DATE:
                cells.append(from_excel(value, epoch))
            elif kind == xlrd.XL_CELL_BOOLEAN:
                cells.append(bool(value))
            elif kind == xlrd.XL_CELL_ERROR:
                cells.append(None)
                errors.add(c)
            else:
                cells.append(value)
        while cells and cells[-1] is None and len(cells) - 1 not in errors:
            cells.pop()
        if cells:
            yield cells, errors


def _choose(book, wanted, warnings):
    """The sheet to read: the one asked for, or the first visible one with anything in it."""
    names = book.sheet_names()
    if wanted is not None:
        if wanted not in names:
            raise IngestError(f"sheet not found in the workbook; available: {names}")
        return book.sheet_by_name(wanted)
    chosen = []
    for name in names:
        sheet = book.sheet_by_name(name)
        if not sheet.visibility and next(_rows(book, sheet), None):
            chosen.append(sheet)
            if len(chosen) > 1:
                break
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
    book, warnings, found = _open(data), [], TableRows(max_memory_bytes)

    def work():
        for cells, errors in _rows(book, _choose(book, sheet, warnings)):
            found.add(cells, errors)
        return found.table("xls", warnings)
    return _guarded(work)


def read_header(path, *, max_bytes):
    """Only the column names, for the check that a schema fits the file."""
    with open(path, "rb") as fh:
        data = fh.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise IngestError("this workbook is too large to read once unpacked; save the sheet as CSV UTF-8 instead (a CSV file can be any size)")
    book = _open(data)

    def work():
        cells, _ = next(_rows(book, _choose(book, None, [])), ([], set()))
        names = ["" if v is None else str(_value(v)).strip() for v in cells]
        while names and not names[-1]:
            names.pop()
        return names
    return _guarded(work)
