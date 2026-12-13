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


def test_agent_can_search_then_select_grounded_passages():
    calls = []
    prompts = []

    async def decide(prompt):
        data = json.loads(prompt)
        prompts.append(data)
        if len(prompts) == 1:
            return agentic.Decision(action="search", query="missing concept", keep_ids=[1])
        return agentic.Decision(action="finish", query="", keep_ids=[1, 3])

    def search(query):
        calls.append(query)
        return [chunk("first"), chunk("new"), chunk("extra")]

    result = asyncio.run(agentic.select_evidence("question", [chunk("first"), chunk("noise")], search, decide))
    assert calls == ["missing concept"]
    assert [c["chunk_id"] for c in result.evidence] == ["first", "new"]
    assert result.evidence[1]["retrieval_round"] == 1
    assert result.trace["decision_calls"] == 2
    assert result.trace["search_calls"] == 1
    assert result.trace["status"] == "completed"
    assert prompts[1]["searches_remaining"] == 1
    assert [e["id"] for e in prompts[1]["evidence"]] == [1, 3, 4]


def test_empty_initial_retrieval_never_calls_agent():
    async def decide(prompt):
        raise AssertionError("must not call")
    result = asyncio.run(agentic.select_evidence("unknown", [], None, decide))
    assert result.evidence == []
    assert result.trace["status"] == "skipped"
    assert result.trace["decision_calls"] == 0


@pytest.mark.parametrize("decision", [
    agentic.Decision(action="finish", query="", keep_ids=[99]),
    agentic.Decision(action="finish", query="", keep_ids=[]),
    agentic.Decision(action="finish", query="", keep_ids=[1, 1]),
    agentic.Decision(action="search", query="question", keep_ids=[1]),
])
def test_invalid_decisions_fall_back_to_original(decision):
    async def decide(prompt):
        return decision
    initial = [chunk("first")]
    result = asyncio.run(agentic.select_evidence("question", initial, None, decide))
    assert result.evidence == initial
    assert result.trace["status"] == "fallback"
    assert result.trace["search_calls"] == 0


def test_search_budget_is_bounded():
    calls = []
    async def decide(prompt):
        data = json.loads(prompt)
        return agentic.Decision(action="search", query=f"query {len(calls)}", keep_ids=[1])
    def search(query):
        calls.append(query)
        return [chunk(f"new-{len(calls)}")]
    result = asyncio.run(agentic.select_evidence("question", [chunk("first")], search, decide))
    assert len(calls) == 2
    assert result.trace["decision_calls"] == 3
    assert result.trace["status"] == "fallback"


def test_failed_search_does_not_invent_sources():
    async def decide(prompt):
        return agentic.Decision(action="search", query="more evidence", keep_ids=[1])
    def search(query):
        raise RuntimeError("unavailable")
    result = asyncio.run(agentic.select_evidence("question", [chunk("first")], search, decide))
    assert result.trace["status"] == "fallback"
    assert result.evidence == [chunk("first")]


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


def test_real_pydantic_ai_request_uses_native_schema_not_function_tools():
    """Exercise the actual pinned library over a fake local OpenAI endpoint."""
    requests = []

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        assert request.url.path == "/v1/chat/completions"
        assert body["response_format"]["type"] == "json_schema"
        assert not body.get("tools")
        return httpx.Response(200, json={
            "id": "test", "object": "chat.completion", "created": 1, "model": body["model"],
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps({
                             "action": "finish", "query": "", "keep_ids": [1]})}}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
        })

    async def run():
        async with AsyncOpenAI(base_url="http://ollama:11434/v1", api_key="ollama",
            max_retries=0, http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond))) as client:
            result = await agentic.create_agent(client).run("Choose evidence.")
            assert result.output == agentic.Decision(action="finish", query="", keep_ids=[1])

    asyncio.run(run())
    assert len(requests) == 1
