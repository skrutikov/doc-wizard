"""FastAPI endpoint for session-isolated RAG chat."""
import json
import logging
import threading
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from anyio import CancelScope
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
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
            if not value.lock.locked() and now - value.last_seen > SESSION_TTL_SECONDS:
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
    if not session.lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="A response is already running for this session")
    try:
        # A whole user/assistant turn is handled atomically per session.
        history = session.history + ["User: " + user_message]
        try:
            answer, sources = rag.get_response(history)
        except (FileNotFoundError, ValueError) as exc:
            logger.exception("Invalid RAG index")
            raise HTTPException(status_code=500, detail="Knowledge index unavailable") from exc
        except rag.RAGServiceError as exc:
            logger.exception("Ollama request failed")
            raise HTTPException(status_code=503, detail="Local language model unavailable") from exc
        session.history = (history + ["Assistant: " + answer])[-MAX_HISTORY_MESSAGES:]
    finally:
        session.last_seen = time.monotonic()
        session.lock.release()

    return {"session_id": session_id, "answer": answer, "sources": sources}


def sse(kind: str, **fields) -> str:
    """One JSON envelope per SSE data frame, including multiline text safely."""
    return "data: " + json.dumps({"type": kind, **fields}, ensure_ascii=False) + "\n\n"


class ChatStreamingResponse(StreamingResponse):
    """Close the generator even when the network send fails or is cancelled."""

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            with CancelScope(shield=True):
                await self.body_iterator.aclose()


async def stream_turn(session_id: str, session: ChatSession, message: str) -> AsyncIterator[str]:
    # Never block the event loop or tie up threadpool workers waiting for a turn.
    if not session.lock.acquire(blocking=False):
        yield sse("error", message="A response is already running for this session")
        return
    try:
        yield sse("session", session_id=session_id)
        history = session.history + ["User: " + message]
        chunks = []
        sources = []
        async with aclosing(rag.stream_response(history)) as stream:
            async for delta in stream:
                if isinstance(delta, rag.RetrievedSources):
                    sources = delta.sources
                else:
                    chunks.append(delta)
                    yield sse("delta", text=delta)
        answer = "".join(chunks)
        if not answer.strip():
            raise rag.RAGServiceError("LLM returned an empty response")
        # A cancelled or failed turn must not add partial text to history.
        session.history = (history + ["Assistant: " + answer])[-MAX_HISTORY_MESSAGES:]
        terminal = sse("done", sources=sources)
    except (FileNotFoundError, ValueError):
        logger.exception("Invalid RAG index")
        terminal = sse("error", message="Knowledge index unavailable")
    except rag.RAGServiceError:
        logger.exception("Ollama request failed")
        terminal = sse("error", message="Local language model unavailable")
    except Exception:
        logger.exception("Unexpected streaming error")
        terminal = sse("error", message="The document service is unavailable")
    finally:
        session.last_seen = time.monotonic()
        session.lock.release()
    # The next turn can start as soon as the client receives this terminal event.
    yield terminal


@app.post("/response/stream")
async def create_streaming_response(data: ChatRequest):
    message = data.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Message cannot be empty")
    session_id, session = _get_session(data.session_id)
    return ChatStreamingResponse(
        stream_turn(session_id, session, message),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=5001)
