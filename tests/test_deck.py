"""The presentation: real tables and charts, everything inside the slide, text from the data never a formula or a link, and the page's own download."""
import base64
import io
import json
import re
import threading
import zipfile

import pytest

pptx = pytest.importorskip("pptx")

from conftest import EX                                                                          # noqa: E402
from datapipe import deck                                                                        # noqa: E402
from datapipe.errors import DataPipeError                                                        # noqa: E402
from datapipe.pipeline import run_pipeline                                                       # noqa: E402
from datapipe.webui import make_server                                                           # noqa: E402
from test_webui_run import TOKEN, Client                                                         # noqa: E402

LONG = "Наскільки ви задоволені тим, як працює служба підтримки, коли ви звертаєтеся до неї телефоном або листом, і чому саме так? "
TRAPS = ['=HYPERLINK("http://example.com","x")', "+1+1", "@SUM(A1)", "http://example.com/a", "mailto:a@b.co", "-2"]


def presentation(data):
    return pptx.Presentation(io.BytesIO(data))


def texts(prs):
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                yield shape.text_frame.text
            if shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        yield cell.text


def inside_the_slide(prs):
    for number, slide in enumerate(prs.slides, start=1):
        for shape in slide.shapes:
            assert shape.left >= 0 and shape.top >= 0, (number, shape.name)
            assert shape.left + shape.width <= prs.slide_width + 10 and shape.top + shape.height <= prs.slide_height + 10, (number, shape.name)


@pytest.fixture
def made(write, tmp_path):
    rows = "".join(f"{i},{TRAPS[i % len(TRAPS)].replace(chr(34), chr(34) * 2).join([chr(34), chr(34)])},{i % 5 + 1},{i % 3 + 1}\n" for i in range(60))
    res = run_pipeline(write("t.csv", "id,trap,score,w\n" + rows), workdir=tmp_path / "w", policy_name="low", schema_path=write("s.json", json.dumps(
        {"name": "s", "columns": [{"name": "id", "type": "integer"}, {"name": "trap", "type": "string"}, {"name": "score", "type": "integer"},
                                  {"name": "w", "type": "integer"}]})), actor="a")
    return res.run_dir, json.loads((res.run_dir / "result.json").read_text(encoding="utf-8"))


def test_a_run_becomes_slides_with_real_tables_and_charts(made):
    run, doc = made
    specs = [{"kind": "frequencies", "column": "score"}, {"kind": "groups", "column": "trap", "value": "score"}, {"kind": "describe"},
             {"kind": "crosstab", "column": "trap", "by": "score", "weight": "w"}]
    data = deck.from_run(run, doc, specs, language="uk")
    prs = presentation(data)
    inside_the_slide(prs)
    shapes = [s for slide in prs.slides for s in slide.shapes]
    assert sum(s.has_table for s in shapes) >= 4 and sum(s.has_chart for s in shapes) >= 3
    said = "\n".join(texts(prs))
    assert "Відсоток" in said and "Усі перевірки пройшли 60 з 60 рядків" in said and doc["run_id"] in said
    assert TRAPS[0] in said                                                # in a slide's own table a text is only a text


def test_nothing_from_the_data_is_a_formula_or_a_link_in_a_charts_spreadsheet(made):
    run, doc = made
    data = deck.from_run(run, doc, [{"kind": "frequencies", "column": "trap"}, {"kind": "crosstab", "column": "score", "by": "trap"},
                                    {"kind": "crosstab", "column": "trap", "by": "score"}])
    outer = zipfile.ZipFile(io.BytesIO(data))
    sheets = [n for n in outer.namelist() if n.endswith(".xlsx")]
    assert sheets
    for name in sheets:
        inner = zipfile.ZipFile(io.BytesIO(outer.read(name)))
        xml = "".join(inner.read(n).decode("utf-8") for n in inner.namelist() if n.startswith("xl/worksheets/"))
        assert not re.search(r"<f[ >/]", xml) and "<hyperlink" not in xml, name
    for name in outer.namelist():
        if name.endswith(".rels"):
            assert 'TargetMode="External"' not in outer.read(name).decode("utf-8"), name


