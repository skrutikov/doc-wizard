import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from evaluation.atomic_judge import (
    AtomicJudge, Claims, Verdict, Verdicts, Refusal, Evidence, clean_answer,
    evaluate_atomic, requirement_score, verify_claims, verify_verdicts,
)
from evaluation.judge_validation import calibration_results


ROOT = Path(__file__).resolve().parents[1]


def verdict(i, status, evidence=()):
    return Verdict(id=i, status=status, evidence=list(evidence), reason="test")


def test_requirement_formula():
    rows = [verdict(i, s) for i, s in enumerate(
        ["supported", "partial", "supported", "supported"], 1)]
    assert requirement_score(rows) == (.875, .875, 0)
    rows[1] = verdict(2, "contradicted")
    assert requirement_score(rows) == (.5625, .75, .25)
    assert requirement_score([verdict(1, "supported")], False) == (.5, .5, 0)


def test_validate_exact_ids_quotes_and_missing():
    texts = ["RTO is acceptable downtime."]
    ev = Evidence(source=1, quote="acceptable downtime")
    rows = Verdicts(verdicts=[verdict(1, "supported", [ev])])
    assert verify_verdicts(rows, ["RTO"], texts)[0].status == "supported"
    with pytest.raises(ValueError, match="statement ID"):
        verify_verdicts(rows, ["RTO", "RPO"], texts)
    with pytest.raises(ValueError, match="quote"):
        verify_verdicts(rows, ["RTO"], ["different"])
    with pytest.raises(ValueError, match="Missing verdict"):
        verify_verdicts(Verdicts(verdicts=[verdict(1, "missing", [ev])]), ["RTO"], texts)


def test_claim_quotes_and_duplicate():
    answer = clean_answer("RTO is downtime [S1].")
    claim = {"claim": "RTO is downtime", "quote": "RTO is downtime"}
    data = Claims.model_validate({"claims": [claim], "reason": "one claim"})
    assert len(verify_claims(data, answer)) == 1
    with pytest.raises(ValueError, match="verbatim"):
        verify_claims(data, "RPO")
    with pytest.raises(ValueError, match="Duplicate"):
        verify_claims(Claims.model_validate({"claims": [claim, claim], "reason": "two"}), answer)


def test_all_reference_cases_and_calibration_aliases():
    judge = AtomicJudge(None, "fake")
    for case in json.loads((ROOT / "dataset.json").read_text()):
        assert judge.requirements(case)
    fixture = json.loads((ROOT / "judge_calibration_atomic.json").read_text())
    for row in fixture["cases"]:
        assert judge.requirements(row["case"])
    ids = {r["case"]["id"] for r in fixture["cases"]}
    for pair in fixture["calibration_pairs"]:
        assert {pair["good"], pair["bad"]} <= ids
    for check in fixture["calibration_checks"]:
        assert check["case"] in ids


class MockJudge:
    def requirements(self, case):
        return ["one", "two"]

    def verdicts(self, question, statements, texts):
        if statements == ["one", "two"]:
            return [verdict(1, "supported"), verdict(2, "missing")]
        return [verdict(1, "supported"), verdict(2, "missing")]

    def extract(self, question, answer):
        return Claims.model_validate({"claims": [{"claim": "a", "quote": "a"},
                                  {"claim": "b", "quote": "b"}], "reason": "two"}).claims

    def refusal(self, question, answer):
        return Refusal(abstains=True, supplies_answer=True, reason="mixed")


def test_metrics_independent_and_refusal_mixed():
    row = {"case": {"id": "test", "question": "q"}, "actual_output": "a b",
           "retrieval_context": ["a"]}
    metrics = evaluate_atomic(row, MockJudge())
    assert metrics["correctness"]["score"] == .5
    assert metrics["faithfulness"]["score"] == .5
    assert metrics["contextual_recall"]["score"] == .5
    assert len(metrics["faithfulness"]["claims"]) == 2
    row["case"]["refusal"] = True
    assert evaluate_atomic(row, MockJudge())["refusal_correctness"]["score"] == 0


def test_empty_retrieval_and_error_not_zero():
    row = {"case": {"id": "test", "question": "q"}, "actual_output": "a",
           "retrieval_context": []}
    judge = AtomicJudge(None, "fake")
    judge.requirements = lambda _: ["a"]
    metrics = evaluate_atomic(row, judge)
    assert metrics["contextual_recall"]["score"] == 0
    assert metrics["faithfulness"]["score"] is None
    assert metrics["correctness"]["score"] is None
    assert "error" in metrics["correctness"]


def test_structured_retry_with_fake_ollama():
    class Client:
        def __init__(self):
            self.calls = []
        def chat(self, **kwargs):
            self.calls.append(kwargs)
            content = '{"verdicts":[]}' if len(self.calls) == 1 else json.dumps(
                {"verdicts": [{"id": 1, "status": "supported", "reason": "yes",
                               "evidence": [{"source": 1, "quote": "text"}]}]})
            return SimpleNamespace(message=SimpleNamespace(content=content), done_reason="stop")
    client = Client()
    judge = AtomicJudge(client, "fake")
    assert judge.verdicts("q", ["statement"], ["text"])[0].status == "supported"
    assert len(client.calls) == 2
    assert client.calls[0]["format"] == Verdicts.model_json_schema()


def test_calibration_absolute_bounds():
    data = {"calibration_pairs": [], "calibration_checks": [
        {"case": "x", "metric": "faithfulness", "min": 1, "max": 1}]}
    rows = [{"case": {"id": "x"}, "metrics": {"faithfulness": {"score": .5}}}]
    assert not calibration_results(data, rows)["passed"]
    rows[0]["metrics"]["faithfulness"]["score"] = 1
    assert calibration_results(data, rows)["passed"]
