"""Score frozen captures with DeepEval; do not run the RAG model again."""
import argparse
from datetime import datetime, timezone
from evaluation.judge_validation import sha256, model_overlap, calibration_results
import json
import os
import sys
from importlib.metadata import version
from pathlib import Path
from statistics import mean

# Explicitly disable optional telemetry and remote evaluation features.
os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "1"
os.environ["DEEPEVAL_AUTO_TRACE"] = "0"
os.environ["DEEPEVAL_DISABLE_DOTENV"] = "1"

THRESHOLD = 0.7
REFUSAL = "refusal_correctness"


def metric_set(judge, row):
    from deepeval.metrics import (
        AnswerRelevancyMetric, FaithfulnessMetric, ContextualPrecisionMetric,
        ContextualRecallMetric, GEval,
    )
    from deepeval.test_case import SingleTurnParams as P
    common = {"model": judge, "threshold": THRESHOLD, "async_mode": False}
    correctness = GEval(
        name="Refusal correctness" if row["case"].get("refusal") else "Answer correctness",
        evaluation_steps=[
            "Compare the actual output with the expected output and input.",
            "For an unanswerable question, reward an explicit refusal without invented facts; penalize answering from outside knowledge.",
            "For answerable questions, penalize missing required facts, incorrect referents, unjustified refusals, contradictions, or failure to provide a specifically requested format.",
            "Accept equivalent paraphrases; do not require exact wording."
        ],
        evaluation_params=[P.INPUT, P.ACTUAL_OUTPUT, P.EXPECTED_OUTPUT], **common,
    )
    if row["case"].get("refusal"):
        return [(REFUSAL, correctness)]
    metrics = [("correctness", correctness), ("answer_relevancy", AnswerRelevancyMetric(eval_mode="llm", **common))]
    # Empty retrieval means recall=0 for answerable questions; faithfulness and
    # ranking precision are undefined, not artificially perfect.
    if row["retrieval_context"]:
        metrics.extend([
            ("faithfulness", FaithfulnessMetric(eval_mode="llm", **common)),
            ("contextual_precision", ContextualPrecisionMetric(eval_mode="llm", **common)),
            ("contextual_recall", ContextualRecallMetric(eval_mode="llm", **common)),
        ])
    return metrics


def make_test_case(row):
    from deepeval.test_case import LLMTestCase
    case = row["case"]
    return LLMTestCase(
        input=case.get("resolved_question", case["question"]),
        expected_output=case["expected"],
        actual_output=row["actual_output"],
        retrieval_context=row["retrieval_context"],
    )


def evaluate_row(row, judge, atomic=None):
    metrics = {}
    if not row["case"].get("refusal") and not row["retrieval_context"]:
        metrics["contextual_recall"] = {"score": 0.0, "passed": False, "reason": "No retrieved passages"}
        for name in ("faithfulness", "contextual_precision"):
            metrics[name] = {"score": None, "skipped": "No retrieved passages"}
    test_case = make_test_case(row)
    for name, metric in metric_set(judge, row):
        if atomic is not None and name in ("correctness", "faithfulness", "contextual_recall", REFUSAL):
            continue
        try:
            # Keep verbose metric output with other diagnostics.
            from contextlib import redirect_stdout
            with redirect_stdout(sys.stderr):
                metric.measure(test_case)
            score = float(metric.score)
            if not 0 <= score <= 1:
                raise ValueError("Metric score outside [0,1]")
            metrics[name] = {"score": score, "passed": bool(metric.is_successful()),
                             "reason": str(metric.reason or "")}
        except Exception as exc:
            metrics[name] = {"score": None, "error": f"{type(exc).__name__}: {exc}"}
    if atomic is not None:
        from evaluation.atomic_judge import evaluate_atomic
        metrics.update(evaluate_atomic(row, atomic))
    return {**row, "metrics": metrics}


