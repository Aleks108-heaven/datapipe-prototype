"""What a professional tester ran into (December 2026), each point as a test that fails on the version they had: a new draft that was not in the list,
a "Use ... instead" button that emptied the choice and then asked the server without end, a policy that went back to the default on reload, a draft
that called a broken value fine, an empty report, and a sign-off nobody could do or understand from the page."""
import json
import threading

import pytest

from conftest import EX, REAL_VIEW
from datapipe.ingest import parse_csv
from datapipe.pipeline import run_pipeline
from datapipe.schema import PII_HINT_RE, _sanitize, draft_schema, infer_schema
from datapipe.webui import make_server, settings
from test_webui_run import TOKEN, Client

CSV = ("id,name,email,age,signup_date,score\n"
       "1,Ann Lee,ann@example.com,31,2026-01-05,88.5\n2,Bob Ray,,42,2026-01-06,71.0\n3,Cy Fox,cy@example.com,thirty,2026-01-07,64.25\n"
       "4,Di Kim,di@example.com,29,2026-01-08,90\n5,\"=SUM(1,1)\",ed@example.com,35,2026-01-09,77\n6,Flo Orr,flo@example.com,51,2026-01-10,\n"
       "7,Gus Poe,gus@example.com,38,2026-01-11,55.5\n8,Hal Roe,hal@example.com,44,2026-01-12,69\n9,Ivy Sun,ivy@example.com,27,2026-01-13,93.75\n"
       "10,Jo Tan,jo@example.com,33,2026-01-14,81\n")


# ---------------------------------------------------------------- the draft
def test_a_draft_names_the_values_that_do_not_fit_and_the_empty_ones():
    schema, findings = draft_schema(parse_csv(CSV), "t")
    f = {x["name"]: x for x in findings}
    assert f["age"]["type"] == "integer" and f["age"]["misfits"] == 1 and f["age"]["misfit_rows"] == [3]
    assert f["email"]["blanks"] == 1 and f["email"]["blank_rows"] == [2] and f["score"]["blank_rows"] == [6]
    assert {c.name: c.type for c in schema.columns}["age"] == "integer"
    assert "thirty" not in json.dumps(findings)                                     # row numbers and counts, never values
    assert {c.name: c.type for c in infer_schema(parse_csv(CSV)).columns}["age"] == "string"      # without a review, a guess must not cost rows


@pytest.mark.parametrize("values,expected", [
    (["1", "2", "3", "x"], "string"),                       # 75%: not nearly all
    (["1", "x"], "string"), (["1", "2", "x", "y", "z"], "string"),
    (["101", "102", "103", "104", "007"], "string"),        # a code, not a quantity
    (["1.5", "2", "3", "4", "n/a"], "decimal"), (["2026-01-01"] * 4 + ["soon"], "date"), (["1", "2", "3", "4", "5"], "integer")])
def test_only_a_clear_majority_makes_a_type(values, expected):
    schema, _ = draft_schema(parse_csv("c\n" + "\n".join(values) + "\n"))
    assert schema.columns[0].type == expected


def test_ukrainian_headers_get_readable_names_and_personal_ones_are_recognised():
    names = ["Ім'я", "Прізвище", "Пошта", "Вік", "Щоденна оцінка"]
    schema, _ = draft_schema(parse_csv(",".join(names) + "\nАнна,Коваль,a@b.co,31,5\n"))
    assert [c.name for c in schema.columns] == ["imia", "prizvyshche", "poshta", "vik", "shchodenna_otsinka"]
    assert [c.pii for c in schema.columns] == [True, True, True, False, False]
    assert _sanitize("Café Nº", set()) == "cafe_no" and not PII_HINT_RE.search("Клієнт")


# ---------------------------------------------------------------- the report
def test_a_report_without_a_metrics_file_describes_the_columns_and_the_gaps(write, tmp_path):
    schema, _ = draft_schema(parse_csv(CSV), "t")
    path = write("s.json", json.dumps(schema.to_dict()))
    res = run_pipeline(write("t.csv", CSV), workdir=tmp_path / "w", policy_name="low", schema_path=path, actor="a")
    assert res.document["counts"]["quarantined"] == 1 and (res.run_dir / "quarantine.csv").is_file() and (res.run_dir / "issues.json").is_file()
    report = (res.run_dir / "report.md").read_text(encoding="utf-8")
    assert "| age | 9 | 0 | 9 | 27 | 51 | 330 |" in report and "Empty values: email (1), score (1)" in report
    assert "No metrics file was chosen" in report
    masked = run_pipeline(write("t.csv", CSV), workdir=tmp_path / "w", policy_name="business", schema_path=path, actor="a", max_file_mb=5)
    assert masked.status == "BLOCKED"                                               # 1 of 10 rows is more than the 5% business allows


