# RAG tuning log

Track one controlled change at a time against the same NIST dataset and judge.

![RAG evaluation score comparison](charts/rag-scores.svg)

## Experiment history

| Run | Change | Answer relevancy | Refusal correctness | Faithfulness | Contextual precision | Contextual recall | Correctness |
|---|---|---:|---:|---:|---:|---:|---:|
| baseline | Initial advanced RAG implementation | 0.9183 | 0.9000 | 0.8829 | 0.8500 | 0.7000 | 0.6800 |
| v1 | Neighbouring-chunk expansion | 0.7533 | 0.9000 | 0.9000 | 0.8472 | 0.9000 | 0.7300 |
| v2 | Improved generation prompt | 0.7700 | 0.9000 | 0.9458 | 0.8472 | 0.9000 | 0.7500 |
| v3 | Shared follow-up resolution | 0.9633 | 0.9000 | 0.9207 | 0.8472 | 1.0000 | 0.7700 |
| v4 | Hybrid retrieval: BM25 + reciprocal rank fusion | 1.0000 | 0.9000 | 0.7700 | 0.7867 | 0.9000 | 0.7600 |

Scores are mean judge scores, not percentages of correct answers. The chart shows at most the latest five runs; the table retains every run.

## Run notes

### baseline — 2026-12-13

Initial advanced RAG implementation

First complete evaluation run.

- Provenance: report.
- Threshold: 0.70.
- Metric evaluations: 52; errors: 0.
- Capture commit: `e602a70eaf969604143c1674ab6b3bb15ef99b26`.
- Dataset SHA-256: `34e531bf52ae449b8ec6ed86dc6ccef8f74bb6d6ffb4570db774734906cb0544`.
- Judge: `qwen2.5:7b`.

### v1 — 2026-12-13

Neighbouring-chunk expansion

Window=1, maximum context chunks=6.

- Provenance: report.
- Threshold: 0.70.
- Metric evaluations: 52; errors: 0.
- Capture commit: `528a680ebfb66fcc65e7d2a0f99e6beb8b67a8b8`.
- Dataset SHA-256: `34e531bf52ae449b8ec6ed86dc6ccef8f74bb6d6ffb4570db774734906cb0544`.
- Judge: `qwen2.5:7b`.
- Neighbour window: 1; context chunk cap: 6.

### v2 — 2026-12-13

Improved generation prompt

Concise, complete, grounded synthesis.

- Provenance: report.
- Threshold: 0.70.
- Metric evaluations: 52; errors: 0.
- Capture commit: `a408efc02a01f1cd334fb251cb3e7b3f387af211`.
- Dataset SHA-256: `34e531bf52ae449b8ec6ed86dc6ccef8f74bb6d6ffb4570db774734906cb0544`.
- Judge: `qwen2.5:7b`.
- Neighbour window: 1; context chunk cap: 6.

### v3 — 2026-12-13

Shared follow-up resolution

Resolved question used for retrieval and generation.

- Provenance: report.
- Threshold: 0.70.
- Metric evaluations: 52; errors: 0.
- Capture commit: `874a3c6b8355267955acdb6d11f92f6fa7dd332a`.
- Dataset SHA-256: `34e531bf52ae449b8ec6ed86dc6ccef8f74bb6d6ffb4570db774734906cb0544`.
- Judge: `qwen2.5:7b`.
- Neighbour window: 1; context chunk cap: 6.

### v4 — 2026-12-13

Hybrid retrieval: BM25 + reciprocal rank fusion

Cosine-gated seeds; same context budget and models.

- Provenance: report.
- Threshold: 0.70.
- Metric evaluations: 52; errors: 0.
- Capture commit: `a961fa048105c0693a694a0ab215d67d8320d9d1`.
- Dataset SHA-256: `34e531bf52ae449b8ec6ed86dc6ccef8f74bb6d6ffb4570db774734906cb0544`.
- Judge: `qwen2.5:7b`.
- Neighbour window: 1; context chunk cap: 6.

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
