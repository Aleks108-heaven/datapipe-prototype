"""Pillow comes with python-pptx. Its ImageMath module has a known flaw with no fixed release (CVE-2026-137940), and nothing here needs it.
These tests fail as soon as that stops being true, so that the decision to live with the report is looked at again."""
import sys
from pathlib import Path

import pptx

import datapipe

sys.path.insert(0, str(Path(__file__).parent.parent / "packaging"))


def test_neither_datapipe_nor_the_powerpoint_library_names_imagemath():
    for package in (datapipe, pptx):
        for source in Path(package.__file__).parent.rglob("*.py"):
            text = source.read_text(encoding="utf-8", errors="replace")
            assert "ImageMath" not in text and "_imagingmath" not in text, source


def test_making_a_presentation_never_loads_imagemath(monkeypatch):
    for name in [n for n in sys.modules if n.split(".")[0] in ("pptx", "PIL")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "PIL.ImageMath", None)          # importing it now raises ImportError
    monkeypatch.setitem(sys.modules, "PIL._imagingmath", None)
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    data = CategoryChartData()
    data.categories = ["a"]
    data.add_series("s", [1])
    slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, 900000, 900000, data)


def test_the_standalone_program_is_built_without_it():
    from build import command
    built = command("onedir")
    assert {built[i + 1] for i, word in enumerate(built) if word == "--exclude-module"} >= {"PIL.ImageMath", "PIL._imagingmath"}
