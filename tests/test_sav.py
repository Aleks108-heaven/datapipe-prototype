"""SPSS files: what the file stores is what is read, its labels and weights reach the tables, and a damaged file is refused in words."""
import json
from datetime import date, datetime
from decimal import Decimal

import pytest

from datapipe import sav as reader
from datapipe.errors import AnalysisError, IngestError
from datapipe.ingest import read_source
from datapipe.pipeline import run_pipeline
from datapipe.sav import parse_sav, read_header
from datapipe.tables import make_table

from savwriter import DATE, DATETIME, TIME, Var, sav, seconds

LONG = "Довга відповідь. " * 20                                      # 640 bytes: stored in three pieces


def survey():
    variables = [Var("resp_id"), Var("sex", values={1: "Чоловік", 2: "Жінка"}, label="Стать"), Var("score", missing=[99]),
                 Var("born", fmt=DATE), Var("sent", fmt=DATETIME), Var("spent", fmt=TIME), Var("city", 24, label="Місто"),
                 Var("comment", 700), Var("a_very_long_variable_name"), Var("w")]
    rows = [[1, 1, 5, seconds(date(1990, 2, 28)), seconds(datetime(2026, 1, 5, 9, 30, 15)), 3725, "Київ", LONG, 0.1, 2],
            [2, 2, 99, None, None, None, "  Львів ", "", -100, 1],
            [3, None, 4, seconds(date(1500, 1, 1)), seconds(date(2026, 1, 5)), -59, "", "short", 1e20, 0.5]]
    return variables, rows


@pytest.mark.parametrize("compression", [0, 1, 2])
@pytest.mark.parametrize("order", ["<", ">"])
def test_every_way_of_storing_gives_the_same_table(compression, order):
    variables, rows = survey()
    table = parse_sav(sav(variables, rows, compression=compression, order=order, weight="w"))
    assert table.columns == ["resp_id", "sex", "score", "born", "sent", "spent", "city", "comment", "a_very_long_variable_name", "w"]
    first, second, third = table.rows
    assert first == {"resp_id": 1, "sex": 1, "score": 5, "born": "1990-02-28", "sent": "2026-01-05 09:30:15", "spent": "01:02:05",
                     "city": "Київ", "comment": LONG.strip(), "a_very_long_variable_name": Decimal("0.1"), "w": 2}
    assert second["score"] is None and second["born"] is None and second["city"] == "Львів" and second["comment"] is None
    assert second["a_very_long_variable_name"] == -100
    assert third["sex"] is None and third["born"] == "1500-01-01" and third["sent"] == "2026-01-05 00:00:00" and third["spent"] == "-00:00:59"
    assert third["a_very_long_variable_name"] == Decimal("1e+20")
    assert table.weight == "w"
    assert table.labels == {"sex": {"label": "Стать", "values": {"1": "Чоловік", "2": "Жінка"}}, "city": {"label": "Місто"}}
    assert any(w.startswith("1 value(s) that the SPSS file declares as missing were read as empty: score (1)") for w in table.warnings)


def test_declared_missing_ranges_and_texts():
    variables = [Var("n", missing_range=(90, 99), missing=[-1]), Var("t", 4, missing=["NA"], values={"a": "Альфа"})]
    table = parse_sav(sav(variables, [[95, "a"], [-1, "NA"], [89, "b"], [100, "NA"]]))
    assert [r["n"] for r in table.rows] == [None, None, 89, 100]
    assert [r["t"] for r in table.rows] == ["a", None, "b", None]
    assert table.labels["t"]["values"] == {"a": "Альфа"}


def test_value_labels_of_long_texts():
    table = parse_sav(sav([Var("region", 20, values={"west-of-the-river": "Правий берег"})], [["west-of-the-river"]]))
    assert table.labels["region"]["values"] == {"west-of-the-river": "Правий берег"}


@pytest.mark.parametrize("encoding,word", [("windows-1251", "Привіт"), ("utf-8", "Привіт 🙂"), ("cp1252", "Zürich")])
def test_the_encoding_the_file_names_is_used(encoding, word):
    assert parse_sav(sav([Var("t", 32)], [[word]], encoding=encoding)).rows == [{"t": word}]


@pytest.mark.parametrize("name", ["punycode", "idna", "unicode_escape", "rot13", "hex", "undefined", "no-such-thing"])
def test_only_a_real_character_set_is_accepted_from_the_file(name):
    data = sav([Var("t", 8)], [["a"]])
    at = data.index(b"utf-8", 176)
    record = at - 8                                                     # the record's item size and count stand before the name
    changed = data[:record] + (1).to_bytes(4, "little") + len(name).to_bytes(4, "little") + name.encode() + data[at + 5:]
    with pytest.raises(IngestError, match="an encoding this computer does not know"):
        parse_sav(changed)


def test_text_that_is_not_valid_sets_its_row_aside_and_names_the_column():
    table = parse_sav(sav([Var("t", 8)], [["ok"], [b"\xff\xfe"], ["ok2"]]))
    assert [r["t"] for r in table.rows] == ["ok", "ok2"] and table.row_numbers == [1, 3]
    assert table.structural_issues == [(2, "the text in column 't' is not valid in the file's encoding (utf-8)")]


def test_a_file_cut_anywhere_is_refused_in_words_never_read_short():
    variables, rows = survey()
    for compression in (0, 1, 2):
        data = sav(variables, rows, compression=compression)
        for end in range(0, len(data) - 8, 7):
            with pytest.raises(IngestError):
                parse_sav(data[:end])


