import json
import xml.etree.ElementTree as ET
from evaluation.record_run import HISTORY, render_svg, render_markdown, comparison_warning, from_report


def fixture_run():
    return {
        "id": "test-run", "date": "2026-12-13", "change": "Example change",
        "notes": "Example", "threshold": 0.7, "provenance": "console-summary",
        "metrics": {"correctness": {"mean": 0.68, "scored": 10, "applicable": 10, "errors": 0}},
    }


def test_history_renders_valid_svg_and_markdown():
    runs = json.loads(HISTORY.read_text())
    root = ET.fromstring(render_svg(runs))
    assert root.tag.endswith("svg")
    assert runs[0]["id"] in render_markdown(runs)


def test_comparison_warns_on_unverified_provenance():
    run = fixture_run()
    assert "unverified baseline metadata" in comparison_warning(run, run)


def test_chart_escapes_run_id():
    run = fixture_run()
    run["id"] = "<test>"
    svg = render_svg([run])
    ET.fromstring(svg)
    assert "&lt;test&gt;" in svg
    assert "0.6800" in svg


def test_import_report_and_comparison(tmp_path):
    source = tmp_path / "report.json"
    payload = {"summary": fixture_run()["metrics"], "threshold": 0.7,
               "dataset_sha256": "dataset", "judge": {"model": "qwen", "digest": "judge"},
               "deepeval": "test", "repeat": 1}
    source.write_text(json.dumps(payload))
    run = from_report("v1", source, "Change", "Notes")
    assert run["provenance"] == "report"
    assert run["metrics"]["correctness"]["mean"] == 0.68
    assert len(run["report_sha256"]) == 64
    assert comparison_warning(run, run) == ""
    other = {**run, "dataset_sha256": "different"}
    assert "changed evaluation settings: dataset_sha256" in comparison_warning(run, other)
    assert "v1" in render_svg([run])


def test_selected_strategy_decision_survives_regeneration():
    runs = [{**fixture_run(), "id": name} for name in ("v3", "v4")]
    doc = render_markdown(runs)
    assert "Selected default: V3 (dense retrieval)" in doc
    assert "RETRIEVAL_STRATEGY=hybrid" in doc
    assert "| V4 | Hybrid retrieval | Improve ranking and evidence coverage | Measured |" in doc
