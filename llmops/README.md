# LLMOps — MLflow experiment tracking

The optional local tracking stack is independent of DocWizard inference and its VPS deployment. MLflow 3.18.1 is pinned in a separate Python 3.12 image. SQLite stores metrics and metadata; the same named Docker volume stores artifacts. No additional inference model or cloud account is required.

## Start and import

From the repository root:

```bash
./llmops/run.sh up
./llmops/run.sh import
```

Open http://localhost:5002 and select the **DocWizard RAG** experiment. The eight historical runs (baseline, v1, v2, v3, v4, v5, v5b, v5c) come directly from `evaluation/history.json`. Compare runs in the UI using correctness, faithfulness, contextual precision/recall, answer relevancy and refusal correctness.

To add detailed artifacts from the local machine that performed the evaluations:

```bash
./llmops/run.sh import --with-reports
```

Full reports contain the original questions, expected/actual answers, retrieved text, citation checks, judge reasons and available agent traces. Import validates each report against the recorded SHA-256 and summary before writing any runs. Missing local reports are reported explicitly and remain summary-only. Report artifacts are JSON representations of verified content; the recorded checksum refers to the original local file bytes. Keep original captures and reports separately for later rescoring.

## Record future experiments

Use the existing evaluation workflow, then import the newly recorded run:

```bash
./evaluation/run.sh capture example
./evaluation/run.sh score example
python3 -m evaluation.record_run example --change "Describe the change"
./llmops/run.sh import --run example --with-reports
```

Git remains the source of truth for recorded metrics and provenance. The importer is safe to repeat sequentially: the run name and report checksum identify a run revision. A different report with the same name creates a separate MLflow run; earlier results are not overwritten. A summary-only import can be enriched later without duplicating its aggregate metrics. Run only one importer at a time. MLflow import timestamps are not historical evaluation wall-clock durations.

## What is tracked

- Aggregate judge scores and metric denominators/errors, without substituting zero for missing metrics.
- Parameters: capture commit, corpus/dataset/index hashes, model digests, judge and DeepEval configuration, retrieval and agent settings where recorded.
- Verified report artifacts, per-case metric scores (repeat number as metric step), median substantive response/first-text latency and available agent counters.
- Summary JSON for every run. Older summaries may lack some configuration fields; no missing measurements are invented.

## Stop / restart

```bash
./llmops/run.sh down
./llmops/run.sh up
```

The named volume persists across ordinary shutdowns. Do not use `down -v` unless intentionally deleting tracking data. The UI binds only to 127.0.0.1:5002, with explicit allowed hosts; it has no login or TLS and is not published through Caddy. It is intended for a trusted local machine, not public hosting. Reports may contain private text. The importer uses the invoking host user's UID/GID to read local reports and mounts evaluation files read-only.

This phase is offline evaluation tracking, not live production telemetry, tracing, automatic quality gates or a model registry. The original small development dataset and local judge limitations still apply.