def test_a_file_that_holds_fewer_rows_than_it_says_is_refused():
    with pytest.raises(IngestError, match="says it holds 5 rows but only 2 can be read"):
        parse_sav(sav([Var("n")], [[1], [2]], declared=5))


def test_damaged_bytes_give_the_same_kind_of_refusal():
    variables, rows = survey()
    data = bytearray(sav(variables, rows, compression=2))
    for at in range(64, len(data), 5):
        broken = bytes(data[:at]) + bytes([data[at] ^ 0xFF]) + bytes(data[at + 1:])
        try:
            parse_sav(broken)
        except IngestError:
            pass                                        # any other exception fails the test


def test_the_limits_on_size(monkeypatch):
    monkeypatch.setattr(reader, "MAX_CELLS", 100)
    with pytest.raises(IngestError, match="too large"):
        parse_sav(sav([Var("a"), Var("b")], [[1, 2]] * 51))
    monkeypatch.undo()
    with pytest.raises(IngestError, match="too large"):                # text may take an eighth of the memory limit
        parse_sav(sav([Var("t", 255)], [["x" * 255]] * 100), max_memory_bytes=10_000)
    monkeypatch.setattr(reader, "MAX_UNPACKED_BYTES", 1000)
    with pytest.raises(IngestError, match="too large"):
        parse_sav(sav([Var("n")], [[1]] * 2000, compression=2))


def test_a_compressed_block_larger_than_it_says_is_not_unpacked_further():
    data = bytearray(sav([Var("n")], [[1.5]] * 1000, compression=2))
    at = len(data) - 8                                                 # the last block's two sizes end the file
    data[at:at + 4] = (16).to_bytes(4, "little")
    with pytest.raises(IngestError):
        parse_sav(bytes(data))


def test_the_column_names_alone(tmp_path):
    variables, rows = survey()
    path = tmp_path / "s.sav"
    path.write_bytes(sav(variables, rows))
    assert read_header(path, max_bytes=10 ** 6) == [v.name for v in variables]
    with pytest.raises(IngestError):
        read_header(path, max_bytes=100)


def test_a_renamed_spss_file_is_named_for_what_it_is(tmp_path):
    variables, rows = survey()
    for compression, said in ((1, "give it its .sav ending back"), (2, "give it its .zsav ending back")):
        path = tmp_path / "s.csv"
        path.write_bytes(sav(variables, rows, compression=compression))
        with pytest.raises(IngestError, match=said):
            read_source(path, max_bytes=10 ** 6)


def test_from_an_spss_file_to_a_weighted_table_with_its_labels(tmp_path):
    variables = [Var("sex", values={1: "Чоловік", 2: "Жінка"}, label="Стать"), Var("phone", 12, label="Телефон"), Var("w")]
    (tmp_path / "s.sav").write_bytes(sav(variables, [[1, "0501112233", 3], [2, "0671112233", 1], [1, "0631112233", 0.5]], weight="w"))
    (tmp_path / "s.json").write_text(json.dumps({"name": "s", "columns": [
        {"name": "sex", "type": "integer"}, {"name": "phone", "type": "string", "pii": True}, {"name": "w", "type": "decimal"}]}), encoding="utf-8")
    res = run_pipeline(tmp_path / "s.sav", workdir=tmp_path / "w", policy_name="business", schema_path=tmp_path / "s.json", actor="a")
    doc = json.loads((res.run_dir / "result.json").read_text(encoding="utf-8"))
    survey = doc["results"]["survey"]
    assert survey["weight_column"] == "w" and survey["labels"] == {"sex": {"label": "Стать", "values": {"1": "Чоловік", "2": "Жінка"}}}
    assert "Телефон" not in json.dumps(doc, ensure_ascii=False)                # nothing is kept about a personal column
    table = make_table(res.run_dir, doc, "frequencies", column="sex", weight="w")
    assert table["subtitle"] == "Стать"
    survey["labels"]["sex"]["values"]["1"] = "Жінка"                          # changed after the run
    with pytest.raises(AnalysisError, match="changed after it"):
        make_table(res.run_dir, doc, "frequencies", column="sex")
    assert [[c["t"] if isinstance(c, dict) else c for c in row] for row in table["rows"]][:2] == [["Чоловік", "3.5", "2", "77.8", "77.8", "77.8"],
                                                                                               ["Жінка", "1", "1", "22.2", "22.2", "100.0"]]


def test_a_small_file_cannot_ask_for_billions_of_labels(monkeypatch):
    monkeypatch.setattr(reader, "MAX_LABEL_ASSIGNMENTS", 5)
    labels = {i: str(i) for i in range(3)}
    with pytest.raises(IngestError, match="too large"):
        parse_sav(sav([Var("a", values=labels), Var("b", values=labels)], [[1, 2]]))


def test_compressed_data_is_bounded(monkeypatch):
    data = sav([Var("n")], [[1.5]] * 1000, compression=2)
    monkeypatch.setattr(reader, "MAX_BLOCK_BYTES", 100)
    with pytest.raises(IngestError, match="too large"):
        parse_sav(data)
    monkeypatch.undo()
    monkeypatch.setattr(reader, "MAX_PADDING", 100)
    plain = sav([Var("n")], [[1.5]], compression=1)
    padded = plain.replace(bytes([253]) + bytes(7), bytes(800) + bytes([253]) + bytes(7))
    assert padded != plain
    with pytest.raises(IngestError):
        parse_sav(padded)
