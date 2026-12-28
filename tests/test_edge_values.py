"""Rare values and interrupted work: what a file may hold although no ordinary program writes it every day, and what is left when the program is
stopped half way. Nothing here may be changed silently, and one bad value must cost one row, not the file."""
import io
import json
import threading
from datetime import timedelta

import pytest
import xlwt
from openpyxl import Workbook

from conftest import EX
from datapipe.audit import AuditLog
from datapipe.cli import main
from datapipe.errors import DataPipeError
from datapipe.ingest import parse_json, parse_jsonl
from datapipe.pipeline import signoff
from datapipe.webui.lifetime import PageWatch
from datapipe.webui.runner import RunService
from datapipe.webui.settings import DEFAULTS, SettingsStore
from datapipe.xls import parse_xls
from datapipe.xlsx import parse_xlsx
from helpers import make_proposal


# ---------------------------------------------------------------- Excel: durations, impossible dates, escaped characters
def old_excel(rows):
    """rows: lists of (value, number format or None)."""
    book = xlwt.Workbook()
    sheet = book.add_sheet("s")
    for r, row in enumerate(rows):
        for c, (value, code) in enumerate(row):
            sheet.write(r, c, value, xlwt.easyxf(num_format_str=code)) if code else sheet.write(r, c, value)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def new_excel(rows):
    book = Workbook()
    for r, row in enumerate(rows, 1):
        for c, (value, code) in enumerate(row, 1):
            cell = book.active.cell(r, c, value)
            if code:
                cell.number_format = code
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


BOTH = pytest.mark.parametrize("make,parse", [(old_excel, parse_xls), (new_excel, parse_xlsx)], ids=["xls", "xlsx"])


@BOTH
@pytest.mark.parametrize("code", ["[h]:mm", "[h]:mm:ss", "[hh]:mm"])
def test_a_duration_is_read_as_excel_shows_it_not_as_a_date_in_1900(make, parse, code):
    data = make([[("worked", None)], [(1.5, code)], [(0.375, code)], [(100.25, code)], [(2, code)]])
    assert [r["worked"] for r in parse(data).rows] == ["36:00:00", "09:00:00", "2406:00:00", "48:00:00"]


@BOTH
def test_a_time_and_a_date_are_not_taken_for_durations(make, parse):
    data = make([[("t", None), ("d", None)], [(0.375, "hh:mm"), (46027, "yyyy-mm-dd")], [(0.5, "h:mm:ss"), (46027.5, "yyyy-mm-dd hh:mm")]])
    assert parse(data).rows == [{"t": "09:00:00", "d": "2026-01-05"}, {"t": "12:00:00", "d": "2026-01-05 12:00:00"}]


@BOTH
def test_an_impossible_date_costs_its_row_and_not_the_file(make, parse):
    data = make([[("d", None), ("n", None)], [(-5, "yyyy-mm-dd"), (1, None)], [(46027, "yyyy-mm-dd"), (2, None)], [(3_000_000, "yyyy-mm-dd"), (3, None)]])
    table = parse(data)
    assert table.rows == [{"d": "2026-01-05", "n": 2}]
    assert [n for n, _ in table.structural_issues] == [1, 3] and all("impossible date" in why for _, why in table.structural_issues)


def test_each_number_format_is_looked_at_once_and_an_overlong_one_not_at_all(monkeypatch):
    """Millions of cell styles can name one format, and a format can be made long enough to keep the check busy for hours."""
    from types import SimpleNamespace
    from openpyxl.styles import numbers
    from datapipe import xls, xlsx
    seen = []
    real = numbers.is_date_format
    monkeypatch.setattr(numbers, "is_date_format", lambda code: seen.append(code) or real(code))
    long = "[h]:mm" + "[" * 300
    assert xlsx.format_kinds(["[h]:mm"] * 1000 + [long]) == {"[h]:mm": (True, True), long: (False, False)}
    assert seen == ["[h]:mm"]
    with pytest.raises(DataPipeError, match="too large"):
        xlsx.format_kinds(str(n) for n in range(xlsx.MAX_FORMATS + 1))
    assert seen == ["[h]:mm"]                                  # refused before any of them is looked at
    seen.clear()
    book = SimpleNamespace(format_map={7: SimpleNamespace(format_str="[h]:mm"), 8: SimpleNamespace(format_str="0.00")}, _xf_index_to_xl_type_map={},
                           xf_list=[SimpleNamespace(xf_index=i, format_key=7 + i % 3) for i in range(1000)])
    xls._mark_durations(book)
    assert sorted(seen) == ["0.00", "[h]:mm"] and set(book._xf_index_to_xl_type_map) == set(range(0, 1000, 3))


