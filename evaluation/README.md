# RAG evaluation

A fixed, versioned dataset of 12 manually authored reference cases from the bundled NIST corpus (including two fixed-history follow-ups and two unanswerable questions). The expected answers are paraphrased references; page anchors are checked against the original PDFs in CI. A fixed history makes follow-up comparisons reproducible, but does not measure a whole conversation with changing model outputs.

## Run locally

Start the usual application, then pull a separate local judge model:

```bash
./start_gpu.sh
docker compose exec ollama ollama pull qwen2.5:7b
./evaluation/run.sh capture baseline
./evaluation/run.sh score baseline
```

Capture calls the existing streaming RAG implementation with the actual index and models, preserving the answer, exact ordered retrieval passages, metadata, deterministic checks, time to first text and total latency. It does not expose a debug endpoint, change prompts or re-run retrieval. Scoring uses DeepEval in LLM-only mode with an explicit local Ollama judge (8192-token context, temperature 0). The judge is separate from the generation model but not a human expert. It can be slow or inaccurate; inspect reasons and manually audit difficult cases. No paid API key is needed. The judge image is built only when requested and never deployed to Contabo.

Try one case before the full suite:

```bash
./evaluation/run.sh capture smoke --case cloud-characteristics
./evaluation/run.sh score smoke
```

Repeat captures with `--repeat 3` if desired. Set `--judge MODEL_TAG` on score to select a different already-pulled local model. Use the same judge/digest, dataset and metric version for comparisons. Do not overwrite an existing capture or report: choose a fresh run name. Results are saved under `evaluation/results/` (ignored by Git). Capture is independent of judging, so a failed judge does not require regenerating responses. The judge writes JSON directly to a dedicated mounted temporary file; console output cannot contaminate the report. If an earlier scoring attempt ended with `Invalid JSON report`, simply rerun `score` using the existing capture. For scoring errors, inspect the saved report, remove or rename only that report, and rerun scoring.

## Metrics

- Correctness (G-Eval): reference answer completeness, correctness and requested format.
- Answer relevancy: alignment to the question (resolved question for fixed follow-ups).
- Faithfulness: support from retrieved passages.
- Contextual precision: relevance ordering of retrieved passages.
- Contextual recall: whether retrieved passages support the reference answer.
- Refusal correctness (G-Eval): correct abstention on unanswerable questions.
- Deterministic checks: citation label validity/presence, reference document/page hits, selected required terms, table format, empty retrieval for out-of-scope cases. A page hit does not prove that the correct chunk was retrieved.

Scores use an initial exploratory 0.7 threshold, not a production quality gate. For an answerable question with no retrieval, recall is zero and faithfulness/precision are skipped. Unanswerable cases use refusal correctness rather than inapplicable RAG metrics. Metric errors are distinct from low scores and excluded from means, with counts shown. Latencies are measured in the RAG process, not through HTTP/Nginx, and include model loading; compare warm/cold runs carefully.

Ordinary CI validates reference anchors, capture, score/report logic and judge dependency compatibility without running LLMs. Live evaluation is manual to avoid long CI runs and cloud costs.

## V1: neighbouring-chunk expansion

Use the existing index and the same model digests and judge as the baseline. Run:

```bash
./evaluation/run.sh capture v1
./evaluation/run.sh score v1
python3 -m evaluation.record_run v1 --change "Neighbouring-chunk expansion" --notes "Compare recall, correctness, precision and latency against baseline."
```

Captures include the actual final expanded context and retrieval roles, as well as the window size and context cap. A neighbouring chunk may score below the seed similarity threshold; it was included for continuity, not because it independently passed the threshold. Compare the original index hash and model digests; different inputs confound the experiment.

## V3: shared follow-up resolution

Capture includes `actual_resolved_question` from the exact generation path, independently of the dataset's reference `resolved_question`. The dataset reference is never passed into RAG. Inspect both fields for the follow-up cases, along with answer, evidence and citation checks. The public API and SSE envelope are unchanged. Run the same full suite with a new run ID `v3`; retain previous reports for later rescoring.

## V4: hybrid retrieval

Use the existing index and the same dataset and judge. Capture records the strategy, BM25/RRF parameters and selected source scores. Compare per-case evidence, refusals, correctness and latency with V3. No new model downloads or reindexing are required.

```bash
RETRIEVAL_STRATEGY=hybrid ./evaluation/run.sh capture v4
./evaluation/run.sh score v4
python3 -m evaluation.record_run v4 --change "Hybrid retrieval: BM25 + reciprocal rank fusion" --notes "Cosine-gated seeds; same context budget and models."
```

