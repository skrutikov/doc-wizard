import json
from pathlib import Path
import pytest

from evaluation.judge_validation import calibration_results, model_overlap, assert_frozen, sha256
from evaluation.record_rescore import record_entry


def test_overlap_by_digest_and_model():
    data = {"models": {"generator": "g"}, "agent_parameters": {"model": "agent", "model_digest": "a"}}
    assert model_overlap(data, "alias", "a") == ["agent"]
    assert model_overlap(data, "alias", "g") == ["generation-or-embedding"]
    assert model_overlap(data, "stronger", "b") == []
    assert model_overlap({"models": {}, "agent_parameters": None}, "judge", "j") == []


def test_calibration_rejects_bad_ordering_and_missing_scores():
    data = {"calibration_pairs": [{"metric": "correctness", "good": "g", "bad": "b",
                                  "min_good": .7, "min_gap": .2, "max_bad": .69}]}
    rows = [{"case": {"id": k}, "metrics": {"correctness": {"score": v}}}
            for k, v in [("g", .9), ("b", .3)]]
    assert calibration_results(data, rows)["passed"]
    rows[1]["metrics"]["correctness"]["score"] = .9
    assert not calibration_results(data, rows)["passed"]
    rows[1]["metrics"]["correctness"]["score"] = None
    assert not calibration_results(data, rows)["passed"]


def test_calibration_fixture_ids():
    data = json.loads(Path("evaluation/judge_calibration.json").read_text())
    ids = {r["case"]["id"] for r in data["cases"]}
    assert len(ids) == len(data["cases"])
    for pair in data["calibration_pairs"]:
        assert {pair["good"], pair["bad"]} <= ids


def test_rescore_checks_frozen_inputs_and_original_report(tmp_path):
    capture = {"models": {"generator": "g"}, "cases": [{"case": {"id": "q"}, "actual_output": "A",
                 "retrieval_context": ["evidence"], "repeat": 1}]}
    summary = {"correctness": {"mean": .8, "scored": 1, "applicable": 1, "errors": 0}}
    old = {**capture, "cases": [{**capture["cases"][0], "metrics": {}}],
           "summary": summary, "threshold": .7}
    (tmp_path / "v3.capture.json").write_text(json.dumps(capture))
    (tmp_path / "v3.report.json").write_text(json.dumps(old))
    original = {"id": "v3", "change": "Classic", "metrics": summary,
                "report_sha256": sha256((tmp_path / "v3.report.json").read_bytes())}
    new = {**old, "source_run": "v3", "capture_sha256": sha256((tmp_path / "v3.capture.json").read_bytes()),
           "scored_at": "2026-12-14T20:00:00+00:00", "evaluator": {"agent_judge_overlap": False}}
    path = tmp_path / "v3-new.report.json"
    path.write_text(json.dumps(new))
    assert record_entry(original, "v3-new", tmp_path)["source_run"] == "v3"
    new["cases"][0]["actual_output"] = "changed"
    path.write_text(json.dumps(new))
    with pytest.raises(ValueError, match="Frozen case"):
        record_entry(original, "v3-new", tmp_path)
