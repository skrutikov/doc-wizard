import asyncio
import json
import pytest
from fastapi.testclient import TestClient
from src import main

@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    main._sessions.clear()
    monkeypatch.setattr(main.rag, "get_response", lambda history: ("Reply", []))
    yield
    main._sessions.clear()

def test_sessions():
    client = TestClient(main.app)
    one = client.post("/response", json={"message": "hello"}).json()
    two = client.post("/response", json={"message": "hi"}).json()
    assert one["session_id"] != two["session_id"]
    continued = client.post("/response", json={"message": "again", "session_id": one["session_id"]}).json()
    assert continued["session_id"] == one["session_id"]
    assert len(main._sessions[one["session_id"]].history) == 4
    assert len(main._sessions[two["session_id"]].history) == 2
    client.post("/reset-session", json={"session_id": one["session_id"]})
    assert one["session_id"] not in main._sessions
    assert two["session_id"] in main._sessions

def test_empty_message():
    assert TestClient(main.app).post("/response", json={"message": "  "}).status_code == 422

def test_response_contract():
    response = TestClient(main.app).post("/response", json={"message": "Hello"})
    assert response.status_code == 200
    assert set(response.json()) == {"session_id", "answer", "sources"}
    assert response.json()["answer"] == "Reply"

def test_model_failure(monkeypatch):
    def fail(history):
        raise main.rag.RAGServiceError("unavailable")
    monkeypatch.setattr(main.rag, "get_response", fail)
    assert TestClient(main.app).post("/response", json={"message": "Hello"}).status_code == 503

def events(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-accel-buffering"] == "no"
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_streaming_history_and_session_reuse(monkeypatch):
    histories = []

    async def stream(history):
        histories.append(history)
        yield "Hello "
        yield "world!\n**Grüße**"

    monkeypatch.setattr(main.rag, "stream_response", stream)
    client = TestClient(main.app)
    first = events(client.post("/response/stream", json={"message": "Hello"}))
    assert [event["type"] for event in first] == ["session", "delta", "delta", "done"]
    session_id = first[0]["session_id"]
    assert first[2]["text"] == "world!\n**Grüße**"
    assert main._sessions[session_id].history == ["User: Hello", "Assistant: Hello world!\n**Grüße**"]
    second = events(client.post("/response/stream", json={"message": "Again", "session_id": session_id}))
    assert second[0]["session_id"] == session_id
    assert histories[1] == ["User: Hello", "Assistant: Hello world!\n**Grüße**", "User: Again"]
    assert len(main._sessions[session_id].history) == 4


def test_stream_failure_does_not_commit_history(monkeypatch):
    async def stream(history):
        yield "Partial answer"
        raise main.rag.RAGServiceError("model stopped")

    monkeypatch.setattr(main.rag, "stream_response", stream)
    result = events(TestClient(main.app).post("/response/stream", json={"message": "Hello"}))
    assert [event["type"] for event in result] == ["session", "delta", "error"]
    session = main._sessions[result[0]["session_id"]]
    assert session.history == []
    assert not session.lock.locked()
    assert result[-1]["message"] == "Local language model unavailable"


def test_stream_close_releases_lock_and_discards_partial_answer(monkeypatch):
    closed = []

    async def stream(history):
        try:
            yield "Partial"
            yield "Never consumed"
        finally:
            closed.append(True)

    monkeypatch.setattr(main.rag, "stream_response", stream)

    async def scenario():
        session_id, session = main._get_session(None)
        turn = main.stream_turn(session_id, session, "Hello")
        await anext(turn)
        await anext(turn)
        assert session.lock.locked()
        await turn.aclose()
        assert session.history == []
        assert not session.lock.locked()

    asyncio.run(scenario())
    assert closed == [True]


def test_stream_rejects_empty_message():
    assert TestClient(main.app).post("/response/stream", json={"message": "  "}).status_code == 422


def test_busy_session_rejects_overlapping_turn():
    from uuid import UUID
    session_id, session = main._get_session(None)
    session.lock.acquire()
    try:
        client = TestClient(main.app)
        body = {"message": "Hello", "session_id": str(UUID(session_id))}
        result = events(client.post("/response/stream", json=body))
        assert result == [{"type": "error", "message": "A response is already running for this session"}]
        assert client.post("/response", json=body).status_code == 409
        assert session.history == []
    finally:
        session.lock.release()

def test_terminal_event_is_sent_after_session_lock_is_released(monkeypatch):
    async def stream(history):
        yield "Complete answer"

    monkeypatch.setattr(main.rag, "stream_response", stream)

    async def scenario():
        session_id, session = main._get_session(None)
        turn = main.stream_turn(session_id, session, "Hello")
        try:
            assert json.loads((await anext(turn))[6:])["type"] == "session"
            assert json.loads((await anext(turn))[6:])["type"] == "delta"
            assert json.loads((await anext(turn))[6:])["type"] == "done"
            assert not session.lock.locked()
            assert session.history == ["User: Hello", "Assistant: Complete answer"]
        finally:
            await turn.aclose()

    asyncio.run(scenario())

def test_sources_are_sent_only_on_completed_stream(monkeypatch):
    source = {"citation": "S1", "title": "Cloud Computing", "page": 5, "score": 0.81}
    async def stream(history):
        yield "Cloud computing [S1]."
        yield main.rag.RetrievedSources([source])
    monkeypatch.setattr(main.rag, "stream_response", stream)
    result = events(TestClient(main.app).post("/response/stream", json={"message": "Cloud?"}))
    assert result[-1] == {"type": "done", "sources": [source]}
    assert result[1] == {"type": "delta", "text": "Cloud computing [S1]."}
