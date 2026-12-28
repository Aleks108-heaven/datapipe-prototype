"""The analyst's tables: every figure here is worked out by hand or compared with SciPy 1.x's value, and a changed or masked file gives no table."""
import json

import pytest

from datapipe.errors import AnalysisError
from datapipe.pipeline import run_pipeline
from datapipe.tables import KINDS, chi_square_p, make_table

CSV = ("id,sex,answer,age,day,email\n"
       "1,f,yes,20,2026-01-05,a@x.co\n2,f,yes,30,2026-01-20,b@x.co\n3,f,no,40,2026-02-01,c@x.co\n4,m,no,50,2026-02-02,d@x.co\n"
       "5,m,no,60,2026-03-09,e@x.co\n6,m,yes,,2026-03-10,f@x.co\n7,f,,70,2026-03-11,g@x.co\n")
SCHEMA = {"name": "s", "columns": [{"name": "id", "type": "integer"}, {"name": "sex", "type": "string"}, {"name": "answer", "type": "string"},
                                   {"name": "age", "type": "integer"}, {"name": "day", "type": "date"}, {"name": "email", "type": "string", "pii": True}]}


@pytest.fixture
def made(write, tmp_path):
    def make(policy="low", folder="w", text=CSV):
        res = run_pipeline(write("t.csv", text), workdir=tmp_path / folder, policy_name=policy, schema_path=write("s.json", json.dumps(SCHEMA)), actor="a")
        doc = json.loads((res.run_dir / "result.json").read_text(encoding="utf-8"))
        return res.run_dir, doc, lambda kind, **kw: make_table(res.run_dir, doc, kind, **kw)
    return make


def words(cells):
    return [c["t"] if isinstance(c, dict) else c for c in cells]


def plain(rows):
    return [words(r) for r in rows]


def test_frequencies_count_empty_values_apart(made):
    table = made()[2]("frequencies", column="answer")
    assert plain(table["rows"]) == [["no", "3", "42.9", "50.0", "50.0"], ["yes", "3", "42.9", "50.0", "100.0"],
                                    ["(empty)", "1", "14.3", "", ""], ["Total", "7", "100.0", "100.0", ""]]


def test_descriptive_statistics(made):
    rows = plain(made()[2]("describe")["rows"])
    age = next(r for r in rows if r[0] == "age")
    assert age == ["age", "6", "1", "45", "18.7083", "20", "32.5", "45", "57.5", "70", "0"]          # sd of 20..70 by tens: sqrt(350)


def test_a_cross_table_with_its_chi_square(made):
    table = made()[2]("crosstab", column="sex", by="answer")
    assert words(table["columns"]) == ["sex", "no", "yes", "Total"]
    assert plain(table["rows"]) == [["f", "1 (33.3%)", "2 (66.7%)", "3"], ["m", "2 (66.7%)", "1 (33.3%)", "3"], ["Total", "3 (50.0%)", "3 (50.0%)", "6"]]
    assert "chi-square 0.667, degrees of freedom 1, p = 0.414, Cramér's V 0.333" in table["notes"]
    assert any("fewer than 5" in n for n in table["notes"]) and any(n.startswith("1 row(s) with an empty value") for n in table["notes"])


@pytest.mark.parametrize("statistic,df,p", [(3.841458820694124, 1, 0.05), (5.991464547107979, 2, 0.05), (18.307038053275146, 10, 0.05),
                                            (0.5, 4, 0.9735009788392561), (100.0, 1, 1.5239706048321052e-23), (250.0, 200, 0.009379131668826098)])
def test_the_chi_square_probability(statistic, df, p):
    assert chi_square_p(statistic, df) == pytest.approx(p, rel=1e-9)


def test_figures_by_group_and_by_month_and_correlation(made):
    ask = made()[2]
    assert plain(ask("groups", column="sex", value="age")["rows"]) == [["f", "4", "40", "35", "20", "70", "160", "21.6025"],
                                                                       ["m", "2", "55", "55", "50", "60", "110", "7.0711"]]
    assert plain(ask("months", column="day", value="age")["rows"]) == [["2026-01", "2", "50", "25", ""], ["2026-02", "2", "90", "45", "+80.0"],
                                                                        ["2026-03", "3", "130", "65", "+44.4"]]
    assert plain(ask("months", column="day")["rows"])[2] == ["2026-03", "3", "+50.0"]
    table = ask("correlation")
    assert words(table["columns"]) == ["Column", "id", "age"] and float(table["rows"][0][2]) == pytest.approx(0.99, abs=0.0005)


