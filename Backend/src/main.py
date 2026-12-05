"""FastAPI endpoint for session-isolated RAG chat."""
import logging
import threading
import time
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from src import rag
from src.constants import (
    CORS_ORIGINS,
    MAX_HISTORY_MESSAGES,
    SESSION_TTL_SECONDS,
)

logger = logging.getLogger(__name__)
app = FastAPI(title="DocWizard API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: UUID | None = None


class ResetRequest(BaseModel):
    session_id: UUID | None = None


@dataclass
class ChatSession:
    history: list[str] = field(default_factory=list)
    last_seen: float = field(default_factory=time.monotonic)
    lock: threading.Lock = field(default_factory=threading.Lock)


_sessions: dict[str, ChatSession] = {}
_sessions_lock = threading.Lock()


def _get_session(requested_id: UUID | None) -> tuple[str, ChatSession]:
    now = time.monotonic()
    with _sessions_lock:
        for key, value in list(_sessions.items()):
            if now - value.last_seen > SESSION_TTL_SECONDS:
                del _sessions[key]
        session_id = str(requested_id) if requested_id else None
        if not session_id or session_id not in _sessions:
            session_id = str(uuid4())
            _sessions[session_id] = ChatSession()
        session = _sessions[session_id]
        session.last_seen = now
        return session_id, session


@app.get("/")
def health():
    return {"status": "ok"}


@app.post("/reset-session")
def reset_session(data: ResetRequest):
    if data.session_id is not None:
        with _sessions_lock:
            _sessions.pop(str(data.session_id), None)
    return {"ok": True}


@app.post("/response")
def create_response(data: ChatRequest):
    user_message = data.message.strip()
    if not user_message:
        raise HTTPException(status_code=422, detail="Message cannot be empty")

    session_id, session = _get_session(data.session_id)
    with session.lock:
        # A whole user/assistant turn is handled atomically per session.
        history = session.history + ["User: " + user_message]
        try:
            answer = rag.get_response(history)
        except (FileNotFoundError, ValueError) as exc:
            logger.exception("Invalid RAG index")
            raise HTTPException(status_code=500, detail="Knowledge index unavailable") from exc
        except rag.RAGServiceError as exc:
            logger.exception("Ollama request failed")
            raise HTTPException(status_code=503, detail="Local language model unavailable") from exc
        session.history = (history + ["Assistant: " + answer])[-MAX_HISTORY_MESSAGES:]
        session.last_seen = time.monotonic()

    return {"session_id": session_id, "answer": answer}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=5001)
