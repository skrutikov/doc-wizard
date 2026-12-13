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
