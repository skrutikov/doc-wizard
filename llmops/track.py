"""Import recorded evaluation summaries into an explicitly local MLflow server.

The Git log is authoritative. Reports are optional, checksum-verified enrichments.
Import identity is the recorded run ID and source report hash (or canonical
summary hash for historical entries without reports). No LLM is invoked.
"""
import argparse
import hashlib
import json
import math
import re
import time
from datetime import datetime
from pathlib import Path
from statistics import median

HISTORY = Path("/input/evaluation/history.json")
EXPERIMENT = "DocWizard RAG"
KEY_TAG = "docwizard.import_key"


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def import_key(entry):
    source = entry.get("report_sha256") or sha(canonical(entry).encode())
    return sha(canonical([entry["id"], source]).encode())


def flatten(value, prefix=""):
    if isinstance(value, dict):
        for key, child in sorted(value.items()):
            yield from flatten(child, f"{prefix}.{key}" if prefix else key)
    elif value is not None:
        yield prefix, canonical(value) if isinstance(value, (list, bool)) else str(value)


def validate_entry(entry):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", entry["id"]):
        raise ValueError("Invalid run ID")
    if entry.get("report_sha256") and not re.fullmatch(r"[a-f0-9]{64}", entry["report_sha256"]):
        raise ValueError("Invalid report checksum")
    for name, metric in entry["metrics"].items():
        if not re.fullmatch(r"[a-z_]+", name):
            raise ValueError("Invalid metric name")
        score = metric["mean"]
        if score is not None and (not math.isfinite(score) or not 0 <= score <= 1):
            raise ValueError("Invalid mean score")
        counts = [metric[k] for k in ("scored", "applicable", "errors")]
        if any(type(n) is not int or n < 0 for n in counts) or counts[0] + counts[2] > counts[1]:
            raise ValueError("Invalid metric counts")
        if (score is None) != (counts[0] == 0):
            raise ValueError("Inconsistent metric coverage")


def recorded_metrics(entry):
    values = {}
    for name, m in entry["metrics"].items():
        if m["mean"] is not None:
            values[name] = m["mean"]
        for field in ("scored", "applicable", "errors"):
            values[f"coverage.{name}.{field}"] = m[field]
    return values


def report_metrics(report):
    """Additional observations from the original capture, not recomputed judge scores."""
    values = {}
    for field in ("requests", "responses", "input_tokens", "cached_input_tokens", "output_tokens",
                  "reasoning_tokens", "estimated_cost_usd"):
        if field in report.get("judge_usage", {}):
            values[f"judge_usage.{field}"] = report["judge_usage"][field]
    substantive = [row for row in report["cases"] if not row["case"].get("refusal")]
    for field in ("total_ms", "first_text_ms"):
        samples = [row[field] for row in substantive if row.get(field) is not None]
        if samples:
            values[f"latency.{field}.median"] = median(samples)
    traces = [r["agent_trace"] for r in substantive if r.get("agent_trace") is not None]
    if traces:
        for field in ("search_calls", "decision_calls", "selection_calls", "new_chunks", "new_chunks_used"):
            if all(field in t for t in traces):
                values[f"agent.{field}.sum"] = sum(t[field] for t in traces)
        values["agent.fallbacks"] = sum(t.get("status") == "fallback" for t in traces)
        values["agent.voluntary_stops"] = sum(t.get("search_stop") == "planner_finished" for t in traces)
    # Repeated captures use different steps for the same case.
    individual = []
    for row in report["cases"]:
        case = row["case"]["id"]
        step = int(row.get("repeat", 1)) - 1
        for name, m in row["metrics"].items():
            if m.get("score") is not None:
                individual.append((f"case.{case}.{name}", m["score"], step))
    return values, individual


def load_report(entry, results):
    path = results / (entry["id"] + ".report.json")
    if not path.is_file():
        return None
    data = path.read_bytes()
    if not entry.get("report_sha256") or sha(data) != entry["report_sha256"]:
        raise ValueError(f"{path.name}: report checksum does not match history")
    report = json.loads(data)
    for name, metric in entry["metrics"].items():
        if any(report["summary"][name][k] != v for k, v in metric.items()):
            raise ValueError(f"{path.name}: summary does not match history")
    return report


