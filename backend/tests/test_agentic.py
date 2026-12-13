import asyncio
import json

import httpx
import pytest
import torch
from openai import AsyncOpenAI

from src import agentic, rag


def chunk(name, page=1):
    return {"chunk_id": name, "document_id": "doc", "title": "Doc", "page": page,
            "year": 2024, "url": None, "sha256": "a"*64, "text": name,
            "citation": "S1", "score": .5, "retrieval_role": "match"}


async def unused(prompt):
    raise AssertionError("Model call should not occur")


def test_search_limit_still_selects_new_evidence_beyond_first_six():
    initial = [chunk(str(i)) for i in range(6)]
    calls = []
    prompts = []

    async def decide(prompt):
        data = json.loads(prompt)
        prompts.append(data)
        return agentic.Decision(action="search", query=f"missing topic {len(prompts)}")

    def search(query, excluded):
        assert len(excluded) == 6 + 3 * len(calls)
        calls.append(query)
        return [chunk("0"), *[chunk(f"new-{len(calls)}-{i}") for i in range(5)]]

    async def choose(prompt):
        data = json.loads(prompt)
        assert [x["id"] for x in data["evidence"]] == list(range(1, 13))
        assert "searches_remaining" not in data
        assert data["evidence"][-1]["retrieval_round"] == 2
        return agentic.EvidenceSelection(keep_ids=[1, 3, 7, 10, 11, 12])

    result = asyncio.run(agentic.select_evidence("question", initial, search, decide, choose))
    assert len(calls) == 2
    assert prompts[1]["previous_searches"][0]["new_chunks"] == 3
    assert result.trace["decision_calls"] == 2
    assert result.trace["selection_calls"] == 1
    assert result.trace["search_stop"] == "search_limit"
    assert result.trace["status"] == "completed"
    assert result.trace["new_chunks"] == 6
    assert result.trace["new_chunks_used"] == 4
    assert [c["chunk_id"] for c in result.evidence] == [
        "0", "2", "new-1-0", "new-2-0", "new-2-1", "new-2-2"]


def test_repeated_query_stops_search_but_not_final_selection():
    initial = [chunk(str(i)) for i in range(6)]
    calls = []
    async def decide(prompt):
        data = json.loads(prompt)
        query = "Broad query!" if data["previous_searches"] else "broad query"
        return agentic.Decision(action="search", query=query)
    def search(query, excluded):
        calls.append(query)
        return [chunk("new")]
    async def choose(prompt):
        assert len(json.loads(prompt)["evidence"]) == 7
        return agentic.EvidenceSelection(keep_ids=[1, 7])
    result = asyncio.run(agentic.select_evidence("question", initial, search, decide, choose))
    assert calls == ["broad query"]
    assert result.trace["search_stop"] == "duplicate_query"
    assert result.trace["selection_status"] == "completed"
    assert result.trace["new_chunks_used"] == 1
    assert [c["chunk_id"] for c in result.evidence] == ["0", "new"]


def test_empty_initial_retrieval_never_calls_agents():
    result = asyncio.run(agentic.select_evidence("unknown", [], None, unused, unused))
    assert result.evidence == []
    assert result.trace["status"] == "skipped"
    assert result.trace["decision_calls"] == result.trace["selection_calls"] == 0


@pytest.mark.parametrize("query,action", [("", "finish"), ("QUESTION?", "search")])
def test_no_search_preserves_initial_evidence(query, action):
    async def decide(prompt):
        return agentic.Decision(action=action, query=query)
    initial = [chunk("first")]
    result = asyncio.run(agentic.select_evidence("question", initial, None, decide, unused))
    assert result.evidence == initial
    assert result.trace["status"] == "unchanged"
    assert result.trace["decision_calls"] == 1
    assert result.trace["search_calls"] == result.trace["selection_calls"] == 0


def test_no_new_evidence_skips_selection():
    async def decide(prompt):
        if json.loads(prompt)["previous_searches"]:
            return agentic.Decision(action="finish", query="")
        return agentic.Decision(action="search", query="more evidence")
    initial = [chunk("first")]
    result = asyncio.run(agentic.select_evidence("question", initial,
                         lambda q, excluded: initial, decide, unused))
    assert result.evidence == initial
    assert result.trace["new_chunks"] == 0
    assert result.trace["selection_calls"] == 0
    assert result.trace["steps"][0]["outcome"] == "no_new_evidence"


@pytest.mark.parametrize("ids", [[99], [1, 1]])
def test_invalid_selection_falls_back_to_original(ids):
    async def decide(prompt):
        if json.loads(prompt)["previous_searches"]:
            return agentic.Decision(action="finish", query="")
        return agentic.Decision(action="search", query="missing concept")
    async def choose(prompt):
        return agentic.EvidenceSelection(keep_ids=ids)
    initial = [chunk("first")]
    result = asyncio.run(agentic.select_evidence("question", initial,
                         lambda q, excluded: [chunk("new")], decide, choose))
    assert result.evidence == initial
    assert result.trace["selection_status"] == "fallback"
    assert result.trace["status"] == "fallback"
    assert result.trace["new_chunks_used"] == 0


