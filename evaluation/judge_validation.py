"""Frozen-capture provenance and small paired judge calibration checks."""
import hashlib
import json
from pathlib import Path


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def model_overlap(data, model, digest):
    matches = []
    if model in data.get("models", {}) or digest in data.get("models", {}).values():
        matches.append("generation-or-embedding")
    agent = data.get("agent_parameters") or {}
    if model == agent.get("model") or digest == agent.get("model_digest"):
        matches.append("agent")
    return matches


def calibration_results(data, rows):
    scores = {r["case"]["id"]: r["metrics"] for r in rows}
    results = []
    for pair in data["calibration_pairs"]:
        good = scores[pair["good"]][pair["metric"]].get("score")
        bad = scores[pair["bad"]][pair["metric"]].get("score")
        passed = (good is not None and bad is not None and good >= pair["min_good"]
                  and good - bad + 1e-9 >= pair["min_gap"]
                  and ("max_bad" not in pair or bad <= pair["max_bad"]))
        results.append({**pair, "good_score": good, "bad_score": bad, "passed": passed})
    checks = []
    for check in data.get("calibration_checks", []):
        score = scores[check["case"]][check["metric"]].get("score")
        passed = score is not None and check["min"] - 1e-9 <= score <= check["max"] + 1e-9
        checks.append({**check, "score": score, "passed": passed})
    return {"passed": all(r["passed"] for r in results + checks), "pairs": results, "checks": checks}


def assert_frozen(capture, report):
    """The scored report must preserve all original capture data exactly."""
    for k, v in capture.items():
        if k != "cases" and report.get(k) != v:
            raise ValueError(f"Capture metadata differs: {k}")
    if len(capture["cases"]) != len(report["cases"]):
        raise ValueError("Case count differs")
    for original, scored in zip(capture["cases"], report["cases"]):
        if {k: v for k, v in scored.items() if k != "metrics"} != original:
            raise ValueError("Frozen case differs: " + original["case"]["id"])
