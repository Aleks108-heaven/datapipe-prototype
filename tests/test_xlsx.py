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
from datapipe.xlsx import NOT_IN_XML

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
    with pytest.raises(IngestError, match=r"never saved \(the first is B2 on the sheet 'S'\)"):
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


OLD_OFFICE_FILE = bytes.fromhex("d0cf11e0 a1b11ae1")           # how every file of the old Office formats begins


@pytest.mark.parametrize("data,said", [
    (b"a,b\n1,2\n", "not an Excel workbook"), (b"PK\x03\x04broken", "not an Excel workbook"),
    (OLD_OFFICE_FILE + bytes(64), "or is an old .xls file"), (b"%PDF-1.7\x00\x00", "PDF document")])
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


@pytest.mark.parametrize("code", [0x07, 0x1F, 0xFFFE, 0xFFFF])
def test_a_character_no_excel_file_can_hold_does_not_stop_the_result_workbook(write, run, code):
    path = write("rare.csv", f"order_id,customer_email,region,amount,order_date,paid\n1,a{chr(code)}nn@example.com,EU,10.50,2026-01-05,true\n2,b@example.com,EU,1.00,2026-01-05,true\n")
    res = run(path, policy="low")
    wb = openpyxl.load_workbook(io.BytesIO(workbook.build(res.run_dir)))
    text = [c.value for ws in wb for row in ws.iter_rows() for c in row if isinstance(c.value, str)]
    assert any("ann@example.com" in t for t in text) and not any(chr(code) in t for t in text)
    assert chr(code) in "".join((res.run_dir / n).read_text(encoding="utf-8") for n in ("clean.csv", "quarantine.csv") if (res.run_dir / n).is_file())


def test_the_workbook_leaves_out_exactly_the_characters_xml_forbids():
    allowed = {9, 10, 13, *range(0x20, 0xD800), *range(0xE000, 0xFFFE), *range(0x10000, 0x110000)}
    assert {c for c in range(0x110000) if not NOT_IN_XML.match(chr(c))} == allowed


def rewrite(path, out, change):
    """A copy of a workbook with its parts changed, to build files Excel itself would never write."""
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    change(parts)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in parts.items():
            z.writestr(n, b)
    return out


SHEET = "xl/worksheets/sheet1.xml"


def with_sheet(tmp_path, change, rows=(["a"], [1])):
    path = book(tmp_path / "ok.xlsx", ("S", [list(r) for r in rows]))
    return rewrite(path, tmp_path / "changed.xlsx", lambda p: p.__setitem__(SHEET, change(p[SHEET])))


def added(xml):
    return lambda s: s.replace(b"</sheetData>", xml + b"</sheetData>")


@pytest.mark.parametrize("row", [b'<row r="2000000000"><c r="A2000000000"><v>1</v></c></row>', b'<row r="3"><c r="ZZZ3"><v>1</v></c></row>',
                                 b'<row r="2"><c r="A2"><v>1</v></c></row>', b'<row r="3">' + b"<c/>" * 20_000 + b"</row>"])
def test_a_tiny_file_cannot_claim_more_than_a_table_holds(row, tmp_path):
    """Found by a security review: a row far from the others cost nothing in the file and a great deal to read."""
    started = time.monotonic()
    with pytest.raises(IngestError, match="more rows or cells than a table can have"):
        read_source(with_sheet(tmp_path, added(row)), max_bytes=BIG)
    assert time.monotonic() - started < 60


@pytest.mark.parametrize("change", [
    added(b'<row r="3"><row r="4"><c r="A4"><v>1</v></c></row></row>'), added(b'<c r="A9"><v>1</v></c>'), added(b'<row r="3"><c r="3A"/></row>'),
    lambda s: b'<!DOCTYPE worksheet [<!ENTITY a "aaaa">]>' + s])
def test_a_sheet_no_spreadsheet_program_would_write_is_refused(change, tmp_path):
    with pytest.raises(IngestError, match="not an Excel workbook"):
        read_source(with_sheet(tmp_path, change), max_bytes=BIG)


def test_enormous_text_is_refused_wherever_it_hides(tmp_path, monkeypatch):
    from datapipe import xlsx
    monkeypatch.setattr(xlsx, "MAX_CELL_CHARS", 100_000)
    monkeypatch.setattr(xlsx, "MAX_ROW_BYTES", 400_000)
    with pytest.raises(IngestError, match="too large to read once unpacked"):
        read_source(with_sheet(tmp_path, added(b'<row r="3"><c r="A3" t="inlineStr"><is><t>' + b"x" * 200_000 + b"</t></is></c></row>")), max_bytes=BIG)
    with pytest.raises(IngestError, match="more rows or cells than a table can have"):
        read_source(with_sheet(tmp_path, added(b"<!--" + b"x" * 900_000 + b"-->")), max_bytes=BIG)