def test_a_negative_duration_keeps_its_sign():
    from datapipe.xlsx import _value
    assert [_value(timedelta(hours=h)) for h in (-1, -30.5, 0)] == ["-01:00:00", "-30:30:00", "00:00:00"]


def test_characters_excel_writes_in_code_are_read_as_what_they_stand_for():
    data = new_excel([[("t", None)]] + [[(x, None)] for x in (
        "a_x000D_\nb", "A_x005F_x005F_B", "codex005F_7", "_x0041_bc", "x_xZZZZ_y", "half_xD800_", "nul_x0000_")])
    assert [r["t"] for r in parse_xlsx(data).rows] == ["a\r\nb", "A_x005F_B", "codex005F_7", "Abc", "x_xZZZZ_y", "half_xD800_", "nul_x0000_"]


# ---------------------------------------------------------------- JSON
@pytest.mark.parametrize("code", [0x2028, 0x2029, 0x85])
def test_a_line_separator_inside_a_text_does_not_split_a_json_lines_record(code):
    lines = [json.dumps({"a": 1, "t": "x" + chr(code) + "y"}, ensure_ascii=False), '{"a": 2, "t": "z"}']
    for end in ("\n", "\r\n", "\r"):
        table = parse_jsonl(end.join(lines) + end)
        assert table.structural_issues == [] and [r["t"] for r in table.rows] == ["x" + chr(code) + "y", "z"]


@pytest.mark.parametrize("value", ["9" * 5000, "1e99999999999999999999", "1e900000000", "-1e-900000000", "1." + "0" * 2000, '"\\ud800"', '{"\\udc00": 1}'])
def test_a_json_value_nobody_can_store_costs_its_row_and_not_the_file(write, run, value):
    path = write("odd.jsonl", '{"a": ' + value + '}\n{"a": 1}\n')
    result = run(path, schema=None, analysis=None)
    assert result.status == "COMPLETED_WITH_WARNINGS", result.reasons
    assert (result.document["counts"]["valid"], result.document["counts"]["quarantined"]) == (1, 1)


def test_the_same_in_a_json_document_is_refused_in_words():
    for text in ('[{"a": ' + "9" * 5000 + "}]", '[{"a": 1e99999999999999999999}]'):
        with pytest.raises(DataPipeError, match="invalid JSON: a number"):
            parse_json(text)


def test_ordinary_json_numbers_and_characters_are_untouched():
    rows = parse_jsonl('{"a": 123456789012345678901234567890, "b": 1.10, "c": 1e-7, "d": 0.0, "e": "\\ud83d\\ude00 \u0457"}').rows
    assert rows[0]["a"] == 123456789012345678901234567890 and str(rows[0]["b"]) == "1.10" and rows[0]["d"] == 0
    assert format(rows[0]["c"], "f") == "0.0000001" and rows[0]["e"] == chr(0x1F600) + " \u0457"


# ---------------------------------------------------------------- the confirmation, when the program is stopped between the log and the file
def pending(run):
    result = run(EX / "sales.csv", policy="regulated")
    assert result.status == "PENDING_SIGNOFF", result.reasons
    return result


def test_a_confirmation_whose_file_was_never_written_is_made_again_from_the_log(run, wd):
    result = pending(run)
    first = signoff(wd, result.run_id, "bob", "looks right")
    file = result.run_dir / "signoff.json"
    before = json.loads(file.read_text(encoding="utf-8"))
    assert before == first
    file.unlink()                                             # as if the power went between the two
    with pytest.raises(DataPipeError, match="already been signed off"):
        signoff(wd, result.run_id, "carol", "mine")
    assert json.loads(file.read_text(encoding="utf-8")) == before             # bob's, exactly as it was, not carol's
    assert RunService(wd).result(result.run_id)["signoff"]["reviewer"] == "bob"
    log = AuditLog(wd / "audit.jsonl")
    assert [r["actor"] for r in log.records() if r["event"] == "signoff"] == ["bob"] and log.verify()[0]


