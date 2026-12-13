"""Record evaluation summaries and regenerate the GitHub tuning log and SVG."""
import argparse
import hashlib
import json
import math
from datetime import datetime, timezone
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / "evaluation/history.json"
DOC = ROOT / "docs/RAG_TUNING.md"
CHART = ROOT / "docs/charts/rag-scores.svg"
METRICS = (
    ("answer_relevancy", "Answer relevancy"),
    ("refusal_correctness", "Refusal correctness"),
    ("faithfulness", "Faithfulness"),
    ("contextual_precision", "Contextual precision"),
    ("contextual_recall", "Contextual recall"),
    ("correctness", "Correctness"),
)
PROVENANCE_KEYS = (
    "git_commit", "dataset_sha256", "index_sha256", "corpus_id", "chunk_version",
    "models", "judge", "deepeval", "top_k", "min_similarity", "repeat",
    "neighbor_window", "max_context_chunks", "retrieval_strategy", "hybrid_parameters",
    "rag_source_sha256", "captured_at", "rag_mode", "agent_parameters",
)


def render_svg(runs):
    """Fixed 0–1 scale; each run gets a row per metric, with exact labels."""
    n = len(runs)
    # Display the most recent five runs; the Markdown table retains all runs.
    visible = runs[-5:]
    colors = ["#94a3b8", "#64748b", "#477e9e", "#326d96", "#137c72"]
    palette = colors[-len(visible):]
    w, left, span = 850, 213, 540
    threshold = visible[-1]["threshold"]
    top = 108 + 28 * ((len(visible) - 1) // 3)
    band = 22 * len(visible) + 35
    h = top + len(METRICS) * band + 66
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-labelledby="title desc">',
        '<title id="title">DocWizard RAG evaluation scores</title>',
        '<desc id="desc">Per-metric mean judge scores on a fixed zero to one scale; dashed line is the latest run threshold. Numerical values are also in the tuning log.</desc>',
        f'<rect width="{w}" height="{h}" rx="16" fill="#f8fafc"/>',
        '<g font-family="system-ui, -apple-system, sans-serif">',
        '<text x="28" y="37" font-size="22" font-weight="700" fill="#172b3b">RAG evaluation</text>',
        f'<text x="28" y="61" font-size="13" fill="#536679">{n} recorded run{"s" if n != 1 else ""} · Mean judge scores (0–1)</text>',
    ]
    for i, (run, color) in enumerate(zip(visible, palette)):
        x, y = 28 + (i % 3) * 260, 82 + (i // 3) * 28
        label = run["id"][:24]
        parts.append(f'<rect x="{x}" y="{y-10}" width="12" height="12" rx="3" fill="{color}"/>')
        parts.append(f'<text x="{x+19}" y="{y}" font-size="12" fill="#334155">{escape(label)}</text>')
    for i in range(5):
        x = left + span * i / 4
        parts.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top-8}" y2="{h-44}" stroke="#dbe4eb" stroke-width="1"/>')
        parts.append(f'<text x="{x:.1f}" y="{h-22}" text-anchor="middle" font-size="12" fill="#64748b">{i/4:g}</text>')
    for i, (key, label) in enumerate(METRICS):
        y = top + i * band
        parts.append(f'<text x="28" y="{y+14}" font-size="14" font-weight="600" fill="#334155">{label}</text>')
        for j, (run, color) in enumerate(zip(visible, palette)):
            v = run["metrics"].get(key, {}).get("mean")
            yy = y + j * 22
            parts.append(f'<rect x="{left}" y="{yy}" width="{span}" height="15" rx="4" fill="#e7edf2"/>')
            if v is not None:
                parts.append(f'<rect x="{left}" y="{yy}" width="{span*v:.2f}" height="15" rx="4" fill="{color}"/>')
                parts.append(f'<text x="{left+span*v+9:.2f}" y="{yy+12}" font-size="12" font-weight="600" fill="#334155">{v:.4f}</text>')
            else:
                parts.append(f'<text x="{left+9}" y="{yy+12}" font-size="12" fill="#64748b">n/a</text>')
    x = left + span * threshold
    parts.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top-10}" y2="{h-44}" stroke="#b45309" stroke-dasharray="5 4" stroke-width="1.5"/>')
    parts.append(f'<text x="{x:.1f}" y="{h-49}" text-anchor="middle" fill="#92400e" font-size="11">Threshold {threshold:.2f}</text>')
    parts.append("</g></svg>")
    return "\n".join(parts) + "\n"


def md(text):
    return str(text).replace("|", r"\|").replace("\n", " ")