@pytest.mark.parametrize("policy", ["business", "regulated"])
def test_a_masked_column_can_never_be_asked_for(made, policy):
    ask = made(policy, text=CSV.replace("7,f,,70", "7,f,no,70").replace("40,2026", "40,2026").replace(",,2026-03-10", ",65,2026-03-10"))[2]
    for kw in ({"column": "email"}, {"column": "nope"}, {"column": None}, {"column": ["id"]}, {"column": 'c0") FROM t --'}):
        with pytest.raises(AnalysisError, match="choose a column"):
            ask("frequencies", **kw)


def test_wrong_requests_are_said_in_words(made):
    ask = made()[2]
    for kind, kw, said in (("x", {}, "unknown kind"), (["describe"], {}, "unknown kind"), ("groups", {"column": "sex", "value": "answer"}, "column of numbers"),
                           ("months", {"column": "age"}, "column of dates"), ("crosstab", {"column": "sex", "by": "sex"}, "two different")):
        with pytest.raises(AnalysisError, match=said):
            ask(kind, **kw)


def test_a_changed_clean_file_gives_no_table_and_nothing_is_left_behind(made):
    run, _, ask = made()
    before = sorted(p.name for p in run.iterdir())
    for kind in KINDS:
        try:
            ask(kind, column="sex", by="answer", value="age")
        except AnalysisError:
            pass
    assert sorted(p.name for p in run.iterdir()) == before
    with open(run / "clean.csv", "a", encoding="utf-8") as fh:
        fh.write("9,f,yes,1,2026-01-01,z\r\n")
    with pytest.raises(AnalysisError, match="changed after the run"):
        ask("describe")


@pytest.mark.parametrize("folder", ["Дані [2026]", "it's", "a b {c}"])
def test_a_folder_name_with_unusual_characters(made, folder):
    assert made(folder=folder)[2]("frequencies", column="sex")["rows"]


def test_text_with_line_breaks_quotes_and_one_column(write, tmp_path):
    schema = write("o.json", json.dumps({"name": "o", "columns": [{"name": "t", "type": "string"}]}))
    res = run_pipeline(write("o.csv", b't\n"a\nb"\n"say ""x"", y"\n""\n"a\nb"\n'), workdir=tmp_path / "o", policy_name="low", schema_path=schema, actor="a")
    doc = json.loads((res.run_dir / "result.json").read_text(encoding="utf-8"))
    rows = plain(make_table(res.run_dir, doc, "frequencies", column="t")["rows"])
    assert rows[0][:2] == ["a\nb", "2"] and rows[1][:2] == ['say "x", y', "1"] and rows[-1][1] == str(doc["counts"]["valid"])


def test_the_rows_that_are_counted_are_the_rows_whose_checksum_was_compared(made, monkeypatch):
    """Found by a security review: the file was hashed, then read again, and could be replaced in between."""
    from datapipe import tables
    run, _, ask = made()
    real = tables.open_engine

    def replaced_meanwhile(*args, **kwargs):
        with open(run / "clean.csv", "a", encoding="utf-8") as fh:
            fh.write("9,f,yes,1,2026-01-01,z\r\n")
        return real(*args, **kwargs)

    monkeypatch.setattr(tables, "open_engine", replaced_meanwhile)
    assert plain(ask("frequencies", column="sex")["rows"])[-1][:2] == ["Total", "7"]


def test_long_numbers_and_large_sums_keep_every_digit(write, tmp_path):
    """Found by comparing with an exact calculation: the tables went through floating point, which holds about 16 digits."""
    schema = write("b.json", json.dumps({"name": "b", "columns": [{"name": "g", "type": "string"}, {"name": "code", "type": "integer"},
                                                                   {"name": "money", "type": "decimal", "scale": 2}]}))
    res = run_pipeline(write("b.csv", "g,code,money\na,614493506904739667,8254229077930.33\na,614493506904739669,0.02\n"),
                       workdir=tmp_path / "b", policy_name="low", schema_path=schema, actor="a")
    doc = json.loads((res.run_dir / "result.json").read_text(encoding="utf-8"))
    ask = lambda kind, **kw: plain(make_table(res.run_dir, doc, kind, **kw)["rows"])              # noqa: E731
    assert [r[0] for r in ask("frequencies", column="code")][:2] == ["614493506904739667", "614493506904739669"]
    assert ask("frequencies", column="money")[1][0] == "8254229077930.33"
    code, money = ask("describe")
    assert code[5:10] == ["614493506904739667", "614493506904739667.5", "614493506904739668", "614493506904739668.5", "614493506904739669"]
    assert code[4] == "1.4142" and money[9] == "8254229077930.33" and money[3] == "4127114538965.175"
    assert ask("groups", column="g", value="money")[0][6] == "8254229077930.35" and ask("groups", column="g", value="code")[0][6] == "1228987013809479336"
    assert ask("correlation")[0][2] == "-1"