## Selected default

V3 dense retrieval is restored by default; V4 is opt-in. The capture records the active strategy and includes hybrid parameters only in hybrid mode. Use a fresh run ID to verify the selected configuration without overwriting historical measurements:

```bash
RAG_MODE=classic RETRIEVAL_STRATEGY=dense ./evaluation/run.sh capture v3-final
./evaluation/run.sh score v3-final
```

## V5: historical bounded agentic retrieval (Pydantic AI)

The V5 commands below document the historical experiment. Use the recorded V5 capture commit from the tuning log to reproduce it; the current code implements V5b/V5c.

The production default remains classic V3. Rebuild the backend once for the new dependency. Use the same generator, embedding model, index, judge and dataset. Enable agentic mode only for the capture container:

```bash
docker compose build backend
RAG_MODE=agentic RETRIEVAL_STRATEGY=dense ./evaluation/run.sh capture v5-smoke --case cloud-characteristics
./evaluation/run.sh score v5-smoke
RAG_MODE=agentic RETRIEVAL_STRATEGY=dense ./evaluation/run.sh capture v5
./evaluation/run.sh score v5
python3 -m evaluation.record_run v5 --change "Agentic evidence planning with Pydantic AI" --notes "At most two additional searches, six final passages; same models and judge."
```

Inspect `agent_trace` for actual decisions, searches, selected sources, fallback rate and planning latency. The trace is local and includes search queries. The capture records the Pydantic AI version and planner source checksum. A fallback is not evidence that agentic retrieval succeeded: compare status, actual context and answers alongside judge scores. The agent has no reference answers or evaluation anchors in its prompt. The 12-question suite is a development benchmark, not an independent holdout. Measure on GPU first, then CPU before enabling in production.

### V5 smoke-test refinement

The first live smoke trace repeated a broad query and rediscovered old passages. Search history is now passed to the planner, seen chunk IDs are excluded before ranking, and repeated/fruitless queries cannot erase the current evidence. `new_chunks` counts distinct newly retrieved passages, not merely returned passages. `completed`, `stalled`, `budget_exhausted`, `fallback` and `skipped` are distinct outcomes. Use a fresh run ID `v5-smoke2` for the next smoke capture; retain the earlier report. The initial V3 retrieval, final generator, model digests and maximum final context remain unchanged.

## V5b: separate evidence selection

V5 repeatedly searched and discarded most newly retrieved passages when its decision budget ended. V5b separates searching from selection. At most two search decisions plus one selection call; no more than six passages reach the unchanged generator.

```bash
RAG_MODE=agentic RETRIEVAL_STRATEGY=dense ./evaluation/run.sh capture v5b-smoke --case cloud-characteristics --case service-models --case rto-rpo
```

Inspect `agent_trace.search_stop`, `selection_status`, `new_chunks`, `new_chunks_used`, actual answers and retrieval context. A successful selection need not include new evidence if it is irrelevant; inspect actual evidence before interpreting that outcome. Compare latency and completeness with V3 and V5. Do not record the smoke run as a full benchmark.

```bash
RAG_MODE=agentic RETRIEVAL_STRATEGY=dense ./evaluation/run.sh capture v5b
./evaluation/run.sh score v5b
python3 -m evaluation.record_run v5b --change "Separate search planning and evidence selection" --notes "Same model; at most two search decisions and one selector call."
```

Keep `AGENT_MODEL` unset for this experiment so the same Gemma model is used. It can later be set to another installed Ollama tag for a separate experiment, with the tag and digest captured in agent metadata. If the agent model is also the evaluation judge, disclose the resulting potential evaluator bias. Historical V5 reports are retained; rerun the historical capture commit to reproduce V5 rather than using the current implementation.

## V5c: independent agent model (final experiment)

Use the V5b architecture with Qwen for the planner and selector and keep the Gemma generator unchanged. Pull Qwen once if it is not installed. Use fresh run IDs if the original results already exist.

```bash
RAG_MODE=agentic AGENT_MODEL=qwen2.5:7b RETRIEVAL_STRATEGY=dense ./evaluation/run.sh capture v5c
./evaluation/run.sh score v5c
python3 -m evaluation.record_run v5c --change "Stronger agent model" --notes "Qwen 2.5 7B planner and selector; Gemma 3 4B generator."
```

The agent and the judge share the same model in this experiment. Keep these results labelled accordingly. The [tuning log](../docs/RAG_TUNING.md) records the final decision: keep V3 classic dense RAG for deployment, retain V5b/V5c for opt-in experiments, and preserve local reports for future independent rescoring. No reindexing or production model change is required.

