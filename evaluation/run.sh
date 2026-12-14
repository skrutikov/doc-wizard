#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# -lt 2 ]]; then
    echo "Usage: $0 capture|score|rescore|calibrate|calibrate-atomic RUN_NAME [options]" >&2
    exit 2
fi
phase="$1"; name="$2"; shift 2
[[ "$name" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]*$ ]] || { echo "Invalid run name" >&2; exit 2; }
mkdir -p evaluation/results
if [[ "$phase" == capture ]]; then
    output="evaluation/results/$name.capture.json"
    [[ ! -e "$output" ]] || { echo "Capture already exists: $output" >&2; exit 2; }
    temp="$(mktemp evaluation/results/.capture.XXXXXX)"
    trap 'rm -f "$temp"' EXIT
    # Capture the exact checked-out RAG source, not a possibly stale image copy.
    git diff --quiet HEAD -- backend/src evaluation || { echo "Commit RAG/evaluation changes before capture" >&2; exit 2; }
    docker compose run --rm --no-deps -T \
        -e EVAL_GIT_COMMIT="$(git rev-parse HEAD)" \
        -v "$PWD/evaluation:/app/evaluation:ro" \
        -v "$PWD/backend/src:/app/src:ro" \
        backend python -m evaluation.capture "$@" > "$temp"
    mv "$temp" "$output"
elif [[ "$phase" == score || "$phase" == rescore || "$phase" == calibrate || "$phase" == calibrate-atomic ]]; then
    input="evaluation/results/$name.capture.json"
    extra=()
    secret_env=()
    default_judge=qwen2.5:14b
    provider=ollama
    previous=""
    for arg in "$@"; do
        if [[ "$previous" == --provider ]]; then provider="$arg"; fi
        if [[ "$arg" == --provider=* ]]; then provider="${arg#--provider=}"; fi
        previous="$arg"
    done
    if [[ "$provider" == openai ]]; then
        default_judge=gpt-6.3-astra
        secret_env=(-e OPENAI_API_KEY)
    fi
    if [[ "$phase" == rescore ]]; then
        source="$name"
        [[ $# -ge 1 ]] || { echo "Usage: $0 rescore SOURCE_RUN NEW_RUN [--judge MODEL]" >&2; exit 2; }
        name="$1"; shift
        [[ "$name" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]*$ && "$name" != "$source" ]] || { echo "Use a fresh destination run name" >&2; exit 2; }
        extra=(--source-run "$source" --judge "$default_judge")
    elif [[ "$phase" == calibrate ]]; then
        input="evaluation/judge_calibration.json"
        extra=(--judge "$default_judge")
    elif [[ "$phase" == calibrate-atomic ]]; then
        input="evaluation/judge_calibration_atomic.json"
        extra=(--judge "$default_judge" --protocol atomic)
    fi
    if [[ "$provider" == openai && -z "${OPENAI_API_KEY:-}" ]]; then
        echo "Set OPENAI_API_KEY before selecting OpenAI" >&2; exit 2
    fi
    [[ -f "$input" ]] || { echo "Capture missing: $input" >&2; exit 2; }
    output="evaluation/results/$name.report.json"
    [[ ! -e "$output" ]] || { echo "Report already exists: $output" >&2; exit 2; }
    temp="$(mktemp evaluation/results/.report.XXXXXX)"
    trap 'rm -f "$temp"' EXIT
    # Preserve the report even when a judge metric fails; never count errors as zero.
    status=0
    # Mount a dedicated writable temporary file. Console output stays on the
    # terminal; only the Python JSON writer can populate the report file.
    docker compose -f docker-compose.yml -f evaluation/compose.yml run --rm --no-deps -T --build \
        "${secret_env[@]}" -v "$PWD/$temp:/tmp/docwizard-report.json:rw" judge \
        python -m evaluation.score "/app/$input" "${extra[@]}" "$@" \
        --output /tmp/docwizard-report.json || status=$?
    if [[ "$status" == 0 || "$status" == 2 ]] && [[ -s "$temp" ]] &&
        python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert "summary" in d and "cases" in d' "$temp"; then
        mv "$temp" "$output"
    elif [[ "$status" == 0 ]]; then
        echo "Invalid JSON report" >&2; exit 1
    fi
    if [[ "$status" != 0 ]]; then
        echo "Scoring failed, has metric errors, or calibration failed (exit $status). Inspect the report if present." >&2
        exit "$status"
    fi
else
    echo "Unknown phase: $phase" >&2
    exit 2
fi
echo "Saved $output"
