"""The empty Excel form made from a schema: filled in, it is read and checked like any other file."""
import io
from datetime import date

import pytest
from openpyxl import load_workbook

from datapipe.cli import main
from datapipe.errors import DataPipeError
from datapipe.formout import build
from datapipe.pipeline import run_pipeline
from datapipe.schema import schema_from_dict

SCHEMA = {"name": "answers", "version": 1, "columns": [
    {"name": "code", "type": "string", "required": True, "unique": True},
    {"name": "sex", "type": "string", "allowed": ["ж", "ч"]},
    {"name": "age", "type": "integer", "min": 18, "max": 99},
    {"name": "score", "type": "decimal"},
    {"name": "seen", "type": "date"},
    {"name": "agrees", "type": "boolean", "source": "agrees?"},
    {"name": "note", "type": "string", "max_length": 20}]}


def form(**kw):
    return build(schema_from_dict(SCHEMA), **kw)


def test_the_form_has_the_columns_the_hints_and_the_checks():
    book = load_workbook(io.BytesIO(form(language="uk")))
    sheet = book.worksheets[0]
    assert [c.value for c in sheet[1]] == ["code", "sex", "age", "score", "seen", "agrees?", "note"]
    assert book["_lists"].sheet_state == "hidden" and [c.value for c in book["_lists"]["B"]] == ["ж", "ч"]
    checks = {str(v.sqref).split("2:")[0]: v for v in sheet.data_validations.dataValidation}
    assert [checks[x].type for x in "BCEFG"] == ["list", "whole", "date", "list", "textLength"]
    assert (checks["C"].formula1, checks["C"].formula2) == ("18", "99")
    assert "Обов’язково" in checks["A"].prompt and not checks["A"].allow_blank and checks["B"].allow_blank
    assert sheet.column_dimensions["A"].number_format == "@" and sheet.column_dimensions["E"].number_format == "yyyy-mm-dd"


def test_a_filled_form_passes_the_check_as_it_is(tmp_path):
    book = load_workbook(io.BytesIO(form()))
    sheet = book.worksheets[0]
    for row in (["007", "ж", 30, 4.5, date(2026, 1, 5), "yes", "ok"], ["008", "ч", 41, 3, date(2026, 2, 1), "no", None]):
        sheet.append(row)
    book.save(tmp_path / "filled.xlsx")
    (tmp_path / "s.json").write_text(__import__("json").dumps(SCHEMA), encoding="utf-8")
    res = run_pipeline(tmp_path / "filled.xlsx", workdir=tmp_path / "w", policy_name="low", schema_path=tmp_path / "s.json", actor="a")
    assert res.document["counts"]["valid"] == 2 and res.document["counts"]["quarantined"] == 0, res.document
    assert not any("sheet" in w for w in res.document.get("warnings") or [])
    assert "007" in (res.run_dir / "clean.csv").read_text(encoding="utf-8")


def test_a_name_or_a_choice_that_looks_like_a_formula_stays_text():
    made = build(schema_from_dict({"name": "f", "version": 1, "columns": [
        {"name": "a", "type": "string", "source": "=1+1", "allowed": ["=cmd|x", "b"]}]}))
    book = load_workbook(io.BytesIO(made))
    assert book.worksheets[0]["A1"].data_type == "s" and book["_lists"]["A1"].data_type == "s"
    with pytest.raises(DataPipeError, match="cannot hold"):
        build(schema_from_dict({"name": "f", "version": 1, "columns": [{"name": "a", "type": "string", "source": "x\x01"}]}))


def test_the_command_writes_a_form_and_never_over_an_existing_file(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "s.json").write_text(__import__("json").dumps(SCHEMA), encoding="utf-8")
    assert main(["form", "s.json"]) == 0 and (tmp_path / "s-form.xlsx").is_file()
    assert main(["form", "s.json"]) == 1 and "already exists" in capsys.readouterr().err


@pytest.mark.parametrize("code", [0x07, 0xFFFE, 0xFFFF])
@pytest.mark.parametrize("column", [{"source": "na{}me"}, {"description": "Write it {}here."}, {"allowed": ["a", "b{}"]}])
def test_a_character_no_excel_file_can_hold_is_refused_in_a_sentence(column, code):
    held = {k: [x.replace("{}", chr(code)) for x in v] if isinstance(v, list) else v.replace("{}", chr(code)) for k, v in column.items()}
    with pytest.raises(DataPipeError, match="a character that an Excel file cannot hold"):
        build(schema_from_dict({"name": "f", "columns": [{"name": "c", "type": "string", **held}]}))
