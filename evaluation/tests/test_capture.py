import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from evaluation.capture import checks, capture_case, load_dataset
from evaluation.score import summarize


def test_dataset_anchors_match_original_pdfs():
    import re
    import unicodedata
    from PyPDF2 import PdfReader
    corpus = Path(__file__).resolve().parents[2] / "ingest" / "corpus"
    manifest = json.loads((corpus / "manifest.json").read_text())
    pages = {d["id"]: [p.extract_text() or "" for p in PdfReader(str(corpus / d["file"])).pages] for d in manifest}

    def normalize(text):
        return re.sub(r"[\s\u00ad\u2010\u2011-]+", "", unicodedata.normalize("NFKC", text)).casefold()

    cases = load_dataset()
    assert len(cases) == 12
    assert sum(bool(c.get("refusal")) for c in cases) == 2
    missing = []
    for case in cases:
        for evidence in case["evidence"]:
            doc = pages[evidence["document_id"]]
            selected = [doc[i-1] for i in evidence["pages"]] if evidence.get("pages") else doc
            text = normalize(" ".join(selected))
            for anchor in evidence["anchors"]:
                if normalize(anchor) not in text:
                    missing.append((case["id"], evidence["document_id"], anchor))
    assert not missing, missing


def test_checks_citation_and_required_terms():
    case = load_dataset()[0]
    source = {"citation":"S1","document_id":"nist-sp-800-145","page":6}
    result = checks(case, "On-demand self-service [S1, S2].", [source])
    assert not result["citation_labels_valid"]
    assert result["has_citation"]
    assert result["reference_document_hit"] and result["reference_page_hit"]
    assert result["contains:on-demand self-service"]
    assert not result["contains:rapid elasticity"]


def test_capture_uses_exact_streamed_source_order_and_fixed_history():
    case = load_dataset()[8]
    source = {"citation":"S1","chunk_id":"x","document_id":"doc","title":"Title","page":3}
    class RetrievedSources:
        def __init__(self, sources):
            self.sources = sources
            self.resolved_question = "A model-generated standalone question?"
    async def stream(history):
        assert history == case["history"] + ["User: " + case["question"]]
        assert case["expected"] not in history
        yield "First "
        yield "second [S1]."
        yield RetrievedSources([source])
    rag = SimpleNamespace(RetrievedSources=RetrievedSources, stream_response=stream)
    row = asyncio.run(capture_case(case, rag, {"x":{**source,"text":"Exact evidence"}}))
    assert row["actual_output"] == "First second [S1]."
    assert row["actual_resolved_question"] == "A model-generated standalone question?"
    assert row["retrieval_context"] == ["[S1] Title (PDF page 3)\nExact evidence"]
    assert row["total_ms"] >= row["first_text_ms"] >= 0


def test_summary_distinguishes_errors_skips_and_low_scores():
    rows = [{"metrics":{"faithfulness":{"score":1., "passed":True}}},
            {"metrics":{"faithfulness":{"score":0., "passed":False}}},
            {"metrics":{"faithfulness":{"score":None, "error":"failed"}}},
            {"metrics":{"faithfulness":{"score":None, "skipped":"no evidence"}}}]
    assert summarize(rows)["faithfulness"] == {
        "mean":.5,"scored":2,"applicable":4,"passed":1,"errors":1
    }
