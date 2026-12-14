#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export LLMOPS_UID="$(id -u)" LLMOPS_GID="$(id -g)"
compose=(docker compose -f llmops/compose.yml)
case "${1:-}" in
  up)
    shift
    "${compose[@]}" up -d --build --wait mlflow "$@"
    echo "MLflow: http://localhost:5002"
    ;;
  import)
    shift
    "${compose[@]}" run --rm -T importer "$@"
    ;;
  trace-on)
    shift
    "${compose[@]}" up -d --wait mlflow
    docker compose -f docker-compose.yml -f llmops/backend.compose.yml up -d --no-deps --build backend "$@"
    ;;
  trace-off)
    shift
    docker compose -f docker-compose.yml up -d --no-deps --build backend "$@"
    ;;
  down)
    shift
    "${compose[@]}" down "$@"
    ;;
  logs)
    shift
    "${compose[@]}" logs "$@" mlflow
    ;;
  *)
    echo "Usage: $0 up|import [--run NAME] [--with-reports]|trace-on|trace-off|down|logs" >&2
    exit 2
    ;;
esac
