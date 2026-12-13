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
| v5 | Agentic evidence planning with Pydantic AI | 0.9114 | 0.9000 | 0.9468 | 0.8472 | 1.0000 | 0.7400 |
| v5b | Separate search planning and evidence selection | 0.8950 | 0.9000 | 0.7756 | 0.8083 | 1.0000 | 0.7900 |
| v5c | Stronger agent model | 0.9400 | 0.9000 | 0.9050 | 0.9306 | 0.9000 | 0.7600 |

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

### v5 — 2026-12-13

Agentic evidence planning with Pydantic AI

Maximum two additional searches; same models and judge.

- Provenance: report.
- Threshold: 0.70.
- Metric evaluations: 52; errors: 0.
- Capture commit: `a5dea96b9fee92fdb6c89db688d64f6eff0af56a`.
- Dataset SHA-256: `34e531bf52ae449b8ec6ed86dc6ccef8f74bb6d6ffb4570db774734906cb0544`.
- Judge: `qwen2.5:7b`.
- Neighbour window: 1; context chunk cap: 6.

### v5b — 2026-12-13

Separate search planning and evidence selection

Same model; dedicated selector; unchanged LLM call budget.

- Provenance: report.
- Threshold: 0.70.
- Metric evaluations: 52; errors: 0.
- Capture commit: `cb276091e20ec4ec5902d6061e8ef1916ef28154`.
- Dataset SHA-256: `34e531bf52ae449b8ec6ed86dc6ccef8f74bb6d6ffb4570db774734906cb0544`.
- Judge: `qwen2.5:7b`.
- Neighbour window: 1; context chunk cap: 6.

### v5c — 2026-12-13

Stronger agent model

Qwen 2.5 7B planner and selector; Gemma 3 4B generator.

- Provenance: report.
- Threshold: 0.70.
- Metric evaluations: 52; errors: 0.
- Capture commit: `f8301bf2627ef228d7d872ac919c652ca4281e85`.
- Dataset SHA-256: `34e531bf52ae449b8ec6ed86dc6ccef8f74bb6d6ffb4570db774734906cb0544`.
- Judge: `qwen2.5:7b`.
- Neighbour window: 1; context chunk cap: 6.

## Retrieval strategy decision

**Selected default: V3 (dense retrieval).** Keep V1 neighbouring-chunk expansion, V2 grounded synthesis prompt and V3 shared follow-up resolution. V4 (hybrid BM25 + RRF) remains available as an opt-in experiment.

Compared with V3, V4 increased mean answer relevancy from 0.9633 to 1.0000, but reduced faithfulness (0.9207 to 0.7700), contextual precision (0.8472 to 0.7867), contextual recall (1.0000 to 0.9000) and correctness (0.7700 to 0.7600). Refusal correctness was unchanged at 0.9000. The service-model comparison retrieved list-of-figures entries instead of explanatory passages. These observations motivate keeping dense retrieval as the default rather than assuming hybrid search is superior.

The decision is provisional: each version has only one run on 12 development questions, and the local judge has produced inconsistent assessments. Historical scores and provenance remain unchanged; this configuration change restores the V3 ranking rather than claiming a new measured improvement.

Use `RETRIEVAL_STRATEGY=dense` (default) or `RETRIEVAL_STRATEGY=hybrid` for future experiments. Agentic experiments also start from dense mode.

## Agentic retrieval decision (V5 → V5b → V5c)

V5 recorded 0.7400 correctness versus V3's 0.7700. Nine of ten answerable cases stalled and one exhausted its budget; only one of 39 newly retrieved passages reached generation. V5b separates bounded search decisions from a dedicated final evidence selector. The entire candidate pool remains available, including newly discovered passages.

V5b completed selection in all ten substantive cases, using 16 of 46 new passages after 17 additional searches. It achieved 0.7900 correctness, but faithfulness declined to 0.7756. No planner voluntarily finished searching.

V5c changed only the agent model to Qwen 2.5 7B; Gemma 3 4B remained the generator. All ten substantive planners voluntarily finished: seven without additional retrieval, three after one search. Three selection calls admitted four of nine newly retrieved passages across two questions. Both out-of-scope cases skipped planning. There were no fallbacks.

| Agent outcome | V5 | V5b | V5c |
|---|---:|---:|---:|
| Voluntary planner stops (of 10) | 0 | 0 | 10 |
| Extra searches | 13 | 17 | 3 |
| New passages retrieved | 39 | 46 | 9 |
| New passages used | 1 | 16 | 4 |
| Median total latency, substantive cases (GPU) | 4.89 s | 3.67 s | 2.43 s |

**Final decision: retain V3 classic dense RAG as the production default.** V3's median latency was 2.02 s. V5c improved contextual precision (0.9306 versus 0.8472), but did not improve correctness (0.7600 versus 0.7700), faithfulness (0.9050 versus 0.9207) or contextual recall (0.9000 versus 1.0000). V5b/V5c remain opt-in modes of the same two-stage agentic architecture. No second agent model is required for the CPU-only production deployment.

Limitations: 12 development questions, one capture per version, GPU timings rather than CPU or HTTP measurements. The V5c agent and judge use the same Qwen model and digest; evaluator bias is possible. The cloud-characteristics case names measured service but lacks its actual definition in retrieved context; the smoke answer conflates it with SaaS. The SaaS follow-up loses the intended comparison of consumer control. Judge scores and exact-term checks can disagree with manual review. Preserve raw local captures and reports for independent rescoring; use a larger holdout set before claiming general improvements. Section-aware chunking and parent-document retrieval are candidates for future work, not measured results.

## Experiment roadmap

| Iteration | Change | Hypothesis | Status |
|---|---|---|---|
| V1 | Neighbouring-chunk expansion | Improve contextual recall | Measured |
| V2 | Explicitly permit synthesis in the generation prompt | Improve correctness | Measured |
| V3 | Pass the resolved follow-up question to generation | Improve follow-up correctness | Measured |
| V4 | Hybrid retrieval | Improve ranking and evidence coverage | Measured |
| V5 | Agentic RAG | Measure whether adaptive retrieval helps | Measured |
| V5b | Separate search planning and evidence selection | Use useful new evidence within the same call budget | Measured |
| V5c | Qwen 2.5 7B planner and selector | Reduce unnecessary searches and improve selection | Measured |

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
