"""The cleaned data as an SPSS file: read back it is the same data, with the labels and the weights of the source, and nothing is rounded."""
import json
from decimal import Decimal

import pytest

from datapipe.errors import DataPipeError
from datapipe.pipeline import run_pipeline
from datapipe.sav import parse_sav
from datapipe.savout import build

from savwriter import Var, sav


def made(write, tmp_path, columns, text, policy="low"):
    res = run_pipeline(write("t.csv", text), workdir=tmp_path / "w", policy_name=policy,
                       schema_path=write("s.json", json.dumps({"name": "s", "columns": columns})), actor="a")
    return res.run_dir


def test_every_kind_of_value_comes_back(write, tmp_path):
    long = "довгий текст " * 60
    run = made(write, tmp_path, [{"name": "n", "type": "integer"}, {"name": "d", "type": "decimal"}, {"name": "day", "type": "date"},
                                 {"name": "t", "type": "string"}, {"name": "exact", "type": "decimal"}, {"name": "old", "type": "date"}],
               f"n,d,day,t,exact,old\n1,0.1,2026-01-05,Київ,123456789012345678.5,1500-01-01\n-500,100,,{long},1,2026-01-01\n,,1999-12-31,,,\n")
    table = parse_sav(build(run))
    assert table.columns == ["n", "d", "day", "t", "exact", "old"] and not table.structural_issues
    assert table.rows[0] == {"n": 1, "d": Decimal("0.1"), "day": "2026-01-05", "t": "Київ", "exact": "123456789012345678.5", "old": "1500-01-01"}
    assert table.rows[1] == {"n": -500, "d": 100, "day": None, "t": long.strip(), "exact": "1", "old": "2026-01-01"}
    assert table.rows[2]["day"] == "1999-12-31" and table.rows[2]["n"] is None and table.rows[2]["t"] is None
    assert build(run) == build(run)


def test_labels_and_weight_of_an_spss_source_are_put_back_and_personal_columns_stay_masked(tmp_path):
    source = sav([Var("sex", values={1: "Чоловік", 2: "Жінка"}, label="Стать"), Var("region", 20, values={"west-of-the-river": "Правий берег"}),
                  Var("phone", 12, label="Телефон"), Var("w")], [[1, "west-of-the-river", "0501112233", 2]], weight="w")
    (tmp_path / "s.sav").write_bytes(source)
    (tmp_path / "s.json").write_text(json.dumps({"name": "s", "columns": [{"name": "sex", "type": "integer"}, {"name": "region", "type": "string"},
                                                                          {"name": "phone", "type": "string", "pii": True}, {"name": "w", "type": "integer"}]}))
    res = run_pipeline(tmp_path / "s.sav", workdir=tmp_path / "w", policy_name="business", schema_path=tmp_path / "s.json", actor="a")
    data = build(res.run_dir)
    table = parse_sav(data)
    assert table.weight == "w" and table.labels["sex"] == {"label": "Стать", "values": {"1": "Чоловік", "2": "Жінка"}}
    assert table.labels["region"]["values"] == {"west-of-the-river": "Правий берег"}
    assert b"0501112233" not in data and "Телефон".encode() not in data


def test_names_spss_would_refuse_are_changed_and_the_old_name_kept(write, tmp_path):
    run = made(write, tmp_path, [{"name": n, "type": "integer"} for n in ("_x", "by", "v__x")], "_x,by,v__x\n1,2,3\n")
    table = parse_sav(build(run))
    assert table.columns == ["v__x", "by_", "v__x_2"] and table.labels["v__x"]["label"] == "_x"


def test_a_changed_run_gives_no_file(write, tmp_path):
    run = made(write, tmp_path, [{"name": "n", "type": "integer"}], "n\n1\n")
    (run / "clean.csv").write_bytes((run / "clean.csv").read_bytes().replace(b"1", b"2"))
    with pytest.raises(DataPipeError, match="changed after the run"):
        build(run)


def test_a_small_table_cannot_ask_for_a_huge_file(write, tmp_path, monkeypatch):
    from datapipe import savout
    run = made(write, tmp_path, [{"name": "t", "type": "string"}], "t\n" + "x" * 2000 + "\n" + "y\n" * 500)
    assert parse_sav(build(run)).rows[1] == {"t": "y"}
    monkeypatch.setattr(savout, "MAX_OUTPUT_BYTES", 100_000)                   # the data itself is 3 kB; the padding is 125 kB
    with pytest.raises(DataPipeError, match="too large"):
        build(run)


def test_the_limit_holds_for_what_is_written_not_only_for_the_estimate(write, tmp_path, monkeypatch):
    from datapipe import savout
    names = [f"c{i}" for i in range(200)]
    run = made(write, tmp_path, [{"name": n, "type": "string"} for n in names], ",".join(names) + "\n" + ",".join("a" for _ in names) + "\n")
    assert len(build(run)) > 8_000
    monkeypatch.setattr(savout, "MAX_OUTPUT_BYTES", 5_000)                     # the values are estimated below this, the file with its columns is not
    with pytest.raises(DataPipeError, match="too large"):
        build(run)
