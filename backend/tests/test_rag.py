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
    result = rag.retrieve_chunks(["User: test"], [chunk("relevant"), chunk("irrelevant")], torch.tensor([[1.0,0.0],[0.0,1.0]]), top_k=2, min_similarity=0.2, neighbor_window=0)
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


def test_neighbor_expansion_preserves_rank_and_uses_actual_scores(monkeypatch):
    monkeypatch.setattr(rag, "ollama_client", FakeOllama())
    chunks = [chunk("previous", 5), chunk("hit", 6), chunk("continuation", 6),
              chunk("another-hit", 7), chunk("another-continuation", 7)]
    vectors = torch.tensor([[0., 1.], [1., 0.], [0.1, 0.995], [0.8, 0.6], [0., 1.]])
    result = rag.retrieve_chunks(["User: test"], chunks, vectors, top_k=2,
                                 min_similarity=0.3, max_context_chunks=4)
    assert [r["chunk_id"] for r in result] == ["hit", "another-hit", "continuation", "previous"]
    assert [r["retrieval_role"] for r in result] == ["match", "match", "neighbor", "neighbor"]
    assert [r["citation"] for r in result] == ["S1", "S2", "S3", "S4"]
    assert result[2]["score"] == pytest.approx(0.1, abs=0.0001)
    assert result[3]["score"] == 0.0


def test_neighbor_expansion_never_crosses_document_or_version_boundary():
    chunks = [
        {**chunk("other-doc", 1), "document_id": "different"},
        chunk("anchor", 1),
        {**chunk("other-version", 2), "sha256": "b"*64},
        chunk("same-doc-but-not-adjacent", 3),
    ]
    assert rag.expand_neighbors(chunks, [1], window=2) == [1]


def test_neighbor_expansion_never_jumps_a_missing_page():
    assert rag.expand_neighbors([chunk("anchor", 1), chunk("distant", 3)], [0]) == [0]


def test_neighbor_expansion_deduplicates_and_keeps_all_seeds():
    chunks = [chunk(str(i)) for i in range(7)]
    assert rag.expand_neighbors(chunks, [2, 4], max_context_chunks=5) == [2, 4, 3, 1, 5]
    assert rag.expand_neighbors(chunks, [2, 4], max_context_chunks=1) == [2, 4]
    assert rag.expand_neighbors(chunks, [2, 4], window=0) == [2, 4]


def test_no_accepted_seed_means_no_expansion(monkeypatch):
    monkeypatch.setattr(rag, "ollama_client", FakeOllama())
    assert rag.retrieve_chunks(["User: out of scope"], [chunk("one"), chunk("two")],
                               torch.tensor([[0., 1.], [0., 1.]])) == []


def test_expanded_prompt_matches_citation_records(monkeypatch):
    chunks = [chunk("answer start", 6), chunk("answer continuation", 6)]
    monkeypatch.setattr(rag, "load_index", lambda: (chunks, torch.tensor([[1., 0.], [0., 1.]])))
    monkeypatch.setattr(rag, "ollama_client", FakeOllama())
    prompt = rag.build_messages(["User: question"])
    assert "[S1] Document (PDF page 6)\nanswer start" in prompt.messages[1]["content"]
    assert "[S2] Document (PDF page 6)\nanswer continuation" in prompt.messages[1]["content"]
    assert [s["retrieval_role"] for s in prompt.sources] == ["match", "neighbor"]
    assert prompt.sources[1]["score"] == 0.0


def test_resolved_question_shared_by_retrieval_and_generation(monkeypatch):
    queries = []
    calls = []
    history = ["User: Compare apples, pears and oranges.",
               "Assistant: Apples, pears and oranges are fruit.",
               "User: What about the latter?"]

    class Fake:
        def chat(self, **kwargs):
            calls.append(kwargs)
            assert kwargs["messages"][0]["role"] == "system"
            assert json.loads(kwargs["messages"][1]["content"])["latest_question"] == "What about the latter?"
            return {"message": {"content": "What about oranges?"}}

        def embed(self, model, input):
            queries.append(input)
            return {"embeddings": [[1., 0.]]}

    monkeypatch.setattr(rag, "ollama_client", Fake())
    monkeypatch.setattr(rag, "load_index", lambda: ([chunk("evidence")], torch.tensor([[1., 0.]])))
    prepared = rag.build_messages(history)
    assert len(calls) == 1
    assert queries == ["What about the latter?", "What about oranges?"]
    assert prepared.resolved_question == "What about oranges?"
    assert "Latest question:\nWhat about the latter?" in prepared.messages[1]["content"]
    assert "not a source of facts):\nWhat about oranges?" in prepared.messages[1]["content"]
    assert prepared.messages[0]["content"] == rag.SYSTEM_PROMPT


def test_standalone_generation_prompt_has_no_resolution_section(monkeypatch):
    monkeypatch.setattr(rag, "ollama_client", FakeOllama())
    monkeypatch.setattr(rag, "load_index", lambda: ([chunk("evidence")], torch.tensor([[1., 0.]])))
    prepared = rag.build_messages(["User: What is a container?"])
    assert prepared.resolved_question == "What is a container?"
    assert "Resolved question" not in prepared.messages[1]["content"]


