"""Page-aware PDF ingestion and atomic versioned vector index."""
import argparse
import hashlib
import json
import logging
import math
import os
import re
import tempfile
from pathlib import Path

import ollama
from PyPDF2 import PdfReader

ROOT_DIR = Path(__file__).resolve().parent.parent
KNOWLEDGE_BASE_DIR = Path(os.getenv("KNOWLEDGE_BASE_DIR", str(ROOT_DIR / "backend")))
OLLAMA_API_SERVER_URL = os.getenv("OLLAMA_API_SERVER_URL", "http://localhost:11434")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "embeddinggemma")
INDEX_NAME = "index-v2.json"
SCHEMA_VERSION = 2
CHUNK_VERSION = "page-1000-overlap120-v1"
BATCH_SIZE = 16
logger = logging.getLogger(__name__)


def chunk_text(text: str, max_chunk_size: int = 1000) -> list[str]:
    """Split on sentences, with a word-based fallback for long sentences."""
    if max_chunk_size < 10:
        raise ValueError("max_chunk_size must be at least 10")
    text = re.sub(r"\s+", " ", text).strip()
    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        for word in sentence.split():
            # Prevent even exceptionally long words from exceeding the bound.
            pieces = [
                word[i : i + max_chunk_size] for i in range(0, len(word), max_chunk_size)
            ]
            for piece in pieces:
                candidate = (current + " " + piece).strip()
                if current and len(candidate) > max_chunk_size:
                    chunks.append(current)
                    current = piece
                else:
                    current = candidate
    if current:
        chunks.append(current)
    return chunks



def page_chunks(text: str) -> list[str]:
    """Bound chunks to 1000 characters, with up to 120 characters of overlap."""
    base = chunk_text(text, max_chunk_size=880)
    result = []
    for i, current in enumerate(base):
        prefix = ""
        if i:
            tail = base[i - 1][-119:]
            # Avoid beginning with a partial word.
            prefix = tail if len(base[i - 1]) <= 119 else tail.partition(" ")[2]
        result.append((prefix + " " + current).strip())
    return result


def extract_chunks(pdf_path: Path, document: dict | None = None) -> list[dict]:
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    document = document or {
        "id": "local-" + digest[:16], "title": pdf_path.stem, "year": None, "url": None
    }
    if document.get("sha256") and document["sha256"] != digest:
        raise ValueError(f"PDF checksum mismatch: {pdf_path.name}")
    reader = PdfReader(str(pdf_path))
    records = []
    for page_number, page in enumerate(reader.pages, 1):
        for number, text in enumerate(page_chunks(page.extract_text() or ""), 1):
            records.append({
                "chunk_id": f"{document['id']}-{digest[:12]}-p{page_number}-c{number}",
                "document_id": document["id"],
                "title": document["title"],
                "year": document.get("year"),
                "url": document.get("url"),
                "page": page_number,
                "sha256": digest,
                "text": text,
            })
    if not records:
        raise ValueError(f"No extractable text: {pdf_path.name}")
    logger.info("Extracted %d chunks from %s (%d PDF pages)", len(records), pdf_path.name, len(reader.pages))
    return records


def write_index(destination: Path, chunks: list[dict], *, model: str, corpus_id: str, kind: str, client=None) -> int:
    if not chunks or len({c["chunk_id"] for c in chunks}) != len(chunks):
        raise ValueError("Index requires nonempty, unique chunks")
    client = client or ollama.Client(host=OLLAMA_API_SERVER_URL)
    embeddings = []
    # Batch requests, but never silently truncate an overlong input.
    for offset in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[offset:offset + BATCH_SIZE]
        vectors = client.embed(model=model, input=[c["text"] for c in batch], truncate=False)["embeddings"]
        if len(vectors) != len(batch):
            raise ValueError("Embedding count differs from chunk count")
        embeddings.extend(vectors)
        logger.info("Embedded %d/%d chunks", len(embeddings), len(chunks))
    dimension = len(embeddings[0])
    if not dimension or any(len(v) != dimension or not all(math.isfinite(x) for x in v) for v in embeddings):
        raise ValueError("Invalid embedding dimensions or values")
    payload = {"version": SCHEMA_VERSION, "chunk_version": CHUNK_VERSION, "embedding_model": model,
               "kind": kind, "corpus_id": corpus_id, "chunks": chunks, "embeddings": embeddings}
    destination.mkdir(parents=True, exist_ok=True)
    # One atomic replace publishes text, metadata and embeddings together.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination, delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(payload, handle, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        # In Docker the backend uses the same trusted knowledge volume.
        temp.chmod(0o644)
        temp.replace(destination / INDEX_NAME)
    finally:
        temp.unlink(missing_ok=True)
    return len(chunks)


def build_index(pdf_paths: list[Path], append: bool = False) -> int:
    if not pdf_paths:
        raise ValueError("Supply at least one PDF")
    target = KNOWLEDGE_BASE_DIR / INDEX_NAME
    chunks = []
    if append and target.exists():
        existing = json.loads(target.read_text(encoding="utf-8"))
        if existing["version"] != SCHEMA_VERSION:
            raise ValueError("Unsupported index version")
        chunks = existing["chunks"]
    elif append and (KNOWLEDGE_BASE_DIR / "vault.txt").exists():
        raise ValueError("Reimport legacy PDFs before appending to the v2 index")
    for path in pdf_paths:
        if not path.is_file():
            raise FileNotFoundError(path)
        chunks.extend(extract_chunks(path))
    unique = list({c["chunk_id"]: c for c in chunks}.values())
    corpus_id = hashlib.sha256(json.dumps(unique, sort_keys=True).encode()).hexdigest()
    return write_index(KNOWLEDGE_BASE_DIR, unique, model=EMBEDDING_MODEL, corpus_id=corpus_id, kind="custom")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdfs", type=Path, nargs="+")
    parser.add_argument("--append", action="store_true", help="Keep existing v2 chunks")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    print("Indexed", build_index(args.pdfs, append=args.append), "chunks")
