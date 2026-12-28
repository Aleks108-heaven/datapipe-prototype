"""The person's own files are safe: checking a file never changes it, good or damaged, and no command writes over a file that is already there."""
import hashlib
import io
import shutil

import openpyxl
import pytest
import xlwt

from conftest import EX
from datapipe.cli import main
from datapipe.errors import DataPipeError
from datapipe.pipeline import run_pipeline
from datapipe.webui import workbook

MINE = b"my own file\n"
SCHEMA = str(EX / "schema_sales.json")


def fingerprints(folder):
    return {p.name: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) for p in folder.iterdir()}


def test_checking_a_file_never_changes_it_good_or_damaged(tmp_path):
    mine = tmp_path / "mine"
    mine.mkdir()
    for name in ("sales.csv", "sales.json", "sales.sql", "sales_dirty.csv"):
        shutil.copy(EX / name, mine / name)
    rows = [line.split(",") for line in (EX / "sales.csv").read_text(encoding="utf-8").splitlines()]
    new, old = openpyxl.Workbook(), xlwt.Workbook()
    sheet = old.add_sheet("s")
    for r, row in enumerate(rows):
        new.active.append(row)
        for c, value in enumerate(row):
            sheet.write(r, c, value)
    new.save(mine / "sales.xlsx")
    held = io.BytesIO()
    old.save(held)
    (mine / "sales.xls").write_bytes(held.getvalue())
    for path in list(mine.iterdir()):
        data = path.read_bytes()
        (mine / f"cut_{path.name}").write_bytes(data[:len(data) // 2])
        (mine / f"hit_{path.name}").write_bytes(data[:40] + b"\x00\xff\xfe" + data[43:])
    before = fingerprints(mine)
    finished = 0
    for path in sorted(mine.iterdir()):
        try:
            res = run_pipeline(path, workdir=tmp_path / "work", policy_name="low", accept_inferred=True, actor="t")
        except DataPipeError:
            continue
        if workbook.possible(res.run_dir):
            workbook.build(res.run_dir)
            finished += 1
    assert finished >= 6 and fingerprints(mine) == before        # the same bytes, the same times, and no file more or less


@pytest.fixture
def ready(tmp_path, monkeypatch):
    """A work folder with a finished run and a proposal, and the names of both."""
    monkeypatch.chdir(tmp_path)
    res = run_pipeline(EX / "sales.csv", workdir="work", policy_name="low", schema_path=SCHEMA, actor="t")
    assert main(["map", str(EX / "sales_renamed.csv"), "--schema", SCHEMA, "--out", "proposal.json"]) == 0
    return {"RUN": res.document["run_id"], "PROPOSAL": "proposal.json", "SCHEMA": SCHEMA, "FILE": str(EX / "sales_renamed.csv")}


@pytest.mark.parametrize("command", [
    ["sample", "OUT", "--rows", "5"],
    ["deck", "RUN", "--table", "frequencies:region", "-o", "OUT"],
    ["sav", "RUN", "-o", "OUT"],
    ["form", "SCHEMA", "-o", "OUT"],
    ["map", "FILE", "--schema", "SCHEMA", "--out", "OUT"],
    ["approve-mapping", "PROPOSAL", "--reviewer", "Rita", "--accept-review", "--out", "OUT"]], ids=lambda c: c[0])
def test_no_command_writes_over_a_file_that_is_already_there(ready, tmp_path, capsys, command):
    mine, free = tmp_path / "mine.dat", tmp_path / "free.dat"
    mine.write_bytes(MINE)
    log = (tmp_path / "work" / "audit.jsonl").read_bytes()

    def call(out):
        return main([{**ready, "OUT": str(out)}.get(word, word) for word in command])
    assert call(mine) == 1 and "already exists and is not replaced" in capsys.readouterr().err
    assert mine.read_bytes() == MINE and (tmp_path / "work" / "audit.jsonl").read_bytes() == log       # nothing was decided or logged either
    assert call(free) == 0 and free.stat().st_size > 0                                                 # another name works