# ---------------------------------------------------------------- the app
@pytest.fixture
def app(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "people.csv").write_text(CSV, encoding="utf-8")
    server = make_server(tmp_path / "work", port=0, token=TOKEN, data_dirs=[data], config_dirs=[EX])
    threading.Thread(target=lambda: server.serve_forever(0.05), daemon=True).start()
    server.data, server.work = data, tmp_path / "work"
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def page(app):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch(args=["--no-sandbox"])
        except Exception as exc:
            pytest.skip(f"Chromium not available: {exc}")
        pg = browser.new_page(locale="en-US")
        pg.errors, pg.checks = [], []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.on("request", lambda r: pg.checks.append(1) if r.url.endswith("/api/run/check") else None)
        pg.goto(f"http://127.0.0.1:{app.port}/?t={TOKEN}&go=run")
        pg.wait_for_selector("#run-file")
        yield pg
        assert pg.errors == []
        browser.close()


def pick(page, selector, text):
    page.select_option(selector, page.locator(f"{selector} option", has_text=text).get_attribute("value"))


def save_schema(page, empty="keep"):
    """Say what every column with empty values should do with them (the page does not save before that), then save."""
    page.wait_for_selector("#schema-save")
    for choice in page.locator(f"#schema-review input[value={empty}]").all():
        choice.check()
    page.locator("#schema-save").click()
    page.wait_for_selector("#schema-review", state="detached")                      # the page is redrawn with the saved rules chosen
    page.wait_for_selector("#run-go")


def test_a_new_draft_is_in_the_list_and_chosen_without_a_reload(page):
    from playwright.sync_api import expect
    pick(page, "#run-file", "people.csv")
    page.locator("#run-draft").click()
    expect(page.locator("#run-schema option:checked")).to_contain_text("people-DRAFT.json")
    expect(page.locator("#schema-review")).to_contain_text("Does not fit this type: 1 (rows 3)")
    expect(page.locator("#schema-review")).to_contain_text("Empty: 1 (rows 2)")


def test_the_use_instead_button_works_for_a_schema_the_page_has_not_listed_yet(page, app):
    from playwright.sync_api import expect
    pick(page, "#run-file", "people.csv")
    schema, _ = draft_schema(parse_csv(CSV), "late")
    (app.work / "schemas").mkdir(parents=True, exist_ok=True)
    (app.work / "schemas" / "late.json").write_text(json.dumps(schema.to_dict()))         # made after the page read its lists
    pick(page, "#run-schema", "schema_buyers.json")
    page.get_by_role("button", name="Use late.json instead (fits)").click()
    expect(page.locator("#run-schema option:checked")).to_contain_text("late.json")
    expect(page.locator("#run-fit")).to_contain_text("fits the file")
    before = len(page.checks)
    page.wait_for_timeout(700)
    assert len(page.checks) - before <= 1, "the page keeps asking the server"


def test_a_reload_keeps_the_policy_and_the_other_choices(page):
    from playwright.sync_api import expect
    pick(page, "#run-file", "people.csv")
    page.select_option("#run-policy", "regulated")
    page.locator("#run-actor").fill("olena")
    page.reload()
    expect(page.locator("#run-policy")).to_have_value("regulated")
    expect(page.locator("#run-actor")).to_have_value("olena")
    expect(page.locator("#run-file option:checked")).to_contain_text("people.csv")


