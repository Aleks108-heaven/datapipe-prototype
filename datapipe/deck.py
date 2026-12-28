"""The tables of a run as a PowerPoint presentation: a title slide, then every table as a real (editable) PowerPoint table and, where there is something
to draw, a real chart. PowerPoint does not have to be installed. With a presentation of your own as the design, its slides are kept and the new ones
use its layouts, fonts and colours.

Text from the data is only ever placed as text. A chart carries a small spreadsheet of its figures inside the presentation, and the library that writes
it turns a text such as =HYPERLINK(...) into a live formula and a web address into a link, so such a text gets a space in front."""
import io
import re
import zipfile

from .errors import DataPipeError
from .tables import make_table
from .webui.i18n import translate

MAX_TABLES = 30
MAX_TEMPLATE_BYTES = 50 * 1024 ** 2
MAX_TEMPLATE_UNPACKED = 500 * 1024 ** 2
ROWS_PER_SLIDE = 14
COLUMNS_PER_SLIDE = 9
MAX_CHART_POINTS = 30
_CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f\ufffe\uffff\ud800-\udfff]")
_ACTIVE = re.compile(r"^(?:[=+\-@{\t\r]|(?:https?|ftps?|file|mailto):|internal:|external:)", re.IGNORECASE)


def _clean(text):
    return _CONTROL.sub(" ", str(text))[:500]


def _chart_text(text):
    """A text that goes into the chart's spreadsheet: never a formula, never a link."""
    text = _clean(text)[:120] or " "
    return " " + text if _ACTIVE.match(text) else text


def _check_template(data):
    if len(data) > MAX_TEMPLATE_BYTES:
        raise DataPipeError("the presentation chosen as the design is too large (more than 50 MB)")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_TEMPLATE_UNPACKED:
                raise DataPipeError("the presentation chosen as the design is too large once unpacked")
    except zipfile.BadZipFile:
        raise DataPipeError("the file chosen as the design is not a PowerPoint presentation (.pptx)")


def _placeholders(layout):
    return [p.placeholder_format.type for p in layout.placeholders]


def _layout(prs, *, title_slide=False):
    """A layout of the design to build on: its title slide, or one that has a title and nothing in the way of a table."""
    from pptx.enum.shapes import PP_PLACEHOLDER as P
    decor = {P.DATE, P.FOOTER, P.SLIDE_NUMBER, P.HEADER}
    layouts = list(prs.slide_layouts)
    if title_slide:
        for layout in layouts:
            if P.CENTER_TITLE in _placeholders(layout):
                return layout
        return layouts[0]
    for layout in layouts:
        kinds = [k for k in _placeholders(layout) if k not in decor]
        if kinds == [P.TITLE]:
            return layout
    for layout in layouts:
        if P.TITLE in _placeholders(layout):
            return layout
    return layouts[-1]


