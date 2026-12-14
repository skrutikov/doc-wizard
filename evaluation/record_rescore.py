"""Record rescored historical captures separately from the original tuning log."""
import argparse
import json
import re
from pathlib import Path

from evaluation.judge_validation import sha256, assert_frozen
from evaluation.record_run import from_report, HISTORY

RESCORES = HISTORY.with_name("rescores.json")


def record_entry(original, name, results):
    capture_path = results / (original["id"] + ".capture.json")
    old_path = results / (original["id"] + ".report.json")
    new_path = results / (name + ".report.json")
    capture_bytes = capture_path.read_bytes()
    old_bytes = old_path.read_bytes()
    if sha256(old_bytes) != original.get("report_sha256"):
        raise ValueError("Original report does not match recorded checksum")
    capture = json.loads(capture_bytes)
    prior = json.loads(old_bytes)
    new = json.loads(new_path.read_bytes())
    assert_frozen(capture, prior)
    assert_frozen(capture, new)
    if new.get("source_run") != original["id"] or new.get("capture_sha256") != sha256(capture_bytes):
        raise ValueError("Rescore source identity differs")
    if new.get("kind") == "judge-calibration":
        raise ValueError("Calibration is not a RAG experiment")
    if new.get("evaluator", {}).get("agent_judge_overlap"):
        raise ValueError("Agent/judge overlap is not accepted for independent rescoring")
    entry = from_report(name, new_path, original["change"], "Rescored frozen capture: " + original["id"])
    entry.update(source_run=original["id"], source_report_sha256=original["report_sha256"],
                 capture_sha256=new["capture_sha256"], scored_at=new["scored_at"], evaluator=new["evaluator"])
    if "judge_usage" in new:
        if new["judge_usage"].get("unknown_usage") or new["judge_usage"].get("stop_reason"):
            raise ValueError("Incomplete cloud judge usage or budget stop")
        entry["judge_usage"] = new["judge_usage"]
    if any(entry["metrics"].get(k, {}).get("applicable") != v["applicable"]
           for k, v in original["metrics"].items()):
        raise ValueError("Metric coverage changed")
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="+", help="New report names, e.g. v3-judge-v2")
    args = parser.parse_args()
    originals = {r["id"]: r for r in json.loads(HISTORY.read_text())}
    existing = json.loads(RESCORES.read_text())
    results = HISTORY.parent / "results"
    for name in args.names:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name) or name in originals:
            raise ValueError("Invalid or original run name")
        report = json.loads((results / (name + ".report.json")).read_text())
        entry = record_entry(originals[report["source_run"]], name, results)
        match = next((r for r in existing if r["id"] == name), None)
        if match:
            if match != entry:
                raise ValueError("Rescore already recorded with different data")
            continue
        existing.append(entry)
    RESCORES.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n")
    print("Recorded rescores in", RESCORES)


if __name__ == "__main__":
    main()
