# RAG tuning log

Track one controlled change at a time against the same NIST dataset and judge.

![RAG evaluation score comparison](charts/rag-scores.svg)

## Experiment history

| Run | Change | Answer relevancy | Refusal correctness | Faithfulness | Contextual precision | Contextual recall | Correctness |
|---|---|---:|---:|---:|---:|---:|---:|
| baseline | Initial advanced RAG implementation | 0.9183 | 0.9000 | 0.8829 | 0.8500 | 0.7000 | 0.6800 |

Scores are mean judge scores, not percentages of correct answers. The chart shows at most the latest five runs; the table retains every run.

## Run notes

### baseline — 2026-12-13

Initial advanced RAG implementation

First full local evaluation; 12 cases, 52 metric evaluations, no errors. Contextual recall and answer correctness are the main targets for improvement. Aggregate values transcribed from the console output; import the original report to attach exact run provenance.

- Provenance: console-summary.
- Threshold: 0.70.
- Metric evaluations: 52; errors: 0.

## Planned experiments

| Iteration | Change | Hypothesis |
|---|---|---|
| V1 | Neighbouring-chunk expansion | Improve contextual recall |
| V2 | Explicitly permit synthesis in the generation prompt | Improve correctness |
| V3 | Pass the resolved follow-up question to generation | Improve follow-up correctness |
| V4 | Hybrid retrieval | Improve ranking and evidence coverage |
| V5 | Agentic RAG | Measure whether adaptive retrieval helps |

These are hypotheses, not measured improvements. Run the same evaluation after each change.

## Record a run

From the repository root:

```bash
./evaluation/run.sh capture v1
./evaluation/run.sh score v1
python3 -m evaluation.record_run v1 --change "Neighbouring-chunk expansion" --notes "Observed results and decision."
```

Commit `evaluation/history.json`, this log and the SVG together. Full captures and judge reports remain local and should be retained for later MLflow import. The initial console-only baseline can be enriched with its original report using `--replace`.

Compare runs using the same dataset, judge configuration and metric version; preserve model digests and corpus/index fingerprints to explain changes. Do not select a production threshold from this small development dataset alone.