def render_markdown(runs):
    out = ["# RAG tuning log", "",
           "Track one controlled change at a time against the same NIST dataset and judge.",
           "", "![RAG evaluation score comparison](charts/rag-scores.svg)", "",
           "## Experiment history", "",
           "| Run | Change | " + " | ".join(label for _, label in METRICS) + " |",
           "|---|---|" + "---:|" * len(METRICS)]
    for run in runs:
        scores = [run["metrics"].get(key, {}).get("mean") for key, _ in METRICS]
        out.append("| " + " | ".join([md(run["id"]), md(run["change"])] +
                   [f"{v:.4f}" if v is not None else "n/a" for v in scores]) + " |")
    out += ["", "Scores are mean judge scores, not percentages of correct answers. The chart shows at most the latest five runs; the table retains every run.",
            "", "## Run notes", ""]
    for run in runs:
        out += [f"### {run['id']} — {run['date']}", "", run["change"], "", run["notes"], "",
                f"- Provenance: {run['provenance']}.",
                f"- Threshold: {run['threshold']:.2f}.",
                "- Metric evaluations: " + str(sum(m["scored"] for m in run["metrics"].values())) +
                "; errors: " + str(sum(m["errors"] for m in run["metrics"].values())) + "."]
        if any(m["scored"] != m["applicable"] for m in run["metrics"].values()):
            out.append("- Metric coverage: " + ", ".join(f"{key} {m['scored']}/{m['applicable']}" for key, m in run["metrics"].items()) + ".")
        if run.get("git_commit"):
            out.append(f"- Capture commit: `{run['git_commit']}`.")
        if run.get("dataset_sha256"):
            out.append(f"- Dataset SHA-256: `{run['dataset_sha256']}`.")
        if run.get("judge"):
            out.append(f"- Judge: `{run['judge']['model']}`.")
        if "neighbor_window" in run:
            out.append(f"- Neighbour window: {run['neighbor_window']}; context chunk cap: {run['max_context_chunks']}.")
        if run.get("comparison_warning"):
            out.append("- Comparison caveat: " + run["comparison_warning"])
        out.append("")
    if {"v3", "v4"}.issubset({run["id"] for run in runs}):
        out += ["## Retrieval strategy decision","","**Selected default: V3 (dense retrieval).** Keep V1 neighbouring-chunk expansion, V2 grounded synthesis prompt and V3 shared follow-up resolution. V4 (hybrid BM25 + RRF) remains available as an opt-in experiment.","","Compared with V3, V4 increased mean answer relevancy from 0.9633 to 1.0000, but reduced faithfulness (0.9207 to 0.7700), contextual precision (0.8472 to 0.7867), contextual recall (1.0000 to 0.9000) and correctness (0.7700 to 0.7600). Refusal correctness was unchanged at 0.9000. The service-model comparison retrieved list-of-figures entries instead of explanatory passages. These observations motivate keeping dense retrieval as the default rather than assuming hybrid search is superior.","","The decision is provisional: each version has only one run on 12 development questions, and the local judge has produced inconsistent assessments. Historical scores and provenance remain unchanged; this configuration change restores the V3 ranking rather than claiming a new measured improvement.","","Use `RETRIEVAL_STRATEGY=dense` (default) or `RETRIEVAL_STRATEGY=hybrid` for future experiments. V5 agentic retrieval should start from dense mode.",""]
    if any(run["id"] == "v5" for run in runs):
        out += ["## Agentic retrieval decision (V5 → V5b)","","V5 recorded 0.7400 correctness versus V3's 0.7700. In its 12-case capture, the planner stalled on nine answerable cases and exhausted its budget on one; two out-of-scope cases skipped planning. Only one of 39 newly retrieved passages reached generation. Median substantive response time was 4.89 s versus V3's 2.02 s on the local GPU machine.","","V5b separates search decisions from a dedicated final evidence selector. The entire bounded pool is available to selection, including newly discovered passages. This avoids silently truncating the pool to the original six passages. The same models and initial retrieval are retained for the next experiment. Classic V3 remains the production default; V5b has not yet been measured.",""]
    out += ["## Experiment roadmap", "",
            "| Iteration | Change | Hypothesis | Status |", "|---|---|---|---|",
            "| V1 | Neighbouring-chunk expansion | Improve contextual recall | " + ("Measured" if any(r["id"] == "v1" for r in runs) else "Planned") + " |",
            "| V2 | Explicitly permit synthesis in the generation prompt | Improve correctness | " + ("Measured" if any(r["id"] == "v2" for r in runs) else "Planned") + " |",
            "| V3 | Pass the resolved follow-up question to generation | Improve follow-up correctness | " + ("Measured" if any(r["id"] == "v3" for r in runs) else "Planned") + " |",
            "| V4 | Hybrid retrieval | Improve ranking and evidence coverage | " + ("Measured" if any(r["id"] == "v4" for r in runs) else "Planned") + " |",
            "| V5 | Agentic RAG | Measure whether adaptive retrieval helps | " + ("Measured" if any(r["id"] == "v5" for r in runs) else "Planned") + " |",
            "| V5b | Separate search planning and evidence selection | Use useful new evidence within the same call budget | " + ("Measured" if any(r["id"] == "v5b" for r in runs) else "Implemented") + " |", "",
            "These are hypotheses, not measured improvements. Run the same evaluation after each change.",
            "", "## Record a run", "", "From the repository root:", "", "```bash",
            './evaluation/run.sh capture v1', './evaluation/run.sh score v1',
            'python3 -m evaluation.record_run v1 --change "Neighbouring-chunk expansion" --notes "Observed results and decision."',
            "```", "",
            "Commit `evaluation/history.json`, this log and the SVG together. Full captures and judge reports remain local and should be retained for later MLflow import. The initial console-only baseline can be enriched with its original report using `--replace`.", "",
            "Compare runs using the same dataset, judge configuration and metric version; preserve model digests and corpus/index fingerprints to explain changes. Do not select a production threshold from this small development dataset alone.", ""]
    return "\n".join(out)


