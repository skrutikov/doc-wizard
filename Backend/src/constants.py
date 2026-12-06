"""Configuration shared by offline indexing and online inference."""
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
OLLAMA_API_SERVER_URL = os.getenv("OLLAMA_API_SERVER_URL", "http://localhost:11434")
CHAT_MODEL = os.getenv("CHAT_MODEL", "gemma3:4b")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "embeddinggemma")
MIN_SIMILARITY = float(os.getenv("MIN_SIMILARITY", "0.30"))
TOP_K = int(os.getenv("TOP_K", "3"))

# Keep these paths identical for indexing and inference. In Docker the
# two containers share a volume; local development defaults to Backend/.
KNOWLEDGE_BASE_DIR = Path(os.getenv("KNOWLEDGE_BASE_DIR", str(BACKEND_DIR)))
KNOWLEDGE_BASE_FILE_PATH = KNOWLEDGE_BASE_DIR / "vault.txt"
KNOWLEDGE_BASE_EMBEDDINGS_FILE_PATH = KNOWLEDGE_BASE_DIR / "embeddings.emb"

SESSION_TTL_SECONDS = int(os.getenv("SESSION_TTL_SECONDS", "3600"))
MAX_HISTORY_MESSAGES = int(os.getenv("MAX_HISTORY_MESSAGES", "16"))
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173",
    ).split(",")
    if origin.strip()
]
