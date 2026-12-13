import asyncio
import json
import pytest
import torch
from src import rag


def chunk(name, page=1):
    return {"chunk_id": name, "document_id": "doc", "title": "Document", "page": page,
            "year": 2024, "url": "https://nvlpubs.nist.gov/doc.pdf", "sha256": "a"*64, "text": name}


class FakeOllama:
    def embed(self, model, input):
        return {"embeddings": [[1.0, 0.0]]}


def test_similarity_threshold(monkeypatch):
    monkeypatch.setattr(rag, "ollama_client", FakeOllama())
    result = rag.retrieve_chunks(["User: test"], [chunk("relevant"), chunk("irrelevant")], torch.tensor([[1.0,0.0],[0.0,1.0]]), top_k=2, min_similarity=0.2)
    assert len(result) == 1
    assert result[0]["text"] == "relevant"
    assert result[0]["score"] == 1.0
    assert result[0]["citation"] == "S1"


def test_original_query_kept_when_rewritten(monkeypatch):
    queries = []
    class Fake:
        def embed(self, model, input):
            queries.append(input)
            return {"embeddings": [[1.0, 0.0] if input == "What about it?" else [0.0, 1.0]]}
    monkeypatch.setattr(rag, "ollama_client", Fake())
    monkeypatch.setattr(rag, "rewrite_query", lambda h: "cloud backup")
    result = rag.retrieve_chunks(["User: backups", "Assistant: answer", "User: What about it?"],
        [chunk("original"), chunk("rewritten")], torch.eye(2), top_k=2)
    assert queries == ["What about it?", "cloud backup"]
    assert {c["text"] for c in result} == {"original", "rewritten"}


def test_topic_switch_skips_rewrite(monkeypatch):
    class NoChat:
        def chat(self, **kwargs):
            raise AssertionError("Standalone question should not invoke rewrite")
    monkeypatch.setattr(rag, "ollama_client", NoChat())
    history = ["User: Compare availability", "Assistant: answer", "User: Explain RAG using a numbered list."]
    assert not rag.needs_rewrite(history[-1])
    assert rag.rewrite_query(history) == "Explain RAG using a numbered list."
    assert rag.needs_rewrite("What about its limitations?")


def test_index_mismatch(tmp_path, monkeypatch):
    path = tmp_path / "index-v2.json"
    path.write_text(json.dumps({"version": 2, "embedding_model": rag.EMBEDDING_MODEL,
        "chunks": [chunk("one"), chunk("two")], "embeddings": [[1.0,0.0]]}))
    monkeypatch.setattr(rag, "INDEX_FILE_PATH", path)
    rag.load_index.cache_clear()
    try:
        with pytest.raises(ValueError, match="out of sync"):
            rag.load_index()
    finally:
        rag.load_index.cache_clear()


def test_prompt_sources_match_retrieved_chunks(monkeypatch):
    monkeypatch.setattr(rag, "load_index", lambda: ([chunk("one", 4)], torch.tensor([[1.,0.]])))
    monkeypatch.setattr(rag, "ollama_client", FakeOllama())
    prepared = rag.build_messages(["User: question"])
    assert "[S1] Document (PDF page 4)" in prepared.messages[1]["content"]
    assert prepared.sources[0]["page"] == 4
    assert prepared.sources[0]["score"] == 1.0
    assert "text" not in prepared.sources[0]


def test_empty_retrieval_refuses_without_model(monkeypatch):
    monkeypatch.setattr(rag, "build_messages", lambda history: rag.PreparedPrompt([], []))
    assert rag.get_response(["User: question"]) == (rag.NO_EVIDENCE, [])


@pytest.mark.parametrize("final_record,expected_error", [(True, None), (False, "before completion")])
def test_ollama_stream_requires_completion(monkeypatch, final_record, expected_error):
    sources = [{"citation": "S1", "page": 2}]
    monkeypatch.setattr(rag, "build_messages", lambda history: rag.PreparedPrompt(
        [{"role": "user", "content": "Question"}], sources))
    closed = []

    class FakeAsyncOllama:
        async def chat(self, **kwargs):
            assert kwargs["stream"] is True
            assert kwargs["messages"][0]["content"] == "Question"
            async def parts():
                try:
                    yield {"message": {"content": "Hello "}, "done": False}
                    yield {"message": {"content": "world"}, "done": False}
                    if final_record:
                        yield {"message": {"content": ""}, "done": True}
                finally:
                    closed.append(True)
            return parts()

    monkeypatch.setattr(rag, "async_ollama_client", FakeAsyncOllama())

    async def collect():
        return [part async for part in rag.stream_response(["User: Question"])]

    if expected_error:
        with pytest.raises(rag.RAGServiceError, match=expected_error):
            asyncio.run(collect())
    else:
        assert asyncio.run(collect()) == ["Hello ", "world", rag.RetrievedSources(sources)]
    assert closed == [True]
