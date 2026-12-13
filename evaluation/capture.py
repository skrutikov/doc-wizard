"""Capture actual streaming RAG responses without invoking an evaluator."""
import argparse
import asyncio
import hashlib
import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

DATASET = Path(__file__).with_name("dataset.json")
CITATION_GROUP = re.compile(r"\[((?:S[1-9]\d*)(?:\s*,\s*S[1-9]\d*)*)\]")


def load_dataset(path=DATASET):
    cases = json.loads(path.read_text(encoding="utf-8"))
    if not cases or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Dataset must contain unique cases")
    return cases


def checks(case, answer, sources):
    labels = set(re.findall(r"S[1-9]\d*", " ".join(CITATION_GROUP.findall(answer))))
    known = {s["citation"] for s in sources}
    result = {"citation_labels_valid": labels <= known,
              "has_citation": bool(labels & known)}
    if case.get("refusal"):
        result["empty_retrieval"] = not sources
        return result
    evidence = case["evidence"]
    result["reference_document_hit"] = any(
        s["document_id"] == e["document_id"] for s in sources for e in evidence
    )
    if any(e.get("pages") for e in evidence):
        result["reference_page_hit"] = any(
            s["document_id"] == e["document_id"] and s["page"] in e.get("pages", [])
            for s in sources for e in evidence
        )
    for term in case.get("checks", []):
        result["contains:" + term] = term.casefold() in answer.casefold()
    if case.get("table"):
        result["markdown_table"] = bool(re.search(r"(?m)^\s*\|?[\s:|-]*---[\s:|-]*\|[\s:|-]*---", answer))
    return result


async def capture_case(case, rag, by_id):
    history = [*case.get("history", []), "User: " + case["question"]]
    started = time.perf_counter()
    first = None
    parts = []
    sources = None
    resolved = None
    agent_trace = None
    async for event in rag.stream_response(history):
        if isinstance(event, rag.RetrievedSources):
            if sources is not None:
                raise RuntimeError("Multiple source records")
            sources = event.sources
            resolved = event.resolved_question
            agent_trace = getattr(event, "agent_trace", None)
        else:
            if first is None and event:
                first = time.perf_counter()
            parts.append(event)
    elapsed = time.perf_counter() - started
    if sources is None or first is None:
        raise RuntimeError("Incomplete RAG stream")
    answer = "".join(parts)
    # Match the exact ordered source IDs returned by the real generation path.
    # No second retrieval, no reference answers passed into the RAG prompt.
    context = []
    for source in sources:
        chunk = by_id[source["chunk_id"]]
        for field in ("document_id", "title", "page"):
            if source[field] != chunk[field]:
                raise ValueError("Retrieved source does not match loaded index")
        context.append(f"[{source['citation']}] {chunk['title']} (PDF page {chunk['page']})\n{chunk['text']}")
    return {"case": case, "actual_output": answer, "sources": sources,
            "retrieval_context": context, "checks": checks(case, answer, sources),
            "actual_resolved_question": resolved,
            "agent_trace": agent_trace,
            "first_text_ms": round((first - started) * 1000, 1),
            "total_ms": round(elapsed * 1000, 1)}


async def run(args):
    from src import rag, constants
    from importlib.metadata import version
    index_path = constants.INDEX_FILE_PATH
    index_bytes = index_path.read_bytes()
    index = json.loads(index_bytes)
    chunks, _ = rag.load_index()
    by_id = {c["chunk_id"]: c for c in chunks}
    cases = load_dataset()
    if args.case:
        cases = [c for c in cases if c["id"] in args.case]
        if {c["id"] for c in cases} != set(args.case):
            raise ValueError("Unknown case ID")
    # Require the fixed NIST corpus, not a user's custom index.
    if index.get("kind") != "nist":
        raise ValueError("Evaluation requires the bundled NIST corpus")
    models = rag.ollama_client.list().models
    digests = {m.model: m.digest for m in models}
    def digest_for(tag):
        return digests.get(tag) or digests.get(tag + ":latest")
    model_digests = {m: digest_for(m) for m in (constants.CHAT_MODEL, constants.EMBEDDING_MODEL)}
    if not all(model_digests.values()):
        raise RuntimeError("Expected model tags missing from Ollama")
    agent_digest = None
    if constants.RAG_MODE == "agentic":
        agent_digest = digest_for(constants.AGENT_MODEL)
        if not agent_digest:
            raise RuntimeError("Agent model tag missing from Ollama: " + constants.AGENT_MODEL)
    rows = []
    for repeat in range(1, args.repeat + 1):
        for case in cases:
            print(f"Capture {repeat}/{args.repeat}: {case['id']}", file=sys.stderr, flush=True)
            row = await capture_case(case, rag, by_id)
            row["repeat"] = repeat
            rows.append(row)
    if index_path.read_bytes() != index_bytes:
        raise RuntimeError("Index changed during evaluation")
    agent_metadata = None
    if constants.RAG_MODE == "agentic":
        from src import agentic
        agent_metadata = {"architecture": "v5b-separate-selection",
                          "model": constants.AGENT_MODEL, "model_digest": agent_digest,
                          "max_planner_decisions": agentic.MAX_PLANNER_DECISIONS,
                          "max_selection_calls": 1, "max_pool": agentic.MAX_POOL,
                          "version": version("pydantic-ai-slim"),
                          "source_sha256": hashlib.sha256(Path(agentic.__file__).read_bytes()).hexdigest(),
                          "max_searches": agentic.MAX_SEARCHES, "max_context": agentic.MAX_CONTEXT,
                          "max_new": agentic.MAX_NEW, "planning_timeout": agentic.PLANNING_TIMEOUT,
                          "decision_timeout": agentic.DECISION_TIMEOUT}
    return {"schema": 1, "captured_at": datetime.now(timezone.utc).isoformat(),
            "git_commit": os.getenv("EVAL_GIT_COMMIT", "unknown"),
            "dataset_sha256": hashlib.sha256(DATASET.read_bytes()).hexdigest(),
            "index_sha256": hashlib.sha256(index_bytes).hexdigest(),
            "corpus_id": index["corpus_id"], "chunk_version": index["chunk_version"],
            "models": model_digests, "ollama_client": version("ollama"),
            "rag_source_sha256": hashlib.sha256(Path(rag.__file__).read_bytes()).hexdigest(),
            "top_k": constants.TOP_K, "min_similarity": constants.MIN_SIMILARITY,
            "neighbor_window": getattr(constants, "NEIGHBOR_WINDOW", 0),
            "max_context_chunks": getattr(constants, "MAX_CONTEXT_CHUNKS", constants.TOP_K),
            "rag_mode": constants.RAG_MODE, "agent_parameters": agent_metadata,
            "retrieval_strategy": rag.RETRIEVAL_STRATEGY,
            "hybrid_parameters": ({"candidate_depth": rag.CANDIDATE_DEPTH, "rrf_k": rag.RRF_K,
                                   "bm25_k1": rag.BM25_K1, "bm25_b": rag.BM25_B}
                                  if rag.RETRIEVAL_STRATEGY == "hybrid" else None),
            "repeat": args.repeat, "cases": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", help="Limit to named case(s)")
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    print(json.dumps(asyncio.run(run(args)), ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
