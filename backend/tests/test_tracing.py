import asyncio
from contextlib import aclosing

import pytest
import torch

from src import rag, tracing


@pytest.fixture
def collected(monkeypatch):
    records = []
    monkeypatch.setattr(tracing, "ENABLED", True)
    monkeypatch.setattr(tracing, "CONTENT", False)
    monkeypatch.setattr(tracing, "complete", lambda record, error=None: (record.finish(error), records.append(record)))
    monkeypatch.setattr(rag, "RAG_MODE", "classic")
    return records


def install_fake(monkeypatch):
    chunk = {"chunk_id": "doc-1", "document_id": "doc", "title": "Doc", "page": 1,
             "year": 2024, "url": None, "sha256": "a"*64, "text": "PRIVATE PASSAGE"}
    monkeypatch.setattr(rag, "load_index", lambda: ([chunk], torch.tensor([[1., 0.]])))
    class Sync:
        def embed(self, **kw):
            return {"embeddings": [[1., 0.]], "prompt_eval_count": 5}
        def chat(self, **kw):
            return {"message": {"content": "PRIVATE ANSWER"}, "prompt_eval_count": 20, "eval_count": 4}
    class Async:
        async def chat(self, **kw):
            async def chunks():
                yield {"message": {"content": "PRIVATE "}, "done": False}
                yield {"message": {"content": "ANSWER"}, "done": True,
                       "prompt_eval_count": 20, "eval_count": 4}
            return chunks()
    monkeypatch.setattr(rag, "ollama_client", Sync())
    monkeypatch.setattr(rag, "async_ollama_client", Async())


def test_sync_spans_and_token_counts(monkeypatch, collected):
    install_fake(monkeypatch)
    answer, sources = rag.get_response(["User: PRIVATE QUESTION"])
    assert answer == "PRIVATE ANSWER"
    root, = collected
    assert root.status == "OK"
    assert [s.name for s in root.children] == ["document retrieval", "answer generation"]
    retrieval, generation = root.children
    assert retrieval.children[0].kind == "EMBEDDING"
    assert generation.attributes["mlflow.chat.tokenUsage"] == {
        "input_tokens": 20, "output_tokens": 4, "total_tokens": 24}
    assert "PRIVATE" not in repr(root)
    assert root.outputs["sources"][0]["chunk_id"] == "doc-1"


def test_stream_threadpool_context_and_completion(monkeypatch, collected):
    install_fake(monkeypatch)
    async def run():
        events = [event async for event in rag.stream_response(["User: PRIVATE QUESTION"])]
        assert "".join(e for e in events if isinstance(e, str)) == "PRIVATE ANSWER"
        assert isinstance(events[-1], rag.RetrievedSources)
        assert tracing._active.get() is None
    asyncio.run(run())
    root, = collected
    assert root.status == "OK"
    assert [s.name for s in root.children] == ["document retrieval", "answer generation"]
    assert root.children[0].children[0].kind == "EMBEDDING"
    assert root.children[1].attributes["mlflow.chat.tokenUsage"]["total_tokens"] == 24
    assert root.attributes["docwizard.first_text_ms"] >= 0
    assert "PRIVATE" not in repr(root)


def test_close_from_another_task_finishes_trace(monkeypatch, collected):
    install_fake(monkeypatch)
    async def run():
        stream = rag.stream_response(["User: PRIVATE QUESTION"])
        assert await anext(stream) == "PRIVATE "
        await asyncio.create_task(stream.aclose())
        assert tracing._active.get() is None
    asyncio.run(run())
    root, = collected
    assert root.status == "ERROR"
    assert root.attributes["error.type"] == "GeneratorExit"
    assert root.children[-1].status == "ERROR"
    assert root.children[-1].ended
    assert "mlflow.chat.tokenUsage" not in root.children[-1].attributes


def test_content_capture_explicit(monkeypatch, collected):
    install_fake(monkeypatch)
    monkeypatch.setattr(tracing, "CONTENT", True)
    rag.get_response(["User: PRIVATE QUESTION"])
    root, = collected
    assert root.inputs["question"] == "PRIVATE QUESTION"
    assert root.outputs["answer"] == "PRIVATE ANSWER"
    assert root.children[0].outputs["passages"] == ["PRIVATE PASSAGE"]


def test_disabled_no_export(monkeypatch):
    install_fake(monkeypatch)
    monkeypatch.setattr(tracing, "ENABLED", False)
    monkeypatch.setattr(tracing, "complete", lambda *args: pytest.fail("tracing disabled"))
    assert rag.get_response(["User: question"])[0] == "PRIVATE ANSWER"


def test_model_error_redacted(monkeypatch, collected):
    install_fake(monkeypatch)
    class Bad:
        def embed(self, **kw):
            raise RuntimeError("PRIVATE exception")
    monkeypatch.setattr(rag, "ollama_client", Bad())
    with pytest.raises(rag.RAGServiceError):
        rag.get_response(["User: PRIVATE QUESTION"])
    root, = collected
    assert root.status == "ERROR"
    assert root.children[0].children[0].status == "ERROR"
    assert "PRIVATE" not in repr(root)


def test_no_evidence_has_no_generation(monkeypatch, collected):
    install_fake(monkeypatch)
    monkeypatch.setattr(rag, "load_index", lambda: ([{"chunk_id": "irrelevant"}], torch.tensor([[0., 1.]])))
    answer, sources = rag.get_response(["User: question"])
    assert answer == rag.NO_EVIDENCE
    assert sources == []
    root, = collected
    assert root.outputs["no_evidence"]
    assert [s.kind for s in root.children] == ["RETRIEVER"]
