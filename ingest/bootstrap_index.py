"""Build the bundled NIST index once per corpus/model/chunking version."""
import hashlib
import json
import logging
import os
from pathlib import Path

from ingest.ingest import CHUNK_VERSION, INDEX_NAME, SCHEMA_VERSION, extract_chunks, write_index

logger = logging.getLogger(__name__)
CORPUS = Path(__file__).resolve().parent / "corpus"


def bootstrap_index(destination: Path, bundled: Path = CORPUS, client=None) -> str:
    model = os.getenv("EMBEDDING_MODEL", "embeddinggemma")
    manifest = json.loads((bundled / "manifest.json").read_text(encoding="utf-8"))
    corpus_id = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    target = destination / INDEX_NAME
    if target.exists():
        existing = json.loads(target.read_text(encoding="utf-8"))
        if existing.get("kind") == "custom":
            if existing.get("version") != SCHEMA_VERSION or existing.get("embedding_model") != model:
                raise ValueError("Rebuild custom index for the new model/schema")
            logger.info("Preserving existing custom v2 index")
            return "existing"
        if (existing.get("version"), existing.get("chunk_version"), existing.get("embedding_model"),
            existing.get("corpus_id")) == (SCHEMA_VERSION, CHUNK_VERSION, model, corpus_id):
            logger.info("Using existing NIST index %s", corpus_id[:12])
            return "existing"
    chunks = []
    for doc in manifest:
        if not doc.get("sha256"):
            raise ValueError(f"Missing corpus checksum: {doc['id']}")
        chunks.extend(extract_chunks(bundled / doc["file"], doc))
    write_index(destination, chunks, model=model, corpus_id=corpus_id, kind="nist", client=client)
    logger.info("NIST corpus ready: %d chunks; corpus=%s", len(chunks), corpus_id[:12])
    return "generated"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    bootstrap_index(Path(os.getenv("KNOWLEDGE_BASE_DIR", "/data/knowledge")))
