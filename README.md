# DocWizard

Document question answering using RAG, FastAPI, React and local Ollama inference.

## Run locally

Requires Bash, Docker and Docker Compose v2.

```bash
git clone https://github.com/skrutikov/doc-wizard.git
cd doc-wizard
./start.sh
```

Open http://localhost:8081. The first run downloads Gemma 3 4B and EmbeddingGemma and generates the demo knowledge index. Models and the index are stored in Docker volumes.

The startup script detects NVIDIA GPU support in Docker automatically. Use `./start.sh --cpu` to force CPU mode or `./start.sh --gpu` to require GPU mode.

## Use your own documents

The bundled knowledge base contains synthetic demo text. To replace or extend it with PDFs, follow the [ingestion instructions](Ingest/README.md).

## Components

- [Backend](Backend/README.md): FastAPI, retrieval and Ollama integration.
- [Frontend](Frontend/readme.md): React, TypeScript, Vite and assistant-ui.
- [Ingest](Ingest/README.md): PDF extraction, chunking and embedding.
- [Infrastructure](infra/README.md): Ubuntu VPS provisioning, Docker deployment and authenticated HTTPS with Ansible and Caddy.

## Deployment

The password-protected demo is available at https://doc-wizard.krutikov.com.
