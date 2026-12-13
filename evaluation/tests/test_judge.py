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