## MLflow tracking

Once a run is recorded in `evaluation/history.json`, import it into the optional local tracking service using `./llmops/run.sh import --run NAME --with-reports`. See [LLMOps instructions](../llmops/README.md). Capture and scoring remain independent of tracking, so an unavailable MLflow server cannot invalidate a completed evaluation.

## Evaluation V2: judge calibration and frozen-capture rescoring

The original eight scores, captures and tuning log remain intact. Qwen 2.5 14B is a candidate for an improved judge, not a validated replacement. The 14B and 7B models are from the same family; different digests remove exact model overlap, not all potential bias. DeepEval metric definitions, threshold, temperature and context settings are unchanged. The larger model may require partial CPU offloading. Run on the local GPU machine, not the VPS.

```bash
docker compose exec ollama ollama pull qwen2.5:14b
./evaluation/run.sh calibrate judge7-calibration --judge qwen2.5:7b
./evaluation/run.sh calibrate judge14-calibration
```

Calibration runs eight synthetic answer/context cases, with five predeclared paired checks for missing/duplicate facts, swapped RTO/RPO, unsupported claims, incomplete retrieval and inappropriate answers to unanswerable questions. These are development sanity checks, not a statistically independent judge benchmark. Failure returns exit code 2 but preserves the report. Inspect both reports before choosing a judge. The cloud pair tests relative scoring, not a hard fail for a partially correct list. No inference or historical scores are changed by calibration.

When satisfied, first rescore V3 and inspect its per-case reasons:

```bash
./evaluation/run.sh rescore v3 v3-judge-v2
```

The rescore command defaults to Qwen 2.5 14B; use `--judge MODEL` to override. It accepts a source capture and a new report name, without running retrieval or generation. No original report is overwritten. For new scoring, generation/embedding model overlap is forbidden and exact agent overlap requires an explicit `--allow-agent-judge-overlap` for historical reproduction only.

```bash
for run in baseline v1 v2 v4 v5 v5b v5c; do
  ./evaluation/run.sh rescore "$run" "$run-judge-v2" || break
done
```

Record only successful, inspected reports. The recorder requires the original capture and original checksum-matching report, verifies frozen case content and provenance against both reports, and writes a separate ledger:

```bash
python3 -m evaluation.record_rescore baseline-judge-v2 v1-judge-v2 v2-judge-v2 v3-judge-v2 v4-judge-v2 v5-judge-v2 v5b-judge-v2 v5c-judge-v2
./llmops/run.sh import --rescores --with-reports
```

Open MLflow's **DocWizard RAG — rescored** experiment in Model training mode. Original runs stay in **DocWizard RAG**. Commit `evaluation/rescores.json` after inspecting it; raw captures and reports remain ignored. Rescore entries retain original capture commit, input checksum, original report checksum, judge identity, evaluator source checksums and scoring timestamp. Capture timings remain historical, not rescoring timings. Calibration reports are not RAG experiments and should not be imported into the tuning history. A stronger judge does not solve ambiguous reference questions or prove general reliability; review disagreements manually and later use independent labelled cases.

## Atomic evaluation protocol (experimental)

The original calibration yielded Qwen 7B: 4/5 checks passed; Qwen 14B: 3/5. Both undervalued a correct RTO/RPO paraphrase, and the 14B judge also undervalued faithful claims. The structured protocol changes the measurement method rather than assuming a larger judge solves it.

```bash
./evaluation/run.sh calibrate-atomic judge7-atomic --judge qwen2.5:7b
./evaluation/run.sh calibrate-atomic judge14-atomic --judge qwen2.5:14b
```

The original `calibrate` command, fixture, metrics and reports remain available. Atomic calibration extends the eight original cases with five new cases (13 total), eight paired checks and eight absolute checks. These are development tests, not an independent benchmark. Compare the original five pairs like-for-like; do not compare raw pass counts across different fixtures.

The versioned rubric in `reference_requirements.json` binds to the original 12 reference questions and expected answers without changing captures. For the atomic protocol:

