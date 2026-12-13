# Document ingestion

The default knowledge base contains five original NIST publications in [corpus/](corpus/README.md). Docker bundles the PDFs and generates embeddings on the first startup. The next startup reuses the index if the corpus, chunking version and embedding model are unchanged.

Each chunk stays within one PDF page and records a stable chunk ID, document ID, title, year, official URL, one-based PDF page number and SHA-256 of the source PDF. Chunks contain up to 1000 characters with up to 120 characters of overlap. Embedding requests are batched.

## Replace or append documents

From the repository root:

```bash
mkdir -p documents
docker compose stop backend
docker compose run --rm ingest /inputs/example.pdf
docker compose up -d backend frontend
```

To append, use `docker compose run --rm ingest --append /inputs/another-book.pdf` instead. Copy your PDFs into `documents/` first.

The index (`index-v2.json`) is an atomic JSON artifact in the shared knowledge volume. The backend reloads the index on restart. Custom v2 indexes are preserved by bootstrap. Changing the embedding model requires re-embedding custom documents. Legacy demo files are retained for image rollback, but are not used by v2; reimport custom legacy PDFs if needed.

Only text-based PDFs are supported; scanned pages may require OCR. PDF text extraction is imperfect for complex tables. Initial embedding may take several minutes on CPU; inspect `docker compose logs -f knowledge-init`. 