def test_the_draft_is_not_saved_until_it_is_said_what_empty_values_mean(page, app):
    from playwright.sync_api import expect
    pick(page, "#run-file", "people.csv")
    page.select_option("#run-policy", "low")
    page.locator("#run-draft").click()
    review = page.locator("#schema-review")
    expect(review.locator("fieldset.blankchoice")).to_have_count(2)                 # email and score; no other column has a gap
    assert review.locator("input[type=radio]:checked").count() == 0                 # nothing is chosen for the person
    page.locator("#schema-save").click()
    expect(review.locator("[role=alert]")).to_contain_text("empty values in: email, score")
    assert not (app.work / "schemas" / "people-schema.json").exists()
    review.locator("input[value=drop]").first.check()                               # email: set such rows aside
    expect(review.get_by_label("Must be filled in: email")).to_be_checked()
    page.locator("#schema-save").click()
    expect(review.locator("[role=alert]")).to_contain_text("empty values in: score.")
    must = review.get_by_label("Must be filled in: score")                          # the tick box is an answer too
    must.check()
    expect(review.locator("input[value=drop]").nth(1)).to_be_checked()
    must.uncheck()
    expect(review.locator("input[value=keep]").nth(1)).to_be_checked()
    page.locator("#schema-save").click()
    expect(page.locator("#schema-review")).to_have_count(0)
    saved = {c["name"]: c.get("required", False) for c in json.loads((app.work / "schemas" / "people-schema.json").read_text(encoding="utf-8"))["columns"]}
    assert saved["email"] is True and saved["score"] is False
    page.locator("#run-go").click()
    expect(page.locator(".nextstep")).to_contain_text("Rows set aside: 2", timeout=60000)       # "thirty" and the empty e-mail