def _slide(prs, title):
    """A new slide with its title set; returns (slide, top of the free area)."""
    slide = prs.slides.add_slide(_layout(prs))
    for shape in list(slide.placeholders):                    # an empty "click to add text" box would lie over the table
        if shape.placeholder_format.idx != 0:
            shape._element.getparent().remove(shape._element)
    width, height = prs.slide_width, prs.slide_height
    heading = slide.shapes.title
    if heading is None:
        heading = slide.shapes.add_textbox(width // 20, height // 25, width * 9 // 10, height // 8)
    if len(title) > 160:                                  # a long survey question is whole in the line under the title
        title = title[:159] + "…"
    heading.text_frame.text = _clean(title)
    heading.text_frame.word_wrap = True
    from pptx.util import Pt
    for paragraph in heading.text_frame.paragraphs:
        paragraph.font.size = Pt(28 if len(title) <= 50 else 20)
    return slide, max(height * 2 // 9, heading.top + heading.height if heading.top is not None else 0)


def _text_box(slide, left, top, width, height, lines, size):
    from pptx.util import Pt
    frame = slide.shapes.add_textbox(left, top, width, height).text_frame
    frame.word_wrap = True
    frame.text = "\n".join(_clean(x) for x in lines)
    for paragraph in frame.paragraphs:
        paragraph.font.size = Pt(size)


def _lines(text, width, size):
    """About how many lines a text takes in a box this wide (EMU) at this size (points): PowerPoint wraps it and makes the row taller."""
    per_line = max(1, int(width / 12700 / (size * 0.55)))
    return max(1, -(-len(_clean(text)) // per_line))


def _height(lines, size):
    return int((lines * size * 1.2 + 8) * 12700)


def _pages(rows, widths, size, room):
    """Cut the rows so that each page's rows, as tall as their wrapped text makes them, fit in the room; (rows, height) for each page."""
    pages, chunk, used = [], [], 0
    for row in rows:
        tall = _height(max(_lines(v, w - 182880, size) for v, w in zip(row, widths)), size)
        if chunk and (used + tall > room or len(chunk) == ROWS_PER_SLIDE):
            pages.append((chunk, used))
            chunk, used = [], 0
        chunk.append(row)
        used += tall
    pages.append((chunk, used))
    return pages


def _table_slides(prs, title, subtitle, columns, rows, notes):
    """The table, cut into slides that can be read: a wide one repeats its first column, a long one its header."""
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Pt
    rest = list(range(1, len(columns)))
    across = [[0] + rest[i:i + COLUMNS_PER_SLIDE - 1] for i in range(0, len(rest), COLUMNS_PER_SLIDE - 1)] or [[0]]
    width, height = prs.slide_width, prs.slide_height
    left, usable = width // 20, width * 9 // 10
    below_table = height // 40 + (_height(sum(_lines(n, usable, 11) for n in notes), 11) if notes else 0)
    pages = []
    for cols in across:
        first = usable if len(cols) == 1 else max(usable // len(cols), usable // 4)
        widths = [first] + [(usable - first) // max(len(cols) - 1, 1)] * (len(cols) - 1)
        size = 14 if len(cols) <= 5 else 12 if len(cols) <= 7 else 10
        header = _height(max(_lines(columns[c], w - 182880, size) for c, w in zip(cols, widths)), size)
        # the title and the line under it take about a third of the slide; the rest is for the rows and the notes
        room = height - height // 3 - header - below_table - height // 30
        for chunk, used in _pages([[row[c] for c in cols] for row in rows], widths, size, room):
            pages.append(([columns[c] for c in cols], chunk, widths, size, header + used))
    for number, (names, chunk, widths, size, tall) in enumerate(pages, start=1):
        slide, top = _slide(prs, title + (f" ({number}/{len(pages)})" if len(pages) > 1 else ""))
        if subtitle:
            box = _height(_lines(subtitle, usable, 14), 14)
            _text_box(slide, left, top, usable, box, [subtitle], 14)
            top += box
        table = slide.shapes.add_table(len(chunk) + 1, len(names), left, top, usable, height // 25 * (len(chunk) + 1)).table
        for at, wide in enumerate(widths):
            table.columns[at].width = wide
        for r, row in enumerate([names] + chunk):
            for c, value in enumerate(row):
                cell = table.cell(r, c)
                cell.text = _clean(value)
                for paragraph in cell.text_frame.paragraphs:
                    paragraph.font.size = Pt(size)
                    if c and r and re.match(r"^[+-]?[0-9]", str(value)):
                        paragraph.alignment = PP_ALIGN.RIGHT
        if notes and number == len(pages):
            _text_box(slide, left, top + tall + height // 40, usable, below_table, notes, 11)


def _chart_slide(prs, title, chart, more):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.util import Pt
    categories = chart["categories"][:MAX_CHART_POINTS]
    series = [s for s in chart["series"] if any(v is not None for v in s["values"][:MAX_CHART_POINTS])]
    if not categories or not series:
        return
    data = CategoryChartData()
    data.categories = [_chart_text(c) for c in categories]
    for s in series:
        data.add_series(_chart_text(s["name"]), s["values"][:len(categories)])
    slide, top = _slide(prs, title)
    width, height = prs.slide_width, prs.slide_height
    sideways = not chart.get("over_time") and (len(categories) > 6 or max(len(str(c)) for c in categories) > 12)
    kind = XL_CHART_TYPE.BAR_CLUSTERED if sideways else XL_CHART_TYPE.COLUMN_CLUSTERED
    drawn = slide.shapes.add_chart(kind, width // 20, top, width * 9 // 10, height - top - height // 9, data).chart
    drawn.font.size = Pt(12)
    drawn.has_title = False
    drawn.has_legend = len(series) > 1
    if drawn.has_legend:
        drawn.legend.position, drawn.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
    drawn.value_axis.has_major_gridlines = False
    if sideways:
        drawn.category_axis.reverse_order = True              # first category at the top, as in the table
    if len(series) == 1 and len(categories) <= 20:
        plot = drawn.plots[0]
        plot.has_data_labels = True
        plot.data_labels.number_format, plot.data_labels.number_format_is_linked = "General", False
    if len(chart["categories"]) > len(categories):
        _text_box(slide, width // 20, height - height // 10, width * 9 // 10, height // 14, [more], 11)


def from_run(run, doc, specs, *, language="en", template=None):
    """The presentation for a finished run. specs: [{"kind", "column", "by", "value", "weight"}], checked by make_table like any table."""
    if not isinstance(specs, list) or not all(isinstance(s, dict) for s in specs) or not specs:
        raise DataPipeError("choose at least one table for the presentation")
    if len(specs) > MAX_TABLES:
        raise DataPipeError(f"a presentation holds at most {MAX_TABLES} tables at a time")

    def say(message):
        return translate(message, language)

    def word(cell):
        return say(cell["t"]) if isinstance(cell, dict) else cell

    tables = []
    for spec in specs:
        found = make_table(run, doc, spec.get("kind"), spec.get("column"), spec.get("by"), spec.get("value"), spec.get("weight"))
        chart = found.get("chart")
        if chart:
            chart = {"categories": [word(c) for c in chart["categories"]], "over_time": spec.get("kind") == "months",
                     "series": [{"name": word(s["name"]), "values": s["values"]} for s in chart["series"]]}
            if spec.get("kind") == "frequencies":                 # the line for the rows not listed one by one is not a value
                keep = [i for i, c in enumerate(found["chart"]["categories"]) if not isinstance(c, dict)]
                chart["categories"] = [chart["categories"][i] for i in keep]
                chart["series"] = [{"name": s["name"], "values": [s["values"][i] for i in keep]} for s in chart["series"]]
        tables.append({"title": found["title"] or say(_PLAIN_TITLES[spec.get("kind")]), "subtitle": found.get("subtitle") or "",
                       "columns": [word(c) for c in found["columns"]], "rows": [[word(c) for c in row] for row in found["rows"]],
                       "notes": [say(n) for n in found["notes"]], "chart": chart})
    counts = doc.get("counts") or {}
    lines = [say(f"{counts.get('valid', 0)} of {counts.get('rows_total', 0)} rows passed every check"), str(doc.get("run_id", ""))]
    if doc.get("status") == "PENDING_SIGNOFF" and not (run / "signoff.json").is_file():
        lines.insert(0, say("NOT YET SIGNED by a second person"))
    return build(tables, title=(doc.get("source") or {}).get("name") or "datapipe", subtitle=" · ".join(lines), template=template,
                 more_values=say(f"the chart shows the first {MAX_CHART_POINTS} values; the table has all of them"))


_PLAIN_TITLES = {"describe": "Average, median and spread of the numbers", "correlation": "Which numbers move together (correlation)"}


def build(tables, *, title, subtitle, template=None, more_values=""):
    """tables: [{"title", "subtitle", "columns", "rows", "notes", "chart"}] with every word already in the language of the reader, all plain text.
    template: the bytes of a .pptx to take the design from (its own slides stay, in front). Returns the bytes of the presentation."""
    try:
        from pptx import Presentation
    except ImportError:
        raise DataPipeError("PowerPoint files need the library python-pptx: start datapipe with the launcher's update option, or pip install python-pptx")
    if not tables:
        raise DataPipeError("choose at least one table for the presentation")
    if len(tables) > MAX_TABLES:
        raise DataPipeError(f"a presentation holds at most {MAX_TABLES} tables at a time")
    if template is not None:
        _check_template(template)
    try:
        prs = Presentation(io.BytesIO(template)) if template is not None else Presentation()
        if template is None:
            prs.slide_width, prs.slide_height = 12192000, 6858000          # 16:9
            for shaped in [prs.slide_master, *prs.slide_layouts]:          # the built-in design is 4:3; stretch its boxes to the wider slide
                for shape in shaped.placeholders:
                    if shape._element.xfrm is not None:            # one without a place of its own takes the master's, already stretched
                        shape.left, shape.width, shape.top, shape.height = shape.left * 4 // 3, shape.width * 4 // 3, shape.top, shape.height
        first = prs.slides.add_slide(_layout(prs, title_slide=True))
        if first.shapes.title is not None:
            first.shapes.title.text_frame.text = _clean(title)
        others = [p for p in first.placeholders if p.placeholder_format.idx != 0]
        if others:
            others[0].text_frame.text = _clean(subtitle)
            for spare in others[1:]:
                spare._element.getparent().remove(spare._element)
        else:
            _text_box(first, prs.slide_width // 10, prs.slide_height * 2 // 3, prs.slide_width * 8 // 10, prs.slide_height // 6, [subtitle], 18)
        for table in tables:
            _table_slides(prs, table["title"], table.get("subtitle") or "", table["columns"], table["rows"], table.get("notes") or [])
            if table.get("chart"):
                _chart_slide(prs, table["title"], table["chart"], more_values)
        out = io.BytesIO()
        prs.save(out)
        return out.getvalue()
    except DataPipeError:
        raise
    except Exception as exc:                                    # a damaged or unusual design file fails in many ways inside the library
        if template is None:
            raise
        raise DataPipeError(f"the presentation chosen as the design could not be used ({type(exc).__name__}); try another, or the standard design")