@pytest.mark.parametrize("name", ["xl/sharedStrings.xml", "xl/worksheets/notasheet.xml", "xl/media/picture.png"])
def test_the_shared_texts_are_limited_under_any_name(name, tmp_path, monkeypatch):
    """Four security reviews in a row found a way to store them where the check did not look. Now the limit is on what is read."""
    from datapipe import xlsx
    monkeypatch.setattr(xlsx, "MAX_WHOLE_BYTES", 200_000)
    path = book(tmp_path / "ok.xlsx", ("S", [["a"], [1]]))

    def hide(parts):
        parts.pop("xl/sharedStrings.xml", None)
        parts[name] = b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>' + b"x" * 300_000 + b"</t></si></sst>"
        rels = "xl/_rels/workbook.xml.rels"
        parts[rels] = re.sub(rb'<Relationship [^>]*sharedStrings[^>]*/>', b"", parts[rels]).replace(
            b"</Relationships>", b'<Relationship Id="rIdT" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="/'
            + name.encode() + b'"/></Relationships>')

    with pytest.raises(IngestError, match="too large to read once unpacked"):
        read_source(rewrite(path, tmp_path / "hidden.xlsx", hide), max_bytes=BIG)
    long = book(tmp_path / "long.xlsx", ("S", [["a"]] + [["y" * 100] for _ in range(3000)]))           # a long sheet is read piece by piece
    assert len(read_source(long, max_bytes=BIG).rows) == 3000


def test_a_part_that_claims_a_smaller_size_than_it_unpacks_to_is_refused(tmp_path):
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
    with pytest.raises(IngestError, match="could not be read|not an Excel workbook"):
        read_source(tmp_path / "short.xlsx", max_bytes=BIG)


def test_a_formula_that_gives_an_empty_text_is_a_saved_result(tmp_path):
    """Excel writes =IF(A2="","",...) as a text cell with an empty value. Found on workbooks that ship with Office: all of one was refused."""
    def formula(value):
        return lambda s: re.sub(rb'<c r="B2"[^>]*>.*?</c>', b'<c r="B2" t="str"><f>IF(A2=1,"","x")</f>' + value + b"</c>", s)

    for value in (b"<v></v>", b"<v/>"):
        assert read_source(with_sheet(tmp_path, formula(value), rows=(["a", "b"], [1, "PLACE"])), max_bytes=BIG).rows == [{"a": 1, "b": None}]
    with pytest.raises(IngestError, match=r"never saved \(the first is B2 on the sheet 'S'\)"):
        read_source(with_sheet(tmp_path, formula(b""), rows=(["a", "b"], [1, "PLACE"])), max_bytes=BIG)


def test_dates_of_both_calendars_and_text_in_pieces(tmp_path):
    path = book(tmp_path / "ok.xlsx", ("S", [["d", "t"], [dt.date(2026, 1, 5), "PLACE"]]))

    def change(parts):
        parts["xl/workbook.xml"] = re.sub(rb"<workbookPr[^>]*>", b'<workbookPr date1904="1"/>', parts["xl/workbook.xml"])
        parts[SHEET] = re.sub(rb'<c r="B2"[^>]*>.*?</c>', b'<c r="B2" t="inlineStr"><is><r><t>two </t></r><r><t>pieces</t></r><rPh><t>no</t></rPh></is></c>', parts[SHEET])

    assert read_source(path, max_bytes=BIG).rows[0]["d"] == "2026-01-05"
    assert read_source(rewrite(path, tmp_path / "mac.xlsx", change), max_bytes=BIG).rows == [{"d": "2030-01-06", "t": "two pieces"}]


def test_a_zip_of_an_unknown_version_is_refused_in_words(tmp_path):
    """Found by feeding the reader damaged files: the ZIP library raises NotImplementedError for these."""
    data = bytearray(book(tmp_path / "ok.xlsx", ("S", [["a"], [1]])).read_bytes())
    data[data.find(b"PK\x01\x02") + 6] = 250                 # "version needed to extract" of the first entry
    (tmp_path / "v.xlsx").write_bytes(bytes(data))
    with pytest.raises(IngestError, match="not an Excel workbook"):
        read_source(tmp_path / "v.xlsx", max_bytes=BIG)


def test_a_shared_text_number_below_zero_never_gives_another_cells_text(tmp_path):
    bad = added(b'<row r="3"><c r="A3" t="s"><v>-1</v></c></row>')
    with pytest.raises(IngestError, match="could not be read"):
        read_source(with_sheet(tmp_path, bad), max_bytes=BIG)