def test_long_questions_wide_and_long_tables_stay_on_the_slides():
    columns = ["Відповідь"] + [LONG[:40] + str(i) for i in range(20)]
    rows = [[LONG[:90] + str(r)] + [str(r * c) for c in range(20)] for r in range(50)]
    data = deck.build([{"title": LONG * 3, "subtitle": LONG * 2, "columns": columns, "rows": rows, "notes": [LONG, LONG]}], title="t", subtitle="s")
    prs = presentation(data)
    inside_the_slide(prs)
    seen = [cell for slide in prs.slides for shape in slide.shapes if shape.has_table
            for row in list(shape.table.rows)[1:] for cell in [row.cells[0].text]]
    assert len(seen) == 150 and set(seen) == {r[0] for r in rows}             # 3 runs of 8 columns across; no row lost between slides
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_table:                                              # the rows' wrapped height, not the height asked for
                tall = sum(deck._height(max(deck._lines(c.text, shape.table.columns[i].width - 182880, 10) for i, c in enumerate(row.cells)), 10)
                           for row in shape.table.rows)
                assert shape.top + tall <= prs.slide_height


def test_an_own_design_keeps_its_slides_and_a_wrong_file_is_named(made, tmp_path):
    run, doc = made
    own = pptx.Presentation()
    own.slides.add_slide(own.slide_layouts[0]).shapes.title.text = "Наша компанія"
    buffer = io.BytesIO()
    own.save(buffer)
    prs = presentation(deck.from_run(run, doc, [{"kind": "frequencies", "column": "score"}], template=buffer.getvalue()))
    assert prs.slides[0].shapes.title.text == "Наша компанія" and len(prs.slides) == 4 and prs.slide_width == own.slide_width
    for wrong in (b"not a zip", b"PK\x05\x06" + bytes(18)):
        with pytest.raises(DataPipeError, match="design"):
            deck.from_run(run, doc, [{"kind": "describe"}], template=wrong)


def test_limits_on_what_is_asked(made):
    run, doc = made
    for bad in ([], None, "x", [1], [{"kind": "describe"}] * 31):
        with pytest.raises(DataPipeError):
            deck.from_run(run, doc, bad)
    with pytest.raises(DataPipeError, match="unknown kind"):
        deck.from_run(run, doc, [{"kind": "../../x"}])


def test_the_command_line_writes_the_file(made, tmp_path, capsys):
    from datapipe.cli import main
    run, doc = made
    out = tmp_path / "out.pptx"
    assert main(["--workdir", str(run.parents[1]), "deck", run.name, "--table", "frequencies:score", "--table", "groups:trap:score",
                 "--language", "uk", "-o", str(out)]) == 0
    assert len(presentation(out.read_bytes()).slides) == 5
    assert main(["--workdir", str(run.parents[1]), "deck", "../../x", "--table", "describe"]) == 1


def test_the_page_gets_the_presentation_only_with_its_key_and_token(tmp_path, write):
    data = tmp_path / "data"
    data.mkdir()
    (data / "p.csv").write_text("a,b\n1,x\n2,y\n3,x\n", encoding="utf-8")
    own = pptx.Presentation()
    own.save(data / "design.pptx")
    res = run_pipeline(data / "p.csv", workdir=tmp_path / "w", policy_name="low", actor="a",
                       schema_path=write("s.json", json.dumps({"name": "s", "columns": [{"name": "a", "type": "integer"}, {"name": "b", "type": "string"}]})))
    server = make_server(tmp_path / "w", port=0, token=TOKEN, data_dirs=[data], config_dirs=[EX])
    threading.Thread(target=lambda: server.serve_forever(0.05), daemon=True).start()
    try:
        c = Client(server).login()
        design = c.json("GET", f"/api/run/result?run={res.run_id}")[1]["designs"][0]
        assert design["name"] == "design.pptx" and str(data) not in design["id"]
        body = {"run": res.run_id, "tables": [{"kind": "frequencies", "column": "b"}], "design": design["id"], "language": "uk"}
        status, made = c.json("POST", "/api/run/deck", body)
        assert status == 200 and made["name"] == res.run_id + ".pptx"
        assert "Значення" in "\n".join(texts(presentation(base64.b64decode(made["data"]))))
        assert c.json("POST", "/api/run/deck", {**body, "design": str(data / "design.pptx")})[0] == 400      # an id, never a path
        assert c.json("POST", "/api/run/deck", {**body, "run": "../x"})[0] == 404
        assert c.json("POST", "/api/run/deck", {**body, "tables": []})[0] == 400
        assert c.req("POST", "/api/run/deck", body, headers={"X-DataPipe-CSRF": "no"})[0] == 403
        assert c.req("POST", "/api/run/deck", body, headers={"Origin": "http://evil.example"})[0] == 403
        assert Client(server).req("POST", "/api/run/deck", body)[0] == 401
    finally:
        server.shutdown()
        server.server_close()