- Correctness: each reference requirement is judged against the answer as supported (1), partial (0.5), missing (0) or contradicted (0). Coverage is their mean, with a requested Markdown table as one additional binary requirement. Final correctness = coverage × (1 − contradicted factual requirements / factual requirements). Coverage and contradiction counts remain visible. Missing information is not contradiction.
- Faithfulness: extract distinct atomic claims from the answer with verbatim answer quotes, then judge them against retrieved passages. Score = fully supported claims / extracted claims; partial, missing and contradictory claims count as zero. Extra unsupported claims are penalized here, not confused with missing reference facts. No extracted claims or no retrieved passages yields an undefined score, not automatic 1.
- Contextual recall: mean reference requirement support in retrieved text (1/0.5/0), excluding format. Empty retrieval scores zero.
- Refusal correctness: binary explicit abstention AND no substantive answer to the unanswerable question. Mixed refusal plus invented answer scores zero.
- Answer relevancy and contextual precision retain the original DeepEval implementations and remain judge-dependent.

Ollama receives Pydantic JSON schemas at temperature zero (8192 context, 2048 output tokens). Every requirement/claim support verdict must have the expected ID and verbatim quote(s) from valid input text IDs, except missing verdicts, which must not cite evidence. Quotes are checked for presence, not semantic entailment; the LLM still determines entailment and can omit or misinterpret claims. There is one retry for invalid structured output. Errors remain unscored and fail the run. The report stores per-requirement verdicts, evidence, claim quotes, and protocol/rubric/source hashes. Original answers and retrieval remain byte-identical in the capture; citation markers are ignored only in the evaluator's copy of the answer.

Do not choose a judge or rescore all runs until inspecting calibration. If the atomic judge is satisfactory, first try:

```bash
./evaluation/run.sh rescore v3 v3-atomic14 --protocol atomic --judge qwen2.5:14b
```

Use a consistent protocol, rubric and judge digest for all runs. Qwen 7B cannot independently judge the V5c capture because V5c used the same agent model. Record successful rescores using the existing recorder; in MLflow filter by the `evaluator.protocol` parameter to distinguish metric definitions. Atomic and original DeepEval correctness, faithfulness, recall and refusal scores are not interchangeable. The ambiguous SaaS reference and small development dataset remain limitations. No RAG inference code or production dependencies change.

## OpenAI judge (optional, paid offline evaluation)

Both protocols can use the same OpenAI Responses API adapter. The local Ollama default, RAG inference, retrieval and Contabo deployment are unchanged. This sends evaluation questions, expected answers, generated answers and retrieved passages to OpenAI. Use only material authorized for external processing. The bundled public NIST corpus and synthetic calibration examples are suitable; do not assume future uploaded documents are. Requests use `store=false`, which is not a guarantee of zero provider retention.

Set OPENAI_API_KEY in your local shell environment using a secret manager or silent shell input. Create a key at https://platform.openai.com/api-keys. Do not commit credentials.

```bash
./evaluation/run.sh calibrate astra-deepeval --provider openai
./evaluation/run.sh calibrate-atomic astra-atomic --provider openai
```

Run the first calibration and inspect its report before running the second. Default OpenAI judge is `gpt-6.3-astra`, medium reasoning; override with `--judge MODEL --reasoning-effort high`. Each command defaults to 200 requests, 4096 maximum output tokens per request (includes reasoning), and a USD 10 estimated run budget. Override with `--max-calls`, `--max-output-tokens`, `--max-usd`. Limits are per command, not across the whole account. An approximate conservative input-token bound and maximum output allowance are checked before each request. SDK automatic retries are disabled; the atomic validation retry is counted as another request. A transport/API failure with uncertain usage stops further calls. Estimates use standard short-context rates ($8 input/$40 output per million tokens, as of 2026-12-14), charging cached inputs as uncached. They are not hard billing guarantees or invoice totals. Unknown model pricing requires explicit `--input-price` and `--output-price` in USD per million tokens. See [model pricing](https://developers.openai.com/api/docs/models/gpt-6.3-astra).

Reports include request count, reported input/output/cached/reasoning tokens, estimated USD cost, returned model IDs, provider, reasoning effort and configured limits. Reasoning tokens are already part of output tokens. Cloud IDs have no local digest; the model alias is not an immutable snapshot. The DeepEval custom model adapter and atomic judge share one usage counter. DeepEval numerical scoring may differ from its native provider wrapper (e.g. unavailable token logprobs); the original metric prompts are retained. The API key is passed only to the explicitly selected cloud judge container.

After reviewing successful calibration, rescore a frozen capture, e.g.:

```bash
./evaluation/run.sh rescore v3 v3-astra --provider openai
# Or --protocol atomic if that protocol calibrates better.
```

Record and import successful rescores as above. MLflow includes judge provenance and usage metrics when the report is imported with `--with-reports`. Calibration and failed reports stay local. Tests mock API responses and do not spend credits. Live account access, actual API cost and calibration reliability must be verified by a local run.