@pytest.mark.parametrize("ids", [[], list(range(1, 8))])
def test_selection_schema_enforces_count(ids):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        agentic.EvidenceSelection(keep_ids=ids)


def test_failed_search_does_not_invent_sources():
    async def decide(prompt):
        return agentic.Decision(action="search", query="more evidence")
    def search(query, excluded):
        raise RuntimeError("unavailable")
    initial = [chunk("first")]
    result = asyncio.run(agentic.select_evidence("question", initial, search, decide, unused))
    assert result.trace["status"] == "fallback"
    assert result.evidence == initial


def test_selector_can_reject_all_new_passages():
    async def decide(prompt):
        if json.loads(prompt)["previous_searches"]:
            return agentic.Decision(action="finish", query="")
        return agentic.Decision(action="search", query="missing concept")
    async def choose(prompt):
        return agentic.EvidenceSelection(keep_ids=[1])
    result = asyncio.run(agentic.select_evidence("question", [chunk("first")],
                         lambda q, excluded: [chunk("noise")], decide, choose))
    assert result.trace["status"] == "completed"
    assert result.trace["new_chunks_used"] == 0
    assert result.trace["final_chunk_ids"] == ["first"]


def test_agent_generation_uses_selected_exact_evidence(monkeypatch):
    first, second = chunk("first"), chunk("second", 2)
    monkeypatch.setattr(rag, "initial_evidence", lambda h: ("question", [first, second], torch.eye(2), [first]))

    async def fake_plan(question, initial, search):
        return agentic.PlanResult([second, first], {"status": "completed"})

    monkeypatch.setattr(agentic, "plan_evidence", fake_plan)
    prepared = asyncio.run(rag.build_agent_messages(["User: question"]))
    assert prepared.messages[0]["content"] == rag.SYSTEM_PROMPT
    assert "[S1] Doc (PDF page 2)\nsecond" in prepared.messages[1]["content"]
    assert "[S2] Doc (PDF page 1)\nfirst" in prepared.messages[1]["content"]
    assert [s["chunk_id"] for s in prepared.sources] == ["second", "first"]
    assert prepared.agent_trace == {"status": "completed"}


def test_additional_search_ranks_unseen_chunks(monkeypatch):
    first, second, third = chunk("first"), chunk("second", 2), chunk("third", 3)
    chunks = [first, second, third]
    vectors = torch.tensor([[1., 0.], [.8, .6], [.6, .8]])
    monkeypatch.setattr(rag, "initial_evidence", lambda h: ("question", chunks, vectors, [first]))
    class Fake:
        def embed(self, **kwargs):
            return {"embeddings": [[1., 0.]]}
    monkeypatch.setattr(rag, "ollama_client", Fake())
    async def fake_plan(question, initial, search):
        found = search("missing topic", frozenset({"first", "second"}))
        assert [c["chunk_id"] for c in found] == ["third"]
        return agentic.PlanResult([first, *found], {"status": "completed"})
    monkeypatch.setattr(agentic, "plan_evidence", fake_plan)
    result = asyncio.run(rag.build_agent_messages(["User: question"]))
    assert [s["chunk_id"] for s in result.sources] == ["first", "third"]


@pytest.mark.parametrize("selection", [False, True])
def test_real_pydantic_ai_request_uses_separate_native_schemas(selection, monkeypatch):
    requests = []
    monkeypatch.setattr(agentic, "AGENT_MODEL", "local-test:7b")

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        assert request.url.path == "/v1/chat/completions"
        assert body["model"] == "local-test:7b"
        assert body["response_format"]["type"] == "json_schema"
        schema = body["response_format"]["json_schema"]["schema"]
        assert set(schema["properties"]) == ({"keep_ids"} if selection else {"action", "query"})
        assert not body.get("tools")
        output = {"keep_ids": [1]} if selection else {"action": "finish", "query": ""}
        return httpx.Response(200, json={
            "id": "test", "object": "chat.completion", "created": 1, "model": body["model"],
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps(output)}}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
        })

    async def run():
        async with AsyncOpenAI(base_url="http://ollama:11434/v1", api_key="ollama",
            max_retries=0, http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond))) as client:
            result = await agentic.create_agent(client, selection=selection).run("Choose evidence.")
            expected = (agentic.EvidenceSelection(keep_ids=[1]) if selection
                        else agentic.Decision(action="finish", query=""))
            assert result.output == expected

    asyncio.run(run())
    assert len(requests) == 1
