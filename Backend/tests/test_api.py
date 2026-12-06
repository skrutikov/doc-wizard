import pytest
from fastapi.testclient import TestClient
from src import main

@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    main._sessions.clear()
    monkeypatch.setattr(main.rag, "get_response", lambda history: "Reply")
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

def test_text_only_contract():
    response = TestClient(main.app).post("/response", json={"message": "Hello"})
    assert response.status_code == 200
    assert set(response.json()) == {"session_id", "answer"}
    assert response.json()["answer"] == "Reply"

def test_model_failure(monkeypatch):
    def fail(history):
        raise main.rag.RAGServiceError("unavailable")
    monkeypatch.setattr(main.rag, "get_response", fail)
    assert TestClient(main.app).post("/response", json={"message": "Hello"}).status_code == 503
