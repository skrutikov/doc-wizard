# Document ingestion

A one-shot indexing command for text-based PDFs. It extracts text with PyPDF2, creates chunks of up to 1,000 characters and generates embeddings with EmbeddingGemma.

## Replace the knowledge base

From the repository root:

```bash
mkdir -p documents
# Copy your PDF into documents/
docker compose stop backend
docker compose run --rm ingest /inputs/example.pdf
docker compose up -d backend frontend
```

## Append documents

```bash
docker compose stop backend
docker compose run --rm ingest --append /inputs/another-book.pdf
docker compose up -d backend frontend
```

The index (`vault.txt` and `embeddings.emb`) is stored in the shared `knowledge-data` Docker volume. Appending rebuilds all embeddings, and changing the embedding model requires rebuilding the index. The backend reloads the index after restart.

Only text-based PDFs are supported; scanned documents requiring OCR are not supported. The index uses Python pickle serialization and is intended for trusted local data.
