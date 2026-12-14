"""Real server integration smoke test; run inside the importer container."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from mlflow import MlflowClient
from llmops import track

client = MlflowClient(tracking_uri="http://mlflow:5000")
history = json.loads(track.HISTORY.read_text())
exp = client.get_experiment_by_name(track.EXPERIMENT)
runs = client.search_runs([exp.experiment_id])
assert len(runs) == len(history), (len(runs), len(history))
for entry in history:
    run = next(r for r in runs if r.data.tags[track.KEY_TAG] == track.import_key(entry))
    assert run.info.status == "FINISHED"
    for k, v in track.recorded_metrics(entry).items():
        assert abs(run.data.metrics[k] - v) < 1e-8, (k, v)
    assert "recorded-summary.json" in {a.path for a in client.list_artifacts(run.info.run_id)}

# Synthetic report enrichment exercises the real artifact server and repeated import.
entry = {"id": "ci-synthetic", "date": "2026-12-13", "change": "CI fixture", "notes": "",
         "provenance": "report", "threshold": .7,
         "metrics": {"correctness": {"mean": .8, "scored": 1, "applicable": 1, "errors": 0}}}
report = {"summary": entry["metrics"], "cases": [{"case": {"id": "q"}, "repeat": 1,
          "total_ms": 2000, "first_text_ms": 500, "metrics": {"correctness": {"score": .8}}}]}
with TemporaryDirectory() as temp:
    path = Path(temp) / "ci-synthetic.report.json"
    path.write_text(json.dumps(report))
    entry["report_sha256"] = track.sha(path.read_bytes())
    verified = track.load_report(entry, Path(temp))
    first = track.import_entry(client, exp.experiment_id, entry)
    second = track.import_entry(client, exp.experiment_id, entry, verified)
    third = track.import_entry(client, exp.experiment_id, entry, verified)
    assert first == second == third
    data = client.get_run(first).data
    assert data.metrics["latency.total_ms.median"] == 2000
    assert data.metrics["case.q.correctness"] == .8
    assert len(client.get_metric_history(first, "correctness")) == 1
    assert len(client.get_metric_history(first, "case.q.correctness")) == 1
    downloaded = client.download_artifacts(first, "evaluation-report.json", temp)
    assert json.loads(Path(downloaded).read_text()) == report
print("MLflow import, idempotency, and artifact enrichment verified")
