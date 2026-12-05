"""Seed an index for clean Docker checkouts, with or without Git LFS.

If vectors are absent or an LFS pointer, embed the bundled vault using the
Compose-managed Ollama service. Never replace a complete user-generated index.
"""
import logging
import os
import pickle
from pathlib import Path

import ollama

logger = logging.getLogger(__name__)


def is_lfs_pointer(path: Path) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as handle:
        return handle.read(80).startswith(b"version https://git-lfs.github.com/spec/v1")


def bootstrap_index(destination: Path, bundled: Path, client=None) -> str:
    destination.mkdir(parents=True, exist_ok=True)
    text_path = destination / "vault.txt"
    vector_path = destination / "embeddings.emb"

    if text_path.is_file() and vector_path.is_file() and not is_lfs_pointer(vector_path):
        logger.info("Using existing knowledge index; no changes made.")
        return "existing"

    if vector_path.exists() and not text_path.exists():
        raise RuntimeError("Knowledge volume contains embeddings without a vault.txt.")

    source_text = text_path if text_path.is_file() else bundled / "vault.txt"
    if not source_text.is_file():
        raise RuntimeError("No demo vault.txt available to build the index.")
    content = source_text.read_text(encoding="utf-8")
    chunks = [line.strip() for line in content.splitlines() if line.strip()]
    if not chunks:
        raise RuntimeError("Knowledge vault is empty.")

    bundled_vectors = bundled / "embeddings.emb"
    # Fast path for developers/CI who already have the LFS object downloaded.
    if (not text_path.exists() and not vector_path.exists()
            and bundled_vectors.is_file() and not is_lfs_pointer(bundled_vectors)):
        logger.info("Seeding existing index from bundled trusted demo files.")
        tmp_text = text_path.with_suffix(".txt.tmp")
        tmp_vec = vector_path.with_suffix(".emb.tmp")
        try:
            tmp_text.write_text(content, encoding="utf-8")
            tmp_vec.write_bytes(bundled_vectors.read_bytes())
            tmp_text.replace(text_path)
            tmp_vec.replace(vector_path)
        finally:
            tmp_text.unlink(missing_ok=True)
            tmp_vec.unlink(missing_ok=True)
        return "bundled"

    logger.info("No usable demo vectors found; generating %d embeddings via Ollama.", len(chunks))
    if client is None:
        client = ollama.Client(host=os.getenv("OLLAMA_API_SERVER_URL", "http://ollama:11434"))
    model = os.getenv("EMBEDDING_MODEL", "embeddinggemma")
    vectors = []
    for n, chunk in enumerate(chunks, 1):
        logger.info("Generating embedding %d/%d", n, len(chunks))
        vectors.append(client.embed(model=model, input=chunk)["embeddings"][0])
    tmp_text = text_path.with_suffix(".txt.tmp")
    tmp_vec = vector_path.with_suffix(".emb.tmp")
    try:
        tmp_text.write_text(content, encoding="utf-8")
        with tmp_vec.open("wb") as output:
            pickle.dump(vectors, output)
        tmp_text.replace(text_path)
        tmp_vec.replace(vector_path)
    finally:
        tmp_text.unlink(missing_ok=True)
        tmp_vec.unlink(missing_ok=True)
    logger.info("Knowledge index ready.")
    return "generated"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    bootstrap_index(
        Path(os.getenv("KNOWLEDGE_BASE_DIR", "/data/knowledge")),
        Path("/app/seed"),
    )
