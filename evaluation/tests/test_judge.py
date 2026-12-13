"""Import and construct the actual pinned DeepEval metrics without LLM calls."""
from evaluation.capture import load_dataset
from evaluation.score import make_test_case, metric_set


def test_deepeval_metric_contract():
    from deepeval.models import OllamaModel
    judge = OllamaModel(model="qwen2.5:7b", base_url="http://127.0.0.1:11434", temperature=0, generation_kwargs={"num_ctx":8192})
    case = load_dataset()[0]
    row = {"case":case,"actual_output":"Example","retrieval_context":["Example evidence"]}
    assert make_test_case(row).expected_output == case["expected"]
    assert {name for name, _ in metric_set(judge, row)} == {
        "correctness","answer_relevancy","faithfulness","contextual_precision","contextual_recall"
    }
    row["case"] = load_dataset()[-1]
    row["retrieval_context"] = []
    assert [name for name, _ in metric_set(judge, row)] == ["refusal_correctness"]


def test_report_is_separate_from_noisy_judge_output(tmp_path, monkeypatch, capsys):
    import json
    import sys
    from types import SimpleNamespace
    import ollama
    from deepeval import models
    from evaluation import score

    capture = tmp_path / "capture.json"
    output = tmp_path / "report.json"
    case = load_dataset()[0]
    row = {"case": case, "repeat": 1, "actual_output": "Example",
           "retrieval_context": ["Example evidence"]}
    capture.write_text(json.dumps({"models": {"gemma3:4b": "generator"}, "cases": [row]}))

    class FakeClient:
        def __init__(self, **kwargs):
            print("Console noise during client construction")
        def list(self):
            return SimpleNamespace(models=[SimpleNamespace(model="qwen2.5:7b", digest="judge")])

    def fake_judge(**kwargs):
        print("Console noise during judge construction")
        return object()

    def fake_evaluate(row, judge):
        print("\x1b[32mJudge progress\x1b[0m")
        return {**row, "metrics": {"correctness": {"score": 0.2, "passed": False, "reason": "Incomplete"}}}

    monkeypatch.setattr(ollama, "Client", FakeClient)
    monkeypatch.setattr(models, "OllamaModel", fake_judge)
    monkeypatch.setattr(score, "evaluate_row", fake_evaluate)
    monkeypatch.setattr(sys, "argv", ["score", str(capture), "--output", str(output)])
    score.main()
    report = json.loads(output.read_text())
    assert report["summary"]["correctness"]["mean"] == 0.2
    assert report["cases"][0]["metrics"]["correctness"]["reason"] == "Incomplete"
    assert "Console noise" in capsys.readouterr().out