def test_regulated_from_the_draft_to_the_second_signature_without_a_terminal(page, app):
    from playwright.sync_api import expect
    (app.data / "people.csv").write_text(CSV.replace("thirty", "30"), encoding="utf-8")
    pick(page, "#run-file", "people.csv")
    page.select_option("#run-policy", "regulated")
    page.locator("#run-actor").fill("Olena")
    page.locator("#run-draft").click()
    save_schema(page)
    expect(page.locator("#run-schema option:checked")).to_contain_text("people-schema.json")
    page.locator("#run-go").click()
    expect(page.locator("#sign-form")).to_be_visible(timeout=60000)
    expect(page.locator("#run-policy-used")).to_have_text("policy: regulated")
    page.locator("#sign-name").fill("  OLENA ")
    expect(page.locator("#sign-go")).to_be_disabled()
    expect(page.locator("#sign-why")).to_contain_text("Someone else has to sign it")
    page.locator("#sign-name").fill("Taras")
    page.locator("#sign-go").click()
    expect(page.locator("#signed")).to_contain_text("Signed off by Taras")
    expect(page.locator("#sign-form")).to_have_count(0)
    events = [json.loads(x)["event"] for x in (app.work / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
    assert events[-1] == "signoff"


def test_the_server_holds_the_sign_off_rules_whatever_the_page_sends(app):
    schema, _ = draft_schema(parse_csv(CSV.replace("thirty", "30")), "t")
    (app.data / "ok.csv").write_text(CSV.replace("thirty", "30"), encoding="utf-8")
    (app.data / "s.json").write_text(json.dumps(schema.to_dict()))
    res = run_pipeline(app.data / "ok.csv", workdir=app.work, policy_name="regulated", schema_path=app.data / "s.json", actor="Olena")
    assert res.status == "PENDING_SIGNOFF"
    c = Client(app).login()
    sign = lambda **kw: c.json("POST", "/api/run/signoff", {"run": res.run_id, "reviewer": "Taras", **kw})       # noqa: E731
    assert sign(reviewer="olena")[0] == 409 and "four-eyes" in sign(reviewer="olena")[1]["error"]
    assert sign(reviewer="")[0] == 400 and sign(reviewer=["x"])[0] == 400 and sign(note=5)[0] == 400
    assert sign(run="../../x")[0] == 404 and sign(run=None)[0] == 404
    assert c.req("POST", "/api/run/signoff", {"run": res.run_id, "reviewer": "Taras"}, headers={"X-DataPipe-CSRF": "no"})[0] == 403
    assert sign()[1]["signoff"]["reviewer"] == "Taras" and sign()[0] == 409                                         # once
    assert c.json("GET", f"/api/run/result?run={res.run_id}")[1]["signoff"]["reviewer"] == "Taras"


def test_only_the_apps_own_draft_can_be_changed_and_nothing_is_overwritten(app):
    c = Client(app).login()
    options = c.json("GET", "/api/run/options")[1]
    file = next(f["id"] for f in options["files"] if f["name"] == "people.csv")
    draft = lambda: c.json("POST", "/api/run/draft-schema", {"file": file})[1]                                     # noqa: E731
    d = draft()
    columns = [{k: x[k] for k in ("name", "type", "required", "pii", "unique")} for x in d["findings"]]
    save = lambda schema, cols: c.json("POST", "/api/run/save-schema", {"schema": schema, "columns": cols})        # noqa: E731
    example = next(s["id"] for s in options["schemas"] if s["name"] == "schema_sales.json")
    assert save(example, columns)[0] == 400
    for bad in (columns[:-1], columns + columns[:1], [{**columns[0], "type": "blob"}] + columns[1:], [{**columns[0], "required": "yes"}] + columns[1:], ["x"], [{}]):
        assert save(d["id"], bad)[0] == 400, bad
    assert save(d["id"], columns)[1]["name"] == "people-schema.json"
    assert save(draft()["id"], columns)[1]["name"] == "people-schema-2.json"
    assert sorted(p.name for p in (app.work / "schemas").iterdir()) == ["people-schema-2.json", "people-schema.json"]


# ---------------------------------------------------------------- the simple view: what a person who opens the app for the first time gets
def test_a_beginner_gets_from_a_file_to_an_excel_result_in_three_steps(app, page, monkeypatch):
    from playwright.sync_api import expect
    assert REAL_VIEW == "simple"
    monkeypatch.setitem(settings.DEFAULTS, "view", REAL_VIEW)
    page.evaluate("sessionStorage.clear()")
    page.goto("about:blank")
    page.goto(f"http://127.0.0.1:{app.port}/?t={TOKEN}&go=run")
    page.wait_for_selector("#run-form.simple")
    for hidden in ("#run-schema", "#run-analysis", "#run-path"):
        expect(page.locator(hidden)).not_to_be_visible()
    pick(page, "#run-file", "people.csv")
    expect(page.locator("#run-fit")).to_contain_text("new to datapipe")
    expect(page.locator("#run-go")).not_to_be_visible()                             # one thing to press at a time
    expect(page.locator("#run-policy option")).to_have_count(2)                  # no "second person" in the way of a beginner
    expect(page.locator("#run-help")).not_to_contain_text("Regulated")
    page.locator("#run-actor").fill("Olena")
    page.select_option("#run-policy", "low")
    page.locator("#run-draft").click()
    save_schema(page)
    expect(page.locator("#run-msg")).to_contain_text("Check my file")
    page.locator("#run-go").click()
    expect(page.locator("#run-columns")).to_be_visible(timeout=60000)
    expect(page.locator(".nextstep")).to_contain_text("Rows set aside: 1")
    with page.expect_download() as d:
        page.locator("#dl-excel").click()
    assert d.value.suggested_filename.endswith("-result.xlsx")
    page.locator("#view-full").click()
    expect(page.locator("#run-schema")).to_be_visible()
    assert json.loads((app.work / "settings.json").read_text())["view"] == "full"
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 1


@pytest.mark.parametrize("view", ["simple", "full"])
def test_the_new_screens_are_complete_in_ukrainian_and_fit_a_phone(app, page, view):
    from playwright.sync_api import expect
    Client(app).login().json("POST", "/api/settings", {"language": "uk", "view": view, "policy": "low", "actor": "Олена"})
    page.evaluate("sessionStorage.clear()")                                         # saved past the page, whose own Settings form does this
    page.set_viewport_size({"width": 390, "height": 800})
    page.reload()
    page.wait_for_selector("#run-file")
    pick(page, "#run-file", "people.csv")
    page.locator("#run-help summary").click()
    page.locator("#run-draft").click()
    expect(page.locator("#schema-review")).to_contain_text("Має бути заповнено")
    save_schema(page)
    expect(page.locator("#schema-review")).to_have_count(0)
    page.locator("#run-go").click()
    expect(page.locator("#run-columns")).to_contain_text("Зведення по стовпцях", timeout=60000)
    assert page.evaluate("window.__i18nMissing") == []
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 1


def test_an_analysts_tables_are_made_on_the_page(app, page):
    from playwright.sync_api import expect
    (app.data / "people.csv").write_text("id,sex,answer,age,joined\n1,f,yes,20,2026-01-05\n2,f,=no,30,2026-01-20\n3,m,yes,40,2026-02-01\n4,m,=no,50,2026-02-02\n5,f,yes,60,2026-03-09\n",
                                         encoding="utf-8")
    pick(page, "#run-file", "people.csv")
    page.select_option("#run-policy", "low")
    page.locator("#run-draft").click()
    save_schema(page)
    page.locator("#run-go").click()
    expect(page.locator("#run-tables")).to_be_visible(timeout=60000)
    for kind, said in (("frequencies", "Running percent"), ("describe", "Standard deviation"), ("crosstab", "chi-square"), ("groups", "Median"),
                       ("months", "2026-03"), ("correlation", "a link is not a cause")):
        page.select_option("#table-kind", kind)
        page.locator("#table-go").click()
        expect(page.locator("#table-out")).to_contain_text(said)
    page.select_option("#table-kind", "frequencies")
    page.select_option("#table-column", "answer")
    page.locator("#table-go").click()
    expect(page.locator("#table-result")).to_contain_text("=no")
    expect(page.locator("#deck-go")).to_be_disabled()                             # nothing picked and the standard design
    page.locator("#deck-add").click()
    with page.expect_download() as d:
        page.locator("#deck-go").click()
    assert d.value.suggested_filename.endswith(".pptx") and open(d.value.path(), "rb").read(4) == b"PK\x03\x04"
    with page.expect_download() as d:
        page.locator("#dl-sav").click()
    assert d.value.suggested_filename.endswith("-clean.sav") and open(d.value.path(), "rb").read(4) == b"$FL2"
    with page.expect_download() as d:
        page.locator("#table-csv").click()
    text = open(d.value.path(), encoding="utf-8-sig", newline="").read()
    assert d.value.suggested_filename.endswith("-table.csv") and "\r\n'=no,2,40.0" in text            # not a formula in a spreadsheet
    Client(app).login().json("POST", "/api/settings", {"language": "uk"})
    page.set_viewport_size({"width": 390, "height": 800})
    page.reload()
    for kind in ("frequencies", "describe", "crosstab", "groups", "months", "correlation"):
        page.select_option("#table-kind", kind)
        page.locator("#table-go").click()
        expect(page.locator("#table-result")).to_be_visible()
    expect(page.locator("#run-tables")).to_contain_text("Таблиці та обчислення")
    assert page.evaluate("window.__i18nMissing") == []
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 1



def test_hints_say_what_can_be_done_with_a_file_and_make_the_table(app, page):
    from playwright.sync_api import expect
    rows = "".join(f"{i},{'f' if i % 2 else 'm'},{'yes' if i % 2 else 'no'},{20 + i},2026-0{1 + i % 3}-05\n" for i in range(1, 41))
    (app.data / "people.csv").write_text("id,sex,answer,age,joined\n" + rows, encoding="utf-8")
    pick(page, "#run-file", "people.csv")
    page.select_option("#run-policy", "low")
    page.locator("#run-draft").click()
    save_schema(page)
    page.locator("#run-go").click()
    hints = page.locator("#hints")
    expect(hints).to_be_visible(timeout=60000)
    for said in ("linked?", "differ between the groups", "month by month"):
        expect(hints).to_contain_text(said)
    assert "Does id differ" not in hints.inner_text()                            # a row number is not something to compare
    hints.locator("li", has_text="linked?").get_by_role("button").click()
    expect(page.locator("#table-out")).to_contain_text("chi-square")
    expect(page.locator("#table-out")).to_contain_text("probably linked")
    assert page.locator("#table-kind").input_value() == "crosstab"
    hints.locator("li", has_text="month by month").get_by_role("button").click()
    expect(page.locator("#table-out")).to_contain_text("2026-02")


def test_an_empty_form_is_downloaded_from_the_page(app, page):
    from playwright.sync_api import expect
    page.locator("#form-box summary").click()
    with page.expect_download() as download:
        page.locator("#form-go").click()
    assert download.value.suggested_filename.endswith("-form.xlsx")
    expect(page.locator("#form-msg")).to_contain_text("Downloads")


def test_a_file_cannot_be_run_while_its_rules_are_being_saved(app, page):
    from playwright.sync_api import expect
    pick(page, "#run-file", "people.csv")
    page.locator("#run-draft").click()
    page.wait_for_selector("#schema-save")
    for choice in page.locator("#schema-review input[value=keep]").all():
        choice.check()
    held = []
    page.route("**/api/run/save-schema", lambda route: held.append(route))           # the answer is kept back
    page.locator("#schema-save").click()
    expect(page.locator("#run-go")).to_be_disabled()
    held[0].continue_()
    expect(page.locator("#schema-review")).to_have_count(0)
    expect(page.locator("#run-go")).to_be_enabled()