def parameters(entry):
    fields = ("git_commit", "dataset_sha256", "index_sha256", "corpus_id", "chunk_version",
              "models", "judge", "deepeval", "top_k", "min_similarity", "repeat",
              "neighbor_window", "max_context_chunks", "retrieval_strategy", "hybrid_parameters",
              "rag_source_sha256", "rag_mode", "agent_parameters", "threshold", "report_sha256",
              "source_run", "source_report_sha256", "capture_sha256", "scored_at", "evaluator")
    return dict(flatten({key: entry[key] for key in fields if key in entry}))


def import_entry(client, experiment_id, entry, report=None):
    from mlflow.entities import Metric, Param
    key = import_key(entry)
    matches = client.search_runs([experiment_id], filter_string=f"tags.`{KEY_TAG}` = '{key}'")
    if len(matches) > 1:
        raise RuntimeError(f"Duplicate import identity for {entry['id']}; inspect MLflow")
    tags = {KEY_TAG: key, "docwizard.run_id": entry["id"], "docwizard.provenance": entry["provenance"],
            "docwizard.capture_date": entry["date"], "mlflow.note.content": entry["change"] + "\n\n" + entry["notes"]}
    # Older captures may lack a precise capture timestamp. Keep that missingness explicit.
    stamp = entry.get("captured_at")
    if stamp:
        tags["docwizard.captured_at"] = stamp
    if entry.get("comparison_warning"):
        tags["docwizard.comparison_warning"] = entry["comparison_warning"]
    if matches:
        run = matches[0]
    else:
        run = client.create_run(experiment_id, tags=tags, run_name=entry["id"])
    run_id = run.info.run_id
    finished = run.info.status == "FINISHED"
    enriched = run.data.tags.get("docwizard.report_logged") == "true"
    timestamp = int(time.time() * 1000)
    if stamp:
        timestamp = int(datetime.fromisoformat(stamp).timestamp() * 1000)
    try:
        if not finished:
            client.log_batch(run_id,
                             metrics=[Metric(k, float(v), timestamp, 0) for k, v in recorded_metrics(entry).items()],
                             params=[Param(k, v) for k, v in parameters(entry).items()])
            client.log_dict(run_id, entry, "recorded-summary.json")
        if report is not None and not enriched:
            extra, cases = report_metrics(report)
            metrics = [Metric(k, float(v), timestamp, 0) for k, v in extra.items()]
            metrics.extend(Metric(k, float(v), timestamp, step) for k, v, step in cases)
            # MLflow's batch API has a bounded request size.
            for i in range(0, len(metrics), 200):
                client.log_batch(run_id, metrics=metrics[i:i+200])
            client.log_dict(run_id, report, "evaluation-report.json")
            client.set_tag(run_id, "docwizard.report_logged", "true")
        if not finished:
            client.set_terminated(run_id, status="FINISHED")
    except Exception:
        if not finished:
            client.set_terminated(run_id, status="FAILED")
        raise
    print(f"{entry['id']}: {run_id} ({'existing' if finished else 'imported'}"
          f"{', report' if report is not None else ', summary'})")
    return run_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, default=HISTORY)
    parser.add_argument("--rescores", action="store_true", help="Import the separate rescoring ledger")
    parser.add_argument("--run", action="append", help="Import only this recorded run ID; repeatable")
    parser.add_argument("--with-reports", action="store_true", help="Include local reports when checksum-verified")
    args = parser.parse_args()
    if args.rescores:
        args.history = args.history.with_name("rescores.json")
    entries = json.loads(args.history.read_text(encoding="utf-8"))
    if not entries:
        print("No recorded runs to import")
        return
    names = [e["id"] for e in entries]
    if len(names) != len(set(names)):
        raise ValueError("Duplicate run ID in history")
    if args.run and set(args.run) - set(names):
        raise ValueError("Unknown recorded run ID: " + ", ".join(sorted(set(args.run) - set(names))))
    selected = [e for e in entries if not args.run or e["id"] in args.run]
    prepared = []
    # Validate all inputs before creating any remote runs.
    for entry in selected:
        validate_entry(entry)
        report = load_report(entry, args.history.parent / "results") if args.with_reports else None
        if args.with_reports and report is None:
            print(f"{entry['id']}: no local report; importing summary only")
        prepared.append((entry, report))
    from mlflow import MlflowClient
    client = MlflowClient(tracking_uri="http://mlflow:5000")
    experiment_name = EXPERIMENT + " — rescored" if args.rescores else EXPERIMENT
    experiment = client.get_experiment_by_name(experiment_name)
    experiment_id = experiment.experiment_id if experiment else client.create_experiment(experiment_name)
    for entry, report in prepared:
        import_entry(client, experiment_id, entry, report)


if __name__ == "__main__":
    main()
