"""A finished run as one Excel workbook: the cleaned data, the rows set aside with the reason, and a sheet about the columns.

Double-clicking clean.csv opens it in Excel with the wrong alphabet (a CSV file cannot say that it is UTF-8 in a way Excel trusts), and codes such as
00123 lose their zeros. In a workbook every cell carries its type, so neither happens. The CSV stays the file of record: its checksum is in the audit
log; this workbook is a copy made from it on request."""
import csv
import io
import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation

MAX_SOURCE_BYTES = 50 * 1024 ** 2          # building a workbook takes far more memory and time than the CSV; beyond this, use the CSV
MAX_ROWS = 1_048_575                       # what a sheet holds under its header row
MAX_CELL = 32_767
_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")        # characters an .xlsx file cannot carry


class TooBig(Exception):
    pass


def possible(run):
    try:
        return sum((run / n).stat().st_size for n in ("clean.csv", "quarantine.csv") if (run / n).is_file()) <= MAX_SOURCE_BYTES and (run / "clean.csv").is_file()
    except OSError:
        return False


def _kind(stats):
    """number / date / text, from the statistics the run recorded for the column (only a number has a sum, only a date a range without one)."""
    if not stats or "note" in stats:
        return "text"
    return "number" if "sum" in stats else "date" if "min" in stats else "text"


def _converted(text, kind):
    """The value to store, or the text itself when Excel would change it (it keeps 15 digits)."""
    if text == "":
        return None
    try:
        if kind == "number":
            d = Decimal(text)
            if len(d.as_tuple().digits) <= 15:
                return int(d) if d == d.to_integral_value() and "." not in text else float(d)
        elif kind == "date" and date.fromisoformat(text).year >= 1900:
            return date.fromisoformat(text)
    except (ValueError, InvalidOperation):
        pass
    return text


def build(run):
    """The bytes of the workbook for a run folder. TooBig when a sheet cannot hold it."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font
    profile = (json.loads((run / "result.json").read_text(encoding="utf-8")).get("results") or {}).get("profile") or {}
    wb = Workbook(write_only=True)

    def cell(ws, value, bold=False):
        if isinstance(value, str):
            if len(value) > MAX_CELL:
                raise TooBig("a value is longer than an Excel cell can hold; use the CSV file")
            c = WriteOnlyCell(ws, _CONTROL.sub("", value))
            c.data_type = "s"                                  # text stays text: "=SUM(1,1)" is never a formula, "00123" never a number
        else:
            c = WriteOnlyCell(ws, value)
            if isinstance(value, date):
                c.number_format = "yyyy-mm-dd"
        if bold:
            c.font = Font(bold=True)
        return c

    def sheet(title, header, rows, kinds):
        ws = wb.create_sheet(title)
        ws.freeze_panes = "A2"
        for i, name in enumerate(header):
            ws.column_dimensions[_letter(i)].width = max(10, min(40, len(name) + 4))
        ws.append([cell(ws, name, bold=True) for name in header])
        for n, row in enumerate(rows, start=1):
            if n > MAX_ROWS:
                raise TooBig("there are more rows than an Excel sheet can hold (1,048,576); use the CSV file")
            ws.append([None if (v := _converted(text, kind)) is None else cell(ws, v) for text, kind in zip(row, kinds)])

    with open(run / "clean.csv", encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, [])
        sheet("Cleaned data", header, reader, [_kind(profile.get(name)) for name in header])
    if (run / "quarantine.csv").is_file():
        with open(run / "quarantine.csv", encoding="utf-8", newline="") as fh:
            reader = csv.reader(fh)
            header = next(reader, [])
            sheet("Rows set aside", header, reader, ["number"] + ["text"] * (len(header) - 1))
    if profile:
        keys = ["distinct", "min", "max", "sum"]
        rows = ([name, str(s["rows"] - s["nulls"]), str(s["nulls"])] + ["" if s.get(k) is None else str(s[k]) for k in keys] for name, s in profile.items())
        sheet("Columns", ["column", "filled", "empty", "different values", "smallest", "largest", "sum"], rows,
              ["text", "number", "number", "number", "text", "text", "number"])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _letter(i):
    from openpyxl.utils import get_column_letter
    return get_column_letter(i + 1)