def test_confirmations_at_the_same_moment_leave_one_and_no_leftovers(run, wd):
    result, outcomes, gate = pending(run), [], threading.Barrier(6)

    def confirm(name):
        gate.wait()
        try:
            signoff(wd, result.run_id, name)
            outcomes.append(name)
        except DataPipeError:
            pass
    threads = [threading.Thread(target=confirm, args=(f"p{i}",)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(outcomes) == 1
    assert json.loads((result.run_dir / "signoff.json").read_text(encoding="utf-8"))["reviewer"] == outcomes[0]
    assert not list(result.run_dir.glob("*.tmp"))


# ---------------------------------------------------------------- the report, the settings, the pages, the command line
def test_a_value_cannot_break_the_tables_of_the_report(run, write):
    analysis = write("a.json", json.dumps({"metrics": [{"name": "m", "sql": "SELECT 'x|y' AS \"k|1\", 'p' || chr(10) || 'q' AS z, count(*) AS n FROM data"}]}))
    result = run(EX / "sales.csv", analysis=analysis)
    text = (result.run_dir / "report.md").read_text(encoding="utf-8")
    rows = text[text.index("### m"):].split("\n")[1:4]
    assert rows[0] == "| k\\|1 | z | n |" and rows[1] == "|---|---|---|" and rows[2].startswith("| x\\|y | p q | ")


@pytest.mark.parametrize("stored", ['{"policy": ["x"], "actor": "Z"}', '{"policy": {}, "actor": "Z"}', '{"max_file_mb": 1' + "0" * 400 + ', "actor": "Z"}'])
def test_settings_edited_by_hand_never_stop_the_app(tmp_path, stored):
    (tmp_path / "settings.json").write_text(stored, encoding="utf-8")
    assert SettingsStore(tmp_path).get() == {**DEFAULTS, "actor": "Z"}


def test_pages_that_report_while_the_program_counts_them_do_not_disturb_it():
    now = [0.0]
    watch = PageWatch(clock=lambda: now[0], stale_after=5)

    class Seen(float):
        """Another page reports, from another thread, at the moment this one is being looked at."""
        def __rsub__(self, other):
            watch._pages[f"new{len(watch._pages)}"] = other
            return other - float(self)
    watch._pages = {"a": Seen(0.0), "b": Seen(0.0)}
    now[0] = 10.0
    assert watch.should_stop() is False and "a" not in watch._pages


def test_the_command_line_says_what_is_missing_in_a_sentence(tmp_path, wd, capsys):
    (tmp_path / "list.json").write_text("[1]", encoding="utf-8")
    base = ["--workdir", str(wd)]
    for args, said in ((["approve-mapping", str(tmp_path / "no.json"), "--reviewer", "b", "--out", str(tmp_path / "o.json")], "no.json"),
                       (["approve-mapping", str(tmp_path / "list.json"), "--reviewer", "b", "--out", str(tmp_path / "o.json")], "not a mapping proposal"),
                       (["sample", str(tmp_path / "nowhere" / "x.csv"), "--rows", "3"], "x.csv")):
        assert main(base + args) == 1
        err = capsys.readouterr().err
        assert err.startswith("error: ") and said in err and "Traceback" not in err


def test_a_mapping_is_not_approved_when_its_schema_cannot_be_saved(tmp_path, wd, capsys):
    """A proposal is decided once: with the decision in the log and no schema, there would be no way back."""
    _, path = make_proposal(wd)
    args = ["--workdir", str(wd), "approve-mapping", str(path), "--reviewer", "bob", "--out"]
    assert main(args + [str(tmp_path / "nowhere" / "s.json")]) == 1
    assert main(args + [str(tmp_path)]) == 1
    log = wd / "audit.jsonl"
    assert not log.exists() or "mapping_approved" not in log.read_text(encoding="utf-8")
    assert main(args + [str(tmp_path / "s.json")]) == 0
    assert json.loads((tmp_path / "s.json").read_text(encoding="utf-8"))["provenance"]["approved_by"] == "bob"
    assert not list(tmp_path.glob("*.tmp"))