def test_memory_is_counted_by_the_width_of_the_table_not_only_by_rows(tmp_path):
    """Security review: a wide header over many nearly empty rows took far more memory than the rows' count suggested."""
    path = book(tmp_path / "wide.xlsx", ("S", [[f"c{i}" for i in range(2000)]] + [[1]] * 3000))
    with pytest.raises(IngestError, match="memory"):
        read_source(path, max_bytes=BIG, max_memory_bytes=200 * 1024 ** 2)


def test_a_long_text_shared_by_many_cells_is_counted_for_every_one_of_them(tmp_path):
    """Security review: 60 KB of file held one long text 3000 times over, and trimming its space copied it for each cell."""
    path = book(tmp_path / "shared.xlsx", ("S", [["a"]] + [[" " + "x" * 10_000]] * 3000))
    assert path.stat().st_size < 200_000
    with pytest.raises(IngestError, match="too large"):
        read_source(path, max_bytes=BIG, max_memory_bytes=200 * 1024 ** 2)
    assert len(read_source(path, max_bytes=BIG, max_memory_bytes=2 * 1024 ** 3).rows) == 3000        # within the budget it is read as before


def test_a_number_longer_than_any_spreadsheet_writes_is_refused(tmp_path):
    """Security review: thousands of digits a cell, in a file of a megabyte, were not counted against the memory limit."""
    def with_digits(n):
        return with_sheet(tmp_path, lambda x: x.replace(b"<v>1234567</v>", b"<v>" + b"9" * n + b"</v>"), rows=(["a"], [1234567]))

    assert read_source(with_digits(100), max_bytes=BIG).rows == [{"a": int("9" * 100)}]
    with pytest.raises(IngestError, match="cell A2"):
        read_source(with_digits(101), max_bytes=BIG)


@pytest.mark.parametrize("change, said", [
    (lambda x: x.replace(b"<v>225</v>", b"<v>2x5</v>"), "the sheet 'S' could not be read at or just after cell B151"),
    (lambda x: x.replace(b'<c r="B151" t="n">', b'<c r="B151" t="n"<'), "the sheet 'S' could not be read at or just after cell A151"),
    (lambda x: x.replace(b'<c r="B151" t="n"><v>225</v></c>', b'<c r="B151"><f>A151*2</f></c>'), "the first is B151 on the sheet 'S'"),
    (lambda x: x.replace(b"<sheetData>", b"<sheetData<"), "the sheet 'S' could not be read \\("),          # before any cell: the sheet alone
])
def test_damage_says_which_sheet_and_cell_to_look_at(change, said, tmp_path):
    rows = [["id", "amount"]] + [[i, i * 1.5] for i in range(1, 300)]
    path = with_sheet(tmp_path, change, rows=rows)
    with pytest.raises(IngestError, match=said) as caught:
        read_source(path, max_bytes=BIG)
    assert "225" not in str(caught.value) and "2x5" not in str(caught.value)                 # the place, never the value


def test_a_shared_text_has_the_same_length_limit_as_any_cell(tmp_path, monkeypatch):
    monkeypatch.setattr("datapipe.xlsx.MAX_CELL_CHARS", 100)
    path = book(tmp_path / "long.xlsx", ("S", [["a"], ["x" * 101]]))
    with pytest.raises(IngestError, match="too large"):
        read_source(path, max_bytes=BIG)


def test_the_table_the_header_implies_is_capped_as_well(tmp_path, monkeypatch):
    monkeypatch.setattr("datapipe.xlsx.MAX_SHEET_CELLS", 1000)
    path = book(tmp_path / "wide.xlsx", ("S", [[f"c{i}" for i in range(100)]] + [[1]] * 20))          # 120 cells filled, 2000 in the table
    with pytest.raises(IngestError, match="too large"):
        read_source(path, max_bytes=BIG, max_memory_bytes=BIG)


def test_the_column_names_are_read_within_the_same_limits(tmp_path):
    from datapipe.xlsx import read_header
    path = book(tmp_path / "ok.xlsx", ("S", [["a", " b "], [1, 2]]))
    assert read_header(path, max_bytes=BIG, max_memory_bytes=BIG) == ["a", "b"]
    with pytest.raises(IngestError, match="too large"):
        read_header(path, max_bytes=100, max_memory_bytes=BIG)


def test_a_cell_written_in_very_many_pieces_is_read_quickly(tmp_path):
    cell = b'<row r="3"><c r="A3" t="inlineStr"><is><t>' + b"&amp;" * 30_000 + b"</t></is></c></row>"
    rows = [["a"]] + [["x" * 30_000] for _ in range(40)]                    # more than a million characters before the pieces arrive
    started = time.monotonic()
    assert read_source(with_sheet(tmp_path, added(cell.replace(b'r="3"', b'r="43"').replace(b'"A3"', b'"A43"')), rows=rows), max_bytes=BIG).rows[-1]["a"] == "&" * 30_000
    assert time.monotonic() - started < 20

