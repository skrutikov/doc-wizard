# Offline ingestion service

The `Ingest/` package owns PDF reading, text chunking and EmbeddingGemma indexing.
It is a **one-shot command**, not a long-running HTTP service.

From the repository root:

```bash
mkdir -p documents
# Copy your PDFs to documents/
docker compose run --rm ingest /inputs/my-book.pdf
# To append to the existing knowledge base:
docker compose run --rm ingest --append /inputs/another-book.pdf
```

**Important:** Indexing calls the internal `ollama` Docker service;
`ollama-init` downloads `embeddinggemma` automatically. It writes `vault.txt` and `embeddings.emb` into the shared
`knowledge-data` Docker volume. When indexing completes, restart the
backend to refresh its cached vectors:

```bash
docker compose restart backend
```

Without Docker, install dependencies from `Ingest/requirements.txt`, then run
`python -m Ingest.ingest path/to/book.pdf` from the repository root. This
defaults to the original `Backend/` index files unless
`KNOWLEDGE_BASE_DIR` is set.

The original extraction/chunking logic is intentionally unchanged. It uses
PyPDF2, a 1,000-character bound and no overlap. Scanned PDFs require OCR,
which is not currently implemented.

`--append` appends extracted chunks and rebuilds all vectors; `--append`
is **not** an incremental embedding cache. Avoid concurrent indexing and
backend queries. Files use trusted Python pickle serialization: do not load
untrusted indexes.

On a new clone, the `knowledge-init` container generates demo embeddings
from `Backend/vault.txt` if Git LFS files are pointers or missing. This keeps
the first run free of host Git LFS dependencies.
