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
  -d '{"message":"What is high availability?"}'
```

Pass the returned `session_id` in subsequent requests to continue the conversation. Send `POST /reset-session` with that ID to reset it. Sessions are stored in memory.

## Stream an answer

```bash
curl -N http://localhost:5001/response/stream \
  -H 'Content-Type: application/json' \
  -d '{"message":"Compare high availability and fault tolerance in a table."}'
```

The POST endpoint returns Server-Sent Events (`text/event-stream`). Each event is a JSON object in an SSE `data:` frame: `session` (session_id), `delta` (text), `done`, or `error` (message). Only a completed generation is committed to session history. The original non-streaming endpoint remains available.
