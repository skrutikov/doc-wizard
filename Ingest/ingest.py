"""Build/rebuild the local text and vector index from PDF files."""
import argparse
import logging
import os
import pickle
import re
from pathlib import Path

import ollama
from PyPDF2 import PdfReader

# The ingestion tool is intentionally independent of FastAPI/PyTorch.
ROOT_DIR = Path(__file__).resolve().parent.parent
KNOWLEDGE_BASE_DIR = Path(os.getenv("KNOWLEDGE_BASE_DIR", str(ROOT_DIR / "Backend")))
KNOWLEDGE_BASE_FILE_PATH = KNOWLEDGE_BASE_DIR / "vault.txt"
KNOWLEDGE_BASE_EMBEDDINGS_FILE_PATH = KNOWLEDGE_BASE_DIR / "embeddings.emb"
OLLAMA_API_SERVER_URL = os.getenv("OLLAMA_API_SERVER_URL", "http://localhost:11434")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "embeddinggemma")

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


def extract_chunks(pdf_path: Path) -> list[str]:
    reader = PdfReader(str(pdf_path))
    text = " ".join(page.extract_text() or "" for page in reader.pages)
    return chunk_text(text)


def build_index(pdf_paths: list[Path], append: bool = False) -> int:
    if not pdf_paths:
        raise ValueError("Supply at least one PDF")
    chunks: list[str] = []
    if append and KNOWLEDGE_BASE_FILE_PATH.exists():
        chunks = [
            line.strip()
            for line in KNOWLEDGE_BASE_FILE_PATH.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    for path in pdf_paths:
        if not path.is_file():
            raise FileNotFoundError(path)
        chunks.extend(extract_chunks(path))
    if not chunks:
        raise ValueError("No extractable text found in the PDFs")

    client = ollama.Client(host=OLLAMA_API_SERVER_URL)
    # Generate all vectors BEFORE writing either file: failed embedding calls
    # must not leave new text and old vectors out of sync.
    embeddings = []
    for index, chunk in enumerate(chunks, 1):
        logger.info("Embedding %s/%s", index, len(chunks))
        embeddings.append(client.embed(model=EMBEDDING_MODEL, input=chunk)["embeddings"][0])

    text_path = KNOWLEDGE_BASE_FILE_PATH
    embeddings_path = KNOWLEDGE_BASE_EMBEDDINGS_FILE_PATH
    text_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_text = text_path.with_name(text_path.name + ".tmp")
    tmp_embeddings = embeddings_path.with_name(embeddings_path.name + ".tmp")
    try:
        tmp_text.write_text("\n".join(chunks) + "\n", encoding="utf-8")
        with tmp_embeddings.open("wb") as handle:
            pickle.dump(embeddings, handle)
        # Both files are updated together from completed artifacts. Stop the
        # API during indexing (or restart it afterward to clear its cache).
        tmp_text.replace(text_path)
        tmp_embeddings.replace(embeddings_path)
    finally:
        tmp_text.unlink(missing_ok=True)
        tmp_embeddings.unlink(missing_ok=True)
    return len(chunks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdfs", type=Path, nargs="+")
    parser.add_argument("--append", action="store_true", help="Keep existing chunks")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    print("Indexed", build_index(args.pdfs, append=args.append), "chunks")
