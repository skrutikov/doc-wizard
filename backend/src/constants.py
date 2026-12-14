"""Configuration shared by offline indexing and online inference."""
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
OLLAMA_API_SERVER_URL = os.getenv("OLLAMA_API_SERVER_URL", "http://localhost:11434")
CHAT_MODEL = os.getenv("CHAT_MODEL", "gemma3:4b")
AGENT_MODEL = os.getenv("AGENT_MODEL") or CHAT_MODEL
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "embeddinggemma")
MIN_SIMILARITY = float(os.getenv("MIN_SIMILARITY", "0.30"))
TOP_K = int(os.getenv("TOP_K", "3"))
RAG_MODE = os.getenv("RAG_MODE", "classic")
if RAG_MODE not in ("classic", "agentic"):
    raise ValueError("RAG_MODE must be classic or agentic")
RETRIEVAL_STRATEGY = os.getenv("RETRIEVAL_STRATEGY", "dense")
if RETRIEVAL_STRATEGY not in ("dense", "hybrid"):
    raise ValueError("RETRIEVAL_STRATEGY must be dense or hybrid")
# V1: retain up to three vector hits and add their immediate neighbours.
NEIGHBOR_WINDOW = 1
MAX_CONTEXT_CHUNKS = 6

# Keep these paths identical for indexing and inference. In Docker the
# two containers share a volume; local development defaults to backend/.
KNOWLEDGE_BASE_DIR = Path(os.getenv("KNOWLEDGE_BASE_DIR", str(BACKEND_DIR)))
INDEX_FILE_PATH = KNOWLEDGE_BASE_DIR / "index-v2.json"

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