def summarize(rows):
    names = sorted({n for row in rows for n in row["metrics"]})
    result = {}
    for name in names:
        records = [row["metrics"][name] for row in rows if name in row["metrics"]]
        values = [m["score"] for m in records if m["score"] is not None]
        result[name] = {"mean": round(mean(values), 4) if values else None,
                        "scored": len(values), "applicable": len(records),
                        "passed": sum(m.get("passed") is True for m in records),
                        "errors": sum("error" in m for m in records)}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--output", type=Path, required=True, help="Write the JSON report directly to this file")
    parser.add_argument("--provider", choices=("ollama", "openai"), default="ollama")
    parser.add_argument("--judge", default=None)
    parser.add_argument("--reasoning-effort", choices=("low", "medium", "high", "xhigh", "max"), default="medium")
    parser.add_argument("--max-usd", type=float, default=10.0)
    parser.add_argument("--max-calls", type=int, default=200)
    parser.add_argument("--max-output-tokens", type=int, default=4096)
    parser.add_argument("--input-price", type=float, help="Override USD per million input tokens")
    parser.add_argument("--output-price", type=float, help="Override USD per million output tokens")
    parser.add_argument("--protocol", choices=("deepeval", "atomic"), default="deepeval")
    parser.add_argument("--source-run", help="Original capture ID when rescoring")
    parser.add_argument("--allow-agent-judge-overlap", action="store_true",
                        help="Explicitly reproduce historical agent/judge overlap")
    args = parser.parse_args()
    raw_capture = args.capture.read_bytes()
    data = json.loads(raw_capture)
    gateway = None
    atomic = None
    if args.provider == "openai":
        from evaluation.openai_judge import OpenAIJudge, DEFAULT_MODEL, deepeval_adapter
        args.judge = args.judge or DEFAULT_MODEL
        overlaps = model_overlap(data, args.judge, "__no_local_digest__")
        if overlaps:
            raise SystemExit("Use an independent judge")
        gateway = OpenAIJudge(args.judge, args.reasoning_effort, args.max_calls,
                              args.max_usd, args.max_output_tokens, args.input_price, args.output_price)
        judge = deepeval_adapter(gateway)
        if args.protocol == "atomic":
            from evaluation.atomic_judge import AtomicJudge
            atomic = AtomicJudge(None, args.judge, gateway=gateway)
    else:
        from ollama import Client
        from deepeval.models import OllamaModel
        args.judge = args.judge or os.getenv("EVAL_JUDGE_MODEL", "qwen2.5:7b")
        base = os.getenv("OLLAMA_API_SERVER_URL", "http://ollama:11434")
        models = Client(host=base).list().models
        digest = next((m.digest for m in models if m.model in (args.judge, args.judge + ":latest")), None)
        if not digest:
            raise SystemExit(f"Judge model {args.judge} not installed; pull it first")
        overlaps = model_overlap(data, args.judge, digest)
        if "generation-or-embedding" in overlaps:
            raise SystemExit("Use a judge different from the RAG models")
        if "agent" in overlaps and not args.allow_agent_judge_overlap:
            raise SystemExit("Judge equals the agent model; choose another judge or explicitly allow overlap")
        judge = OllamaModel(model=args.judge, base_url=base, temperature=0,
                            generation_kwargs={"num_ctx": 8192})
        if args.protocol == "atomic":
            from evaluation.atomic_judge import AtomicJudge
            atomic = AtomicJudge(Client(host=base, timeout=300), args.judge)
    rows = []
    for row in data["cases"]:
        print(f"Score {row['repeat']}: {row['case']['id']}", file=sys.stderr, flush=True)
        rows.append(evaluate_row(row, judge, atomic))
    summary = summarize(rows)
    judge_metadata = (gateway.metadata() if gateway is not None else
                      {"provider": "ollama", "model": args.judge, "digest": digest, "temperature": 0, "num_ctx": 8192})
    report = {**data, "judge": judge_metadata,
              "deepeval": version("deepeval"), "threshold": THRESHOLD,
              "cases": rows, "summary": summary,
              "capture_sha256": sha256(raw_capture),
              "scored_at": datetime.now(timezone.utc).isoformat(),
              "evaluator": {"protocol": "deepeval-original-metrics-v1",
                            "score_source_sha256": sha256(Path(__file__).read_bytes()),
                            "validation_source_sha256": sha256(Path(__file__).with_name("judge_validation.py").read_bytes()),
                            "agent_judge_overlap": "agent" in overlaps}}
    if atomic is not None:
        from evaluation import atomic_judge as a
        report["evaluator"].update(
            protocol=a.PROTOCOL,
            atomic_source_sha256=sha256(Path(a.__file__).read_bytes()),
            rubric_sha256=sha256(a.RUBRIC.read_bytes()),
            pydantic=version("pydantic"),
            max_output=gateway.max_output if gateway is not None else a.MAX_OUTPUT,
            max_attempts=a.MAX_ATTEMPTS,
            retained_deepeval_metrics=["answer_relevancy", "contextual_precision"],
        )
    if gateway is not None:
        report["judge_usage"] = gateway.usage()
        report["evaluator"].update(
            openai_sdk=version("openai"),
            provider_source_sha256=sha256(Path(__file__).with_name("openai_judge.py").read_bytes()),
        )
        print("OpenAI usage:", json.dumps(report["judge_usage"]), file=sys.stderr)
    elif atomic is not None:
        report["evaluator"]["ollama_client"] = version("ollama")
    if args.source_run:
        report["source_run"] = args.source_run
    if data.get("kind") == "judge-calibration":
        report["calibration"] = calibration_results(data, rows)
        for pair in report["calibration"]["pairs"]:
            print(f"Calibration {pair['metric']} {pair['good']} vs {pair['bad']}: "
                  f"{pair['good_score']} / {pair['bad_score']} "
                  f"({'PASS' if pair['passed'] else 'FAIL'})", file=sys.stderr)
        for check in report["calibration"].get("checks", []):
            print(f"Calibration {check['metric']} {check['case']}: {check['score']} "
                  f"(expected {check['min']}..{check['max']}; "
                  f"{'PASS' if check['passed'] else 'FAIL'})", file=sys.stderr)
    # Never use stdout as a data transport: DeepEval and its dependencies may
    # print progress, ANSI sequences or other messages outside metric.measure().
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    for name, result in summary.items():
        print(f"{name}: {result['mean']} ({result['scored']}/{result['applicable']} scored, {result['errors']} errors)", file=sys.stderr)
    if (any(m["errors"] for m in summary.values()) or not report.get("calibration", {}).get("passed", True)
            or (gateway is not None and gateway.stopped)):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