def design_with(*boxes, height=4):
    from pptx.util import Inches
    own = pptx.Presentation()
    for text in boxes:
        slide = own.slides.add_slide(own.slide_layouts[6])
        frame = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(height)).text_frame
        parts = text.split("|")                                     # PowerPoint often splits a tag between runs
        frame.paragraphs[0].add_run().text = parts[0]
        for part in parts[1:]:
            frame.paragraphs[0].add_run().text = part
    buffer = io.BytesIO()
    own.save(buffer)
    return buffer.getvalue()


def test_tags_in_an_own_design_are_filled_where_they_stand(made):
    run, doc = made
    template = design_with("Файл {{fi|le}}: {{valid}} з {{rows}}, відкладено {{ set_aside }}", "{{table frequencies:score}}",
                           "{{chart groups:trap:score weight=w}}")
    prs = presentation(deck.from_run(run, doc, [], language="uk", template=template))
    assert len(prs.slides) == 3
    assert prs.slides[0].shapes[0].text_frame.text == "Файл t.csv: 60 з 60, відкладено 0"
    table = next(s for s in prs.slides[1].shapes if s.has_table)
    assert table.table.cell(0, 0).text == "Значення" and table.left == 914400 and table.top == 914400
    assert any(s.has_chart for s in prs.slides[2].shapes)
    assert "{{" not in "\n".join(texts(prs))
    inside_the_slide(prs)


@pytest.mark.parametrize("box,said", [("{{table nothing}}", "unknown kind"), ("{{total}}", "not known"), ("see {{table describe}}", "not alone"),
                                      ("{{table crosstab:score:id}}", "crosstab|values|columns|fit")])
def test_a_tag_that_cannot_be_filled_stops_with_words(made, box, said):
    run, doc = made
    with pytest.raises(DataPipeError, match=said):
        deck.from_run(run, doc, [], template=design_with(box))


def test_a_table_that_does_not_fit_is_not_cut(made):
    run, doc = made
    with pytest.raises(DataPipeError, match="does not fit"):
        deck.from_run(run, doc, [], template=design_with("{{table frequencies:id}}"))


def test_a_design_with_tags_still_says_that_nobody_has_signed(made):
    run, doc = made
    unsigned = {**doc, "status": "PENDING_SIGNOFF"}
    prs = presentation(deck.from_run(run, unsigned, [], language="uk", template=design_with("{{table frequencies:score}}", "{{rows}}")))
    for slide in prs.slides:
        assert any(s.has_text_frame and s.text_frame.text == "ЩЕ НЕ ПЕРЕВІРЕНО Й НЕ ПІДТВЕРДЖЕНО" for s in slide.shapes)


def test_a_file_name_that_looks_like_a_tag_stays_a_text(made):
    run, doc = made
    odd = {**doc, "source": {"name": "{{table describe}}"}}
    prs = presentation(deck.from_run(run, odd, [], template=design_with("{{file}}", "Звіт: {{file}}")))
    assert [s.text_frame.text for slide in prs.slides for s in slide.shapes] == ["{{table describe}}", "Звіт: {{table describe}}"]
    assert not any(s.has_table for slide in prs.slides for s in slide.shapes)
