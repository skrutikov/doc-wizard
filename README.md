# DocWizard

Text-only document question answering, derived from ELI. This branch is a local development prototype, not a public production service.

Run `./start.sh` (or `./start.sh --cpu`) with Docker Compose v2. Visit http://localhost:8081. The default Gemma 3 4B and EmbeddingGemma models are pulled on first launch. The DocWizard Compose project uses separate volumes from ELI.

The bundled knowledge base contains synthetic demonstration text. To replace it with your own trusted PDFs, place them in documents/ and run:

```sh
docker compose stop backend
docker compose run --rm ingest /inputs/example.pdf
docker compose up -d backend frontend
```

The index is loaded on backend startup/first query. Changing the embedding model requires rebuilding the index. Do not load untrusted pickle files. No user uploads, citations, authentication or public deployment yet. Sessions are held in memory.

## Infrastructure

See [VPS provisioning](infra/ansible/README.md) for the initial Ubuntu server setup. No production deployment is enabled yet.