def from_report(run_id, report_path, change, notes):
    raw = report_path.read_bytes()
    report = json.loads(raw)
    metrics = {}
    for key, _ in METRICS:
        m = report["summary"].get(key)
        if m is None:
            continue
        v = m["mean"]
        if v is not None and (not math.isfinite(v) or not 0 <= v <= 1):
            raise ValueError(f"Invalid metric: {key}")
        metrics[key] = {field: m[field] for field in ("mean", "scored", "applicable", "errors")}
    if not metrics:
        raise ValueError("No metrics in report")
    if any(m["errors"] for m in metrics.values()):
        raise ValueError("Judge errors; inspect report before recording")
    # Undefined metrics are allowed, but coverage must be visible and comparable.
    threshold = report["threshold"]
    if not 0 <= threshold <= 1:
        raise ValueError("Invalid threshold")
    return {"id": run_id, "date": report.get("captured_at", datetime.now(timezone.utc).isoformat())[:10],
            "change": change, "notes": notes, "provenance": "report",
            "report_sha256": hashlib.sha256(raw).hexdigest(),
            "threshold": threshold, "metrics": metrics,
            **{key: report[key] for key in PROVENANCE_KEYS if key in report}}


def comparison_warning(baseline, run):
    missing = [k for k in ("dataset_sha256", "judge", "deepeval", "repeat")
               if k not in baseline or k not in run]
    changed = [k for k in ("dataset_sha256", "judge", "deepeval", "repeat", "threshold", "index_sha256", "models", "top_k", "min_similarity")
               if k in baseline and k in run and baseline[k] != run[k]]
    counts_changed = any(baseline["metrics"].get(k, {}).get(field) !=
                         run["metrics"].get(k, {}).get(field)
                         for k, _ in METRICS for field in ("applicable", "scored"))
    warnings = []
    if missing:
        warnings.append("unverified baseline metadata: " + ", ".join(missing))
    if changed:
        warnings.append("changed evaluation settings: " + ", ".join(changed))
    if counts_changed:
        warnings.append("different metric coverage or denominators")
    return "; ".join(warnings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", nargs="?")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--change")
    parser.add_argument("--notes", default="")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--render", action="store_true", help="Regenerate files from history only")
    args = parser.parse_args()
    runs = json.loads(HISTORY.read_text())
    if not args.render:
        if not args.run or not args.change:
            parser.error("run and --change required unless using --render")
        import re
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", args.run):
            parser.error("Invalid run ID")
        report = args.report or ROOT / "evaluation/results" / (args.run + ".report.json")
        entry = from_report(args.run, report, args.change, args.notes)
        existing = next((i for i, r in enumerate(runs) if r["id"] == args.run), None)
        if existing is not None:
            if not args.replace:
                parser.error("Run already recorded; use --replace explicitly")
            runs[existing] = entry
        else:
            runs.append(entry)
        for run in runs[1:]:
            warning = comparison_warning(runs[0], run)
            if warning:
                run["comparison_warning"] = warning
            else:
                run.pop("comparison_warning", None)
        HISTORY.write_text(json.dumps(runs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    CHART.parent.mkdir(parents=True, exist_ok=True)
    CHART.write_text(render_svg(runs), encoding="utf-8")
    DOC.write_text(render_markdown(runs), encoding="utf-8")
    print("Updated docs/RAG_TUNING.md and docs/charts/rag-scores.svg")


if __name__ == "__main__":
    main()
