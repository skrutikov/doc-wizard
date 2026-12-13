import json
import xml.etree.ElementTree as ET
from evaluation.record_run import HISTORY, render_svg, render_markdown, comparison_warning


def test_history_renders_valid_svg_and_markdown():
    runs = json.loads(HISTORY.read_text())
    svg = render_svg(runs)
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    assert "0.6800" in svg
    assert "baseline" in render_markdown(runs)


def test_comparison_warns_on_unverified_provenance():
    runs = json.loads(HISTORY.read_text())
    baseline = runs[0]
    assert "unverified baseline metadata" in comparison_warning(baseline, baseline)


def test_chart_escapes_run_id():
    runs = json.loads(HISTORY.read_text())
    runs[0]["id"] = "<test>"
    root = ET.fromstring(render_svg(runs))
    assert "&lt;test&gt;" in render_svg(runs)
