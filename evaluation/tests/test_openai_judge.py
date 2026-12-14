import json
from types import SimpleNamespace as NS

import pytest
from pydantic import BaseModel

from evaluation.openai_judge import OpenAIJudge, JudgeLimitError, deepeval_adapter
from evaluation.atomic_judge import AtomicJudge


class Result(BaseModel):
    answer: str


class Fake:
    def __init__(self, output='{"answer":"ok"}', status="completed", fail=False):
        self.responses = self
        self.calls = []
        self.output, self.status, self.fail = output, status, fail

    def create(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise RuntimeError("simulated failure")
        return NS(model="gpt-6.3-astra", status=self.status, output_text=self.output,
                  usage=NS(input_tokens=100, output_tokens=50,
                           input_tokens_details=NS(cached_tokens=20),
                           output_tokens_details=NS(reasoning_tokens=10)))


def test_schema_and_usage():
    fake = Fake()
    judge = OpenAIJudge("gpt-6.3-astra", client=fake)
    assert judge.complete([{"role": "user", "content": "test"}], Result).answer == "ok"
    kw = fake.calls[0]
    assert kw["store"] is False
    assert kw["reasoning"] == {"effort": "medium"}
    assert "temperature" not in kw
    assert kw["text"]["format"]["strict"]
    assert kw["text"]["format"]["schema"]["additionalProperties"] is False
    assert judge.usage()["estimated_cost_usd"] == .0028
    assert judge.usage()["reasoning_tokens"] == 10


def test_limits_and_unknown_charge_stop():
    fake = Fake()
    judge = OpenAIJudge("gpt-6.3-astra", client=fake, max_calls=1)
    judge.complete([])
    with pytest.raises(JudgeLimitError, match="request limit"):
        judge.complete([])
    assert len(fake.calls) == 1
    fake = Fake()
    judge = OpenAIJudge("gpt-6.3-astra", client=fake, max_usd=.001)
    with pytest.raises(JudgeLimitError, match="budget"):
        judge.complete([])
    assert not fake.calls
    fake = Fake(fail=True)
    judge = OpenAIJudge("gpt-6.3-astra", client=fake)
    for _ in range(2):
        with pytest.raises(JudgeLimitError, match="RuntimeError"):
            judge.complete([])
    assert len(fake.calls) == 1
    assert judge.usage()["unknown_usage"]


def test_incomplete_response_still_counts():
    judge = OpenAIJudge("gpt-6.3-astra", client=Fake(status="incomplete"))
    with pytest.raises(ValueError, match="not completed"):
        judge.complete([])
    assert judge.usage()["output_tokens"] == 50


def test_atomic_gateway_and_deepeval_share_usage():
    fake = Fake(json.dumps({"abstains": True, "supplies_answer": False, "reason": "unavailable"}))
    gateway = OpenAIJudge("gpt-6.3-astra", client=fake)
    atomic = AtomicJudge(None, gateway.model, gateway=gateway)
    assert atomic.refusal("weather?", "Unavailable").abstains
    adapter = deepeval_adapter(gateway)
    assert adapter.generate("test")
    assert gateway.usage()["requests"] == 2


def test_unknown_model_requires_explicit_rates():
    with pytest.raises(ValueError, match="Unknown model price"):
        OpenAIJudge("other", client=Fake())
    assert OpenAIJudge("other", input_price=1, output_price=2, client=Fake()).input_price == 1
