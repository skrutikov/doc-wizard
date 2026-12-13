# DocWizard backend

FastAPI handles conversation sessions, vector retrieval and answer generation through Ollama.

## Run

Start the stack from the repository root:

```bash
docker compose up -d --build
```

API: http://localhost:5001  
OpenAPI documentation: http://localhost:5001/docs

## Test a request

```bash
curl -fsS http://localhost:5001/response \
  -H 'Content-Type: application/json' \
  -d '{"message":"What are the five essential characteristics of cloud computing?"}'
```

Pass the returned `session_id` in subsequent requests to continue the conversation. Send `POST /reset-session` with that ID to reset it. Sessions are stored in memory.

## Stream an answer

```bash
curl -N http://localhost:5001/response/stream \
  -H 'Content-Type: application/json' \
  -d '{"message":"Compare IaaS, PaaS and SaaS in a table."}'
```

The POST endpoint returns Server-Sent Events (`text/event-stream`). Each event is a JSON object in an SSE `data:` frame: `session` (session_id), `delta` (text), `done` (sources), or `error` (message). Only a completed generation is committed to session history. The original non-streaming endpoint remains available and returns `session_id`, `answer` and `sources`.

## Retrieval diagnostics

```bash
docker compose logs -f backend
```

The retrieval log contains a trace ID, rewrite decision, elapsed time, similarity threshold, candidate chunk IDs, cosine similarities and accepted/rejected status. The latest question is always searched; likely follow-ups also use a rewritten query. Candidate scores are merged by maximum cosine similarity. Raw query text is not logged by default; set `RAG_LOG_QUERIES=true` in the backend environment only for controlled debugging.

Source records reference one-based PDF page numbers and include cosine scores, not calibrated confidence values. Citation labels in generated text are model outputs; the source list is built from actual retrieved metadata, not generated URLs.

## Neighbouring-chunk expansion (V1)

The original top three cosine matches must still pass the 0.30 threshold. Keep those matches first, then add immediate preceding/following passages from the same document and PDF checksum, preferring same-page continuation. Deduplicate and cap the default context at six chunks (at most three additional passages with the default top-k). Never expand an empty retrieval or cross a missing PDF page. No re-embedding is required. Each source retains its own cosine score, even below the threshold for an expanded neighbour, and is tagged `retrieval_role: match` or `neighbor`. The retrieval log distinguishes threshold candidates from the final context.

This is an experimental context expansion, not a relevance guarantee: extra text may improve recall or introduce distractors, increase prompt latency, or exceed the model's context capacity with long chat histories. The generation prompt, query rewriting, similarity threshold and model settings are unchanged for V1.

## Generation prompt (V2)

V2 changes only the generation system prompt. It permits grounded synthesis and requested output formats, asks for distinct items and explicit evidence gaps, and discourages tangents and unsupported examples. V1 retrieval, query rewriting, model settings and the index are unchanged. Evaluate on the existing dataset using the same judge before deciding whether to keep the prompt. Missing evidence and mistaken follow-up referents still require separate retrieval/rewrite improvements.

## Shared follow-up resolution (V3)

Resolve a context-dependent question once, with explicit ordered-list reference guidance. Use that result for both vector retrieval and generation, retaining the original question and the V1 maximum-cosine fusion of original and rewritten queries. The generation system prompt is unchanged. Standalone questions use the same generation input as V2. The rewrite is a proposed interpretation, not factual evidence; an empty, multiline, oversized or failed rewrite falls back to the original question. Raw queries remain private by default. Rewrite latency is logged separately for changed questions; retrieval timing in the generation path excludes rewriting. This does not guarantee that the small model resolves references correctly or that vector search retrieves appropriate passages.

## Hybrid retrieval (V4)

Build a cached, in-memory BM25 index from the existing chunk text; no new dependencies, embeddings or persistent index format. The dense score is still the maximum cosine over the original and resolved questions. Both ranked candidate lists contain only chunks meeting the existing cosine floor (0.30 by default); lexical ranking uses the resolved standalone question. Fuse up to 20 dense and 20 positive BM25 candidates (at least top-k if configured higher) with reciprocal rank fusion, RRF k=60. BM25 uses k1=1.5 and b=0.75 with Unicode normalization and a small English/German stopword list. Return the best three fused seeds by default and expand neighbours exactly as in V3. The generation and rewrite prompts, model, and existing index stay unchanged. `score` remains cosine similarity; `bm25_score` and `fusion_score` are distinct ranking diagnostics, not probabilities. A neighbour can still be below the seed threshold; its fusion score is null if it was outside both candidate lists. The frontend still displays cosine. Hybrid ranking may promote irrelevant keyword matches or contents pages; the cosine gate is conservative but does not guarantee abstention. Evaluate before deployment.

## Selected retrieval strategy

Dense retrieval (V3) is the default. V4 hybrid retrieval is retained for optional experiments because its single-run evaluation showed lower faithfulness, precision, recall and correctness. See [RAG tuning log](../docs/RAG_TUNING.md).

```bash
RETRIEVAL_STRATEGY=hybrid docker compose up -d --build backend
# Restore the default:
RETRIEVAL_STRATEGY=dense docker compose up -d backend
```

The setting is validated at startup. Dense mode uses the original V3 ranking and does not build the lexical index. Both modes use the same threshold, neighbour expansion, rewrite and generation prompts. No reindexing is required.

## Agentic evidence planning (V5)

`RAG_MODE=classic` (default) retains V3. `RAG_MODE=agentic` enables an experimental Pydantic AI evidence planner using the existing Gemma model over Ollama's local OpenAI-compatible endpoint. Native JSON-schema output is validated as a search/finish decision, rather than relying on model-native function calling. Python executes the only available action: read-only local retrieval. No external API or new model is needed. The agent starts from V3 evidence, can perform at most two focused searches and three decisions, retains at most six passages before adding up to three new passages per search, and selects at most six for the unchanged final generator. Empty initial retrieval skips planning, preserving the existing abstention mechanism. Invalid decisions or planner errors fall back to initial evidence. Repeated queries are skipped with feedback; on a stalled or exhausted decision budget the planner returns bounded retained evidence and records the distinct stop status. Additional searches rank only previously unseen chunks, without neighbour expansion on the filtered list. Search history is supplied to each decision, and empty or fruitless searches do not erase the working evidence. Final citations are relabelled from actual selected chunks. Additional passage cosine scores refer to their search query, not necessarily the original question. Planner status, counts, latency and source IDs are logged; raw search queries are not logged by the planner. The extra steps increase time to first token, especially on CPU; search itself still uses the existing synchronous embedding calls. The planner uses no more than 30 seconds per decision and has a 90-second overall cancellation scope (blocking retrieval may delay cancellation). No change to public response format or streaming generator.

```bash
RAG_MODE=agentic docker compose up -d --build backend
# Restore the selected V3 default:
RAG_MODE=classic docker compose up -d backend
```
