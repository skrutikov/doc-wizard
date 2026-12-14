# DocWizard

Document question answering using RAG, FastAPI, React and local Ollama inference.

## Run locally

Requires Bash, Docker and Docker Compose v2.

```bash
git clone https://github.com/skrutikov/doc-wizard.git
cd doc-wizard
./start_gpu.sh
```

Open http://localhost:8081. The first run downloads Gemma 3 4B and EmbeddingGemma and generates the bundled NIST knowledge index (364 PDF pages; allow time for initial embedding). Models and the index are stored in Docker volumes.

The startup script detects NVIDIA GPU support in Docker automatically. Use `./start_gpu.sh --cpu` to force CPU mode or `./start_gpu.sh --gpu` to require GPU mode.

## Use your own documents

The bundled knowledge base contains five original NIST publications on cloud computing, contingency planning, container security and generative AI risk. Answers stream with page-level source references. To replace or extend it with PDFs, follow the [ingestion instructions](ingest/README.md).

## Retrieval modes

Classic dense RAG (V3) is the default for local and VPS use. Optional bounded agentic retrieval uses Pydantic AI with separate search planning and evidence selection. See the [backend instructions](backend/README.md#agentic-evidence-planning-v5b--v5c) for activation and the [tuning log](docs/RAG_TUNING.md) for the measured trade-offs.

## Components

- [Backend](backend/README.md): FastAPI, retrieval and Ollama integration.
- [Frontend](frontend/readme.md): React, TypeScript, Vite and assistant-ui.
- [Ingest](ingest/README.md): Page-aware PDF extraction, chunk metadata and batched embeddings.
- [Infrastructure](deployment/README.md): Ubuntu VPS provisioning, authenticated HTTPS, GHCR publishing, digest-pinned CD and rollback.

## Evaluation

[Evaluation](evaluation/README.md): fixed NIST reference dataset, real streaming captures, deterministic checks and DeepEval scoring with a local judge.

See the [RAG tuning log](docs/RAG_TUNING.md) for measured progress and experiment comparisons.

## LLMOps

[MLflow tracking](llmops/README.md): optional local experiment dashboard, historical run import, metrics, verified evaluation artifacts and native RAG traces. No production service changes.

## Deployment

The password-protected demo is available at https://doc-wizard.krutikov.com. GitHub Actions tests the application, publishes container images to GHCR and deploys a digest-pinned release on the configured production branch.
