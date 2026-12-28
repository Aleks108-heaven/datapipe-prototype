"""Excel in and out: a workbook gives exactly the result of the same table as CSV, nothing in it is guessed, and a finished run comes back as a
workbook in which text stays text and numbers stay numbers."""
import datetime as dt
import io
import re
import time
import zipfile
from decimal import Decimal

import openpyxl
import pytest

from conftest import CLEAN_CSV, EX
from datapipe.errors import IngestError
from datapipe.ingest import read_source
from datapipe.webui import workbook

BIG = 10 ** 8


def book(path, *sheets):
    """sheets: (title, [rows]) pairs."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in sheets:
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
    wb.save(path)
    return path


def sales_rows():
    out = []
    for i, line in enumerate(CLEAN_CSV.strip().splitlines()):
        a, mail, region, amount, day, paid = line.split(",")
        out.append(line.split(",") if i == 0 else [int(a), mail or None, region, float(amount), dt.date.fromisoformat(day), paid == "true"])
    return out


@pytest.mark.parametrize("policy", ["low", "business", "regulated"])
def test_a_workbook_gives_the_same_hash_and_the_same_clean_values_as_the_csv(policy, tmp_path, run):
    path = book(tmp_path / "sales.xlsx", ("Sales", sales_rows()))
    a, b = run(EX / "sales.csv", policy=policy), run(path, policy=policy)
    assert b.document["source"]["format"] == "xlsx" and a.status == b.status
    assert a.document["results_sha256"] == b.document["results_sha256"]
    if a.status == "BLOCKED":
        return
    # Excel stores the number 120.5, not the text "120.50", so only the zeros at the end may differ
    plain = lambda r: re.sub(r"(\.\d*?)0+(?=,)", r"\1", (r.run_dir / "clean.csv").read_text(encoding="utf-8")).replace(".,", ",")      # noqa: E731
    assert plain(a) == plain(b)


def test_cells_are_read_as_excel_shows_them(tmp_path):
    path = book(tmp_path / "t.xlsx", ("S", [
        ["n", "x", "day", "when", "text", "flag"],
        [1, 0.1 + 0.2, dt.datetime(2026, 1, 5), dt.datetime(2026, 1, 5, 9, 30), " 007 ", True],
        [],
        [40.0, 1.1, None, dt.time(8, 5), "=not a formula"[1:], False]]))
    t = read_source(path, max_bytes=BIG)
    assert t.rows[0] == {"n": 1, "x": Decimal("0.3"), "day": "2026-01-05", "when": "2026-01-05 09:30:00", "text": "007", "flag": True}
    assert t.rows[1]["n"] == 40 and isinstance(t.rows[1]["n"], int) and t.rows[1]["x"] == Decimal("1.1") and t.rows[1]["day"] is None
    assert t.row_numbers == [1, 2]                                           # an empty row is skipped, as in a CSV file
    assert any("spaces at the start or end" in w for w in t.warnings)


def test_a_formula_without_a_saved_result_is_refused_and_named(tmp_path):
    path = book(tmp_path / "f.xlsx", ("S", [["a", "b"], [1, "=A2*2"]]))
    with pytest.raises(IngestError, match=r"never saved \(the first is B2\)"):
        read_source(path, max_bytes=BIG)


def test_an_excel_error_sets_its_row_aside_without_quoting_other_cells(tmp_path):
    path = book(tmp_path / "e.xlsx", ("S", [["a", "b"], [1, "#DIV/0!"], [2, "fine"], [3, "x", "one too many"]]))
    t = read_source(path, max_bytes=BIG)
    assert [n for n, _ in t.structural_issues] == [1, 3] and "Excel error" in t.structural_issues[0][1]
    assert t.rows == [{"a": 2, "b": "fine"}]


def test_several_sheets_are_never_chosen_between_in_silence(tmp_path):
    path = book(tmp_path / "s.xlsx", ("Empty", []), ("First", [["a"], [1]]), ("Second", [["b"], [2], [3]]))
    t = read_source(path, max_bytes=BIG)
    assert t.columns == ["a"] and any("'First'" in w for w in t.warnings)
    assert read_source(path, max_bytes=BIG, table="Second").columns == ["b"]
    with pytest.raises(IngestError, match="sheet not found"):
        read_source(path, max_bytes=BIG, table="Third")


def test_a_title_above_the_table_is_explained(tmp_path):
    path = book(tmp_path / "t.xlsx", ("S", [[None, "Report for May"], ["a", "b"], [1, 2]]))
    with pytest.raises(IngestError, match="delete title rows above the table"):
        read_source(path, max_bytes=BIG)


@pytest.mark.parametrize("data,said", [
    (b"a,b\n1,2\n", "not an Excel workbook"), (b"PK\x03\x04broken", "not an Excel workbook"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64, "protected with a password"), (b"%PDF-1.7\x00\x00", "PDF document")])
def test_what_is_not_a_workbook_is_named(data, said, write):
    with pytest.raises(IngestError, match=said):
        read_source(write("x.xlsx", data), max_bytes=BIG)


def test_a_damaged_or_oversized_workbook_is_refused_cleanly(tmp_path, monkeypatch):
    path = book(tmp_path / "ok.xlsx", ("S", [["a"], [1]]))
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts["xl/worksheets/sheet1.xml"] = b"<worksheet><sheetData><row><c"
    broken = tmp_path / "broken.xlsx"
    with zipfile.ZipFile(broken, "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)
    with pytest.raises(IngestError, match="open .* in Excel"):
        read_source(broken, max_bytes=BIG)
    from datapipe import xlsx
    monkeypatch.setattr(xlsx, "MAX_UNPACKED_BYTES", 100)
    with pytest.raises(IngestError, match="too large to read once unpacked"):
        read_source(path, max_bytes=BIG)


def test_the_result_workbook_keeps_text_as_text_and_numbers_as_numbers(write, run):
    path = write("r.csv", "order_id,customer_email,region,amount,order_date,paid\n1,ann@example.com,EU,10.50,2026-01-05,true\n2,x@y.co,NOPE,1.00,2026-01-05,true\n")
    res = run(path, policy="low")
    wb = openpyxl.load_workbook(io.BytesIO(workbook.build(res.run_dir)))
    assert wb.sheetnames == ["Cleaned data", "Rows set aside", "Columns"]
    clean = [[c.value for c in r] for r in wb["Cleaned data"].iter_rows()]
    assert clean[1] == [1, "ann@example.com", "EU", 10.5, dt.datetime(2026, 1, 5), "true"]
    assert wb["Rows set aside"]["A2"].value == 2 and "allowed" in wb["Rows set aside"]["B2"].value


def test_the_result_workbook_never_holds_a_formula_or_a_rounded_number(tmp_path):
    (tmp_path / "result.json").write_text('{"results": {"profile": {"code": {"rows": 1, "nulls": 0, "distinct": 1}, "n": {"rows": 1, "nulls": 0, "distinct": 1, "min": "1", "max": "1", "sum": "1"}}}}')
    (tmp_path / "clean.csv").write_text('code,n\n00123,12345678901234567.89\n=SUM(1),5\n"a\x07b",\n', encoding="utf-8")
    ws = openpyxl.load_workbook(io.BytesIO(workbook.build(tmp_path)))["Cleaned data"]
    assert [ws["A2"].value, ws["A2"].data_type] == ["00123", "s"] and ws["B2"].value == "12345678901234567.89"       # more digits than Excel keeps: left as text
    assert ws["A3"].data_type == "s" and ws["B3"].value == 5 and ws["A4"].value == "ab" and ws["B4"].value is None


def rewrite(path, out, change):
    """A copy of a workbook with its parts changed, to build files Excel itself would never write."""
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    change(parts)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in parts.items():
            z.writestr(n, b)
    return out


@pytest.mark.parametrize("row", [b'<row r="2000000000"><c r="A2000000000"><v>1</v></c></row>', b'<row r="3"><c r="ZZZ3"><v>1</v></c></row>'])
def test_a_tiny_file_cannot_make_the_reader_invent_billions_of_cells(row, tmp_path):
    """Found by a security review: an empty row costs nothing in the file and was made up, one by one, by the reader."""
    path = book(tmp_path / "ok.xlsx", ("S", [["a"], [1]]))
    sheet = "xl/worksheets/sheet1.xml"
    far = rewrite(path, tmp_path / "far.xlsx", lambda p: p.__setitem__(sheet, p[sheet].replace(b"</sheetData>", row + b"</sheetData>")))
    started = time.monotonic()
    with pytest.raises(IngestError, match="more rows or cells than a table can have"):
        read_source(far, max_bytes=BIG)
    assert time.monotonic() - started < 60


def test_the_limit_on_memory_follows_the_type_of_a_part_not_its_name(tmp_path, monkeypatch):
    """Found by a security review: the shared texts renamed to any other file name escaped their limit."""
    from datapipe import xlsx
    path = book(tmp_path / "ok.xlsx", ("S", [["a"], [1]]))
    monkeypatch.setattr(xlsx, "MAX_WHOLE_BYTES", 200_000)

    def hide(parts):
        kind = b"application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"
        parts["xl/worksheets/notasheet.xml"] = (b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>'
                                                + b"x" * 300_000 + b"</t></si></sst>")
        parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
            b"</Types>", b'<Override PartName="/xl/worksheets/notasheet.xml" ContentType="' + kind + b'"/></Types>')

    with pytest.raises(IngestError, match="too large to read once unpacked"):
        read_source(rewrite(path, tmp_path / "hidden.xlsx", hide), max_bytes=BIG)
    big_sheet = book(tmp_path / "long.xlsx", ("S", [["a"]] + [["y" * 100] for _ in range(3000)]))           # a long sheet is read piece by piece
    assert len(read_source(big_sheet, max_bytes=BIG).rows) == 3000


def test_a_part_cannot_pass_for_a_sheet_by_its_listed_type_alone(tmp_path, monkeypatch):
    """Second security review: styles listed as a worksheet escaped the memory limit, although the reader reads them whole."""
    from datapipe import xlsx
    path = book(tmp_path / "ok.xlsx", ("S", [["a"], [1]]))
    monkeypatch.setattr(xlsx, "MAX_WHOLE_BYTES", 200_000)

    def lie(parts):
        parts["xl/styles.xml"] = parts["xl/styles.xml"] + b" " * 300_000
        parts["[Content_Types].xml"] = re.sub(rb'(PartName="/xl/styles.xml" ContentType=")[^"]+', rb"\1" + xlsx._WORKSHEET_TYPE.encode(),
                                              parts["[Content_Types].xml"])

    with pytest.raises(IngestError, match="too large to read once unpacked"):
        read_source(rewrite(path, tmp_path / "lie.xlsx", lie), max_bytes=BIG)


@pytest.mark.parametrize("extra,limit", [(b'<row r="3">' + b"<c/>" * 20_000 + b"</row>", "cells"),
                                         (b'<row r="3"><c><is><t>' + b"x" * 300_000 + b"</t></is></c></row>", "bytes")])
def test_one_enormous_row_is_refused_before_it_is_built(extra, limit, tmp_path, monkeypatch):
    from datapipe import xlsx
    monkeypatch.setattr(xlsx, "MAX_ROW_BYTES", 100_000)
    path = book(tmp_path / "ok.xlsx", ("S", [["a"], [1]]))
    sheet = "xl/worksheets/sheet1.xml"
    wide = rewrite(path, tmp_path / "wide.xlsx", lambda p: p.__setitem__(sheet, p[sheet].replace(b"</sheetData>", extra + b"</sheetData>")))
    monkeypatch.setattr(xlsx, "_load", lambda *a, **k: pytest.fail("the reader was started"))
    with pytest.raises(IngestError, match="more rows or cells than a table can have"):
        read_source(wide, max_bytes=BIG)


def test_a_part_that_claims_a_smaller_size_than_it_unpacks_to_is_refused(tmp_path):
    """Second security review: the limits rest on the claimed sizes, and the ZIP library does not hold a part to them while unpacking."""
    path = book(tmp_path / "ok.xlsx", ("S", [["a"], [1]]))
    with zipfile.ZipFile(path) as z:
        info = z.getinfo("xl/styles.xml")
    data = bytearray(path.read_bytes())
    claimed = info.file_size.to_bytes(4, "little")
    at = data.find(claimed, data.find(b"PK\x01\x02"))
    while at > 0 and data[at - 4:at] != info.compress_size.to_bytes(4, "little"):
        at = data.find(claimed, at + 1)
    assert at > 0
    data[at:at + 4] = (10).to_bytes(4, "little")
    (tmp_path / "short.xlsx").write_bytes(bytes(data))
    with pytest.raises(IngestError, match="not an Excel workbook"):
        read_source(tmp_path / "short.xlsx", max_bytes=BIG)


def test_a_sheet_with_a_document_type_is_refused(tmp_path):
    path = book(tmp_path / "ok.xlsx", ("S", [["a"], [1]]))
    sheet = "xl/worksheets/sheet1.xml"
    bad = rewrite(path, tmp_path / "dtd.xlsx", lambda p: p.__setitem__(sheet, b'<!DOCTYPE worksheet [<!ENTITY a "aaaa">]>' + p[sheet]))
    with pytest.raises(IngestError, match="not an Excel workbook"):
        read_source(bad, max_bytes=BIG)


def test_a_formula_that_gives_an_empty_text_is_a_saved_result(tmp_path):
    """Excel writes =IF(A2="","",...) as a text cell with an empty value. Found on workbooks that ship with Office: all of one was refused."""
    path = book(tmp_path / "ok.xlsx", ("S", [["a", "b"], [1, "PLACE"]]))
    sheet = "xl/worksheets/sheet1.xml"

    def formula(value):
        return lambda p: p.__setitem__(sheet, re.sub(rb'<c r="B2"[^>]*>.*?</c>', b'<c r="B2" t="str"><f>IF(A2=1,"","x")</f>' + value + b"</c>", p[sheet]))

    for value in (b"<v></v>", b"<v/>"):
        assert read_source(rewrite(path, tmp_path / "empty.xlsx", formula(value)), max_bytes=BIG).rows == [{"a": 1, "b": None}]
    with pytest.raises(IngestError, match=r"never saved \(the first is B2\)"):
        read_source(rewrite(path, tmp_path / "none.xlsx", formula(b"")), max_bytes=BIG)


SHEET = "xl/worksheets/sheet1.xml"


@pytest.mark.parametrize("change", [
    lambda s: s.replace(b"</sheetData>", b'<row r="3"><row r="4"><c r="A4"><v>1</v></c></row></row></sheetData>'),
    lambda s: s.replace(b"</sheetData>", b'<c r="A9"><v>1</v></c></sheetData>'),
    lambda s: s.replace(b"</sheetData>", b"loose text</sheetData>")])
def test_a_sheet_no_spreadsheet_program_would_write_is_refused(change, tmp_path):
    """Third security review: a nested row started the counting anew, and what lies outside rows was not added up."""
    path = book(tmp_path / "ok.xlsx", ("S", [["a"], [1]]))
    bad = rewrite(path, tmp_path / "bad.xlsx", lambda p: p.__setitem__(SHEET, change(p[SHEET])))
    with pytest.raises(IngestError, match="not an Excel workbook"):
        read_source(bad, max_bytes=BIG)


def test_what_lies_between_the_rows_is_added_up(tmp_path, monkeypatch):
    from datapipe import xlsx
    monkeypatch.setattr(xlsx, "MAX_OTHER_BYTES", 100_000)
    path = book(tmp_path / "ok.xlsx", ("S", [["a"]] + [[1]] * 40))
    padded = rewrite(path, tmp_path / "pad.xlsx", lambda p: p.__setitem__(SHEET, p[SHEET].replace(b"</row>", b"</row><!--" + b"x" * 5000 + b"-->")))
    with pytest.raises(IngestError, match="more rows or cells than a table can have"):
        read_source(padded, max_bytes=BIG)


@pytest.mark.parametrize("old,new", [(b'PartName="/xl/styles.xml"', b'PartName="//xl/styles.xml"'), (b'PartName="/xl/styles.xml"', b'PartName="/xl/./styles.xml"'),
                                     (b"</Types>", b'<Override PartName="/xl/styles.xml" ContentType="text/plain"/></Types>')])
def test_odd_or_repeated_part_names_are_refused(old, new, tmp_path):
    path = book(tmp_path / "ok.xlsx", ("S", [["a"], [1]]))

    def change(parts):
        parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(old, new)

    with pytest.raises(IngestError, match="not an Excel workbook"):
        read_source(rewrite(path, tmp_path / "odd.xlsx", change), max_bytes=BIG)


def test_the_reader_is_never_given_a_sheet_that_was_not_checked(tmp_path, monkeypatch):
    from datapipe import xlsx
    from datapipe.xlsx import read_header
    path = book(tmp_path / "ok.xlsx", ("S", [["a"], [1]]))
    monkeypatch.setattr(xlsx, "_sheet_parts", lambda z: (set(), {SHEET}))          # as if the two disagreed about where the sheet is
    for read in (lambda: read_source(path, max_bytes=BIG), lambda: read_header(path)):
        with pytest.raises(IngestError, match="not an Excel workbook"):
            read()