@pytest.mark.parametrize("reply", ["", "Question one?\nQuestion two?", "x"*4001])
def test_malformed_rewrite_falls_back_to_original(monkeypatch, reply):
    class Fake:
        def chat(self, **kwargs):
            return {"message": {"content": reply}}
    monkeypatch.setattr(rag, "ollama_client", Fake())
    assert rag.rewrite_query(["User: Compare options.", "Assistant: A and B.",
                              "User: What about the latter?"]) == "What about the latter?"


def test_bm25_preserves_acronyms_and_discriminative_terms():
    idx = rag.lexical_index(("cloud resources and storage", "SaaS cloud service",
                             "cloud computing service"))
    scores = rag.bm25_scores("What is SaaS?", idx)
    assert scores[1] > 0
    assert scores[0] == scores[2] == 0
    assert rag.lexical_tokens("What is RTO/RPO?") == ["rto", "rpo"]


def test_hybrid_promotes_lexical_match_outside_dense_top_k(monkeypatch):
    monkeypatch.setattr(rag, "ollama_client", FakeOllama())
    chunks = [chunk("generic"), chunk("other"), chunk("SaaS consumer control")]
    result = rag.retrieve_chunks(["User: SaaS control"], chunks,
        torch.tensor([[1., 0.], [0.8, 0.6], [0.6, 0.8]]),
        top_k=1, neighbor_window=0, strategy="hybrid")
    assert result[0]["chunk_id"] == "SaaS consumer control"
    assert result[0]["score"] == pytest.approx(0.6)
    assert result[0]["bm25_score"] > 0
    assert result[0]["fusion_score"] > 0


def test_lexical_match_cannot_bypass_cosine_threshold(monkeypatch):
    monkeypatch.setattr(rag, "ollama_client", FakeOllama())
    chunks = [chunk("football world cup"), chunk("world cup winner")]
    assert rag.retrieve_chunks(["User: football world cup"], chunks,
        torch.tensor([[0., 1.], [0.1, 0.995]]), neighbor_window=0, strategy="hybrid") == []


def test_hybrid_falls_back_to_dense_ranking_without_lexical_hits():
    chunks = [chunk("one"), chunk("two"), chunk("three")]
    rank, lexical, fused = rag.hybrid_rank(chunks, [0.5, 0.8, 0.6],
                                          "unmatched", 2, 0.3)
    assert rank == [1, 2]
    assert lexical == [0., 0., 0.]
    assert fused[1] > fused[2]


def test_bm25_uses_resolved_question(monkeypatch):
    monkeypatch.setattr(rag, "ollama_client", FakeOllama())
    chunks = [chunk("latter"), chunk("SaaS")]
    result = rag.retrieve_chunks(["User: What about the latter?"], chunks,
        torch.tensor([[1., 0.], [0.8, 0.6]]), resolved_question="What about SaaS?",
        top_k=1, neighbor_window=0, strategy="hybrid")
    assert result[0]["chunk_id"] == "SaaS"


def test_default_dense_preserves_v3_ranking_without_bm25(monkeypatch):
    from src.constants import RETRIEVAL_STRATEGY
    # Default CI environment must use the selected production configuration.
    assert RETRIEVAL_STRATEGY == "dense"
    monkeypatch.setattr(rag, "ollama_client", FakeOllama())
    def forbidden(*args, **kwargs):
        raise AssertionError("Dense mode must not build or search the lexical index")
    monkeypatch.setattr(rag, "hybrid_rank", forbidden)
    chunks = [chunk("generic"), chunk("other"), chunk("SaaS consumer control")]
    result = rag.retrieve_chunks(["User: SaaS control"], chunks,
        torch.tensor([[1., 0.], [0.8, 0.6], [0.6, 0.8]]),
        top_k=1, neighbor_window=0)
    assert result[0]["chunk_id"] == "generic"
    assert result[0]["score"] == 1.0
    assert "bm25_score" not in result[0]
    assert "fusion_score" not in result[0]


def test_dense_ranking_matches_original_torch_topk_including_ties(monkeypatch):
    monkeypatch.setattr(rag, "ollama_client", FakeOllama())
    chunks = [chunk(str(i)) for i in range(5)]
    vectors = torch.tensor([[0.8, 0.6], [1., 0.], [0.8, 0.6], [0., 1.], [0.8, 0.6]])
    scores = torch.nn.functional.cosine_similarity(torch.tensor([[1., 0.]]), vectors, dim=1)
    expected = torch.topk(scores, k=3).indices.tolist()
    result = rag.retrieve_chunks(["User: test"], chunks, vectors, top_k=3,
                                 neighbor_window=0, strategy="dense")
    assert [r["chunk_id"] for r in result] == [str(i) for i in expected]


@pytest.mark.parametrize("strategy", ["dense", "hybrid"])
def test_both_strategies_keep_no_evidence_guard(monkeypatch, strategy):
    monkeypatch.setattr(rag, "ollama_client", FakeOllama())
    assert rag.retrieve_chunks(["User: football"], [chunk("football")],
        torch.tensor([[0., 1.]]), strategy=strategy) == []


def test_invalid_strategy_rejected():
    with pytest.raises(ValueError, match="dense or hybrid"):
        rag.retrieve_chunks(["User: test"], [], torch.empty(0), strategy="unknown")
