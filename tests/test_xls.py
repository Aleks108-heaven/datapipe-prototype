"""The old Excel format (.xls): read with the same rules as .xlsx."""
import io
from datetime import date

import pytest
import xlwt
from openpyxl import Workbook

from datapipe.errors import IngestError
from datapipe.ingest import read_source
from datapipe.xls import parse_xls, read_header

ROWS = [["код", "name", "n", "x", "day", "ok"],
        ["007", "  Ada ", 1, 2.5, date(2026, 1, 5), True],
        ["008", None, 10 ** 12, -0.1, date(1999, 12, 31), False],
        [None, None, None, None, None, None],
        ["009", "Ї", 0, 3.0, date(2000, 2, 29), True]]


def xls(*sheets, hidden=()):
    book, style = xlwt.Workbook(), xlwt.easyxf(num_format_str="YYYY-MM-DD")
    for name, rows in sheets:
        sheet = book.add_sheet(name)
        sheet.visibility = 1 if name in hidden else 0
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                if v is not None:
                    sheet.write(r, c, v, style) if isinstance(v, date) else sheet.write(r, c, v)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_an_xls_and_an_xlsx_with_the_same_cells_are_read_alike(tmp_path):
    (tmp_path / "a.xls").write_bytes(xls(("s", ROWS)))
    book = Workbook()
    for row in ROWS:
        book.active.append(row)
    book.save(tmp_path / "a.xlsx")
    old, new = (read_source(tmp_path / n, max_bytes=10 ** 7) for n in ("a.xls", "a.xlsx"))
    assert (old.format, new.format) == ("xls", "xlsx")
    assert (old.columns, old.rows, old.row_numbers) == (new.columns, new.rows, new.row_numbers)
    assert old.rows[0]["код"] == "007" and old.rows[0]["day"] == "2026-01-05" and old.warnings == new.warnings
    assert read_header(tmp_path / "a.xls", max_bytes=10 ** 7) == ROWS[0]


def test_the_first_visible_sheet_with_data_is_read_and_others_are_named():
    data = xls(("empty", []), ("hidden", [["h"], [1]]), ("a", [["x"], [1]]), ("b", [["y"], [2]]), hidden=("hidden",))
    table = parse_xls(data)
    assert table.columns == ["x"] and any("only the first one, 'a'" in w for w in table.warnings)
    assert parse_xls(data, sheet="b").rows == [{"y": 2}]
    with pytest.raises(IngestError, match="sheet not found"):
        parse_xls(data, sheet="zz")


@pytest.mark.parametrize("data", [b"<html><table></table></html>", b"PK\x03\x04 not really", xls(("s", ROWS))[:700],
                                  b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600])
def test_what_is_not_an_old_workbook_is_refused_in_words(data):
    with pytest.raises(IngestError, match="save it as .xlsx"):
        parse_xls(data)


def test_damaged_files_never_end_in_anything_but_a_refusal_or_a_table():
    import random
    good, rng = xls(("s", ROWS)), random.Random(5)
    for _ in range(1500):
        bad = bytearray(good)
        for _ in range(rng.randint(1, 12)):
            bad[rng.randrange(len(bad))] = rng.randrange(256)
        try:
            parse_xls(bytes(bad), max_memory_bytes=10 ** 8)
        except IngestError:
            pass
