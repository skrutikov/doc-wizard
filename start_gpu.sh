#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(realpath "${BASH_SOURCE[0]}")")"

# One command on GPU and CPU machines. The override stays internal.
# GPU_MODE=auto (default), cpu, or gpu. --cpu / --gpu remain convenient overrides.
mode="${GPU_MODE:-auto}"
case "${1:-}" in
  --gpu) mode=gpu ;;
  --cpu) mode=cpu ;;
  "") ;;
  *) echo "Usage: ./start_gpu.sh [--cpu|--gpu] (or GPU_MODE=auto|cpu|gpu)" >&2; exit 2 ;;
esac
case "$mode" in
  auto|cpu|gpu) ;;
  *) echo "Invalid GPU_MODE: $mode (expected auto, cpu, or gpu)" >&2; exit 2 ;;
esac

compose_files=(-f docker-compose.yml)
gpu_detected=false
if [ "$mode" != cpu ]; then
  # Check Docker GPU passthrough, not just the host's NVIDIA driver. The
  # existing Ollama image contains the runtime required by the final service.
  # A timeout avoids stalling startup on broken Docker GPU initialization.
  echo "Checking NVIDIA GPU availability in Docker..."
  if timeout 45 docker run --rm --gpus all --entrypoint nvidia-smi ollama/ollama:latest -L >/dev/null 2>&1; then
    gpu_detected=true
    compose_files+=(-f docker-compose.gpu.yml)
    echo "NVIDIA GPU accessible to Docker: Ollama GPU acceleration enabled."
  elif [ "$mode" = gpu ]; then
    echo "GPU requested but Docker cannot access NVIDIA GPU. Check GPU container support." >&2
    exit 1
  else
    echo "No Docker-accessible NVIDIA GPU detected; using portable CPU mode."
  fi
else
  echo "CPU mode requested."
fi

# Recreate running Ollama with the selected GPU reservation, if necessary.
# Never remove named volumes; downloaded language models remain cached.
docker compose "${compose_files[@]}" up --build -d

printf '\nDocWizard started (Ollama: %s):\n' "$([ "$gpu_detected" = true ] && echo GPU || echo CPU)"
printf '  Frontend: http://localhost:8081/\n'
printf '  Backend:  http://localhost:5001/\n'
printf '  API docs: http://localhost:5001/docs\n'
printf '\nModel downloads are cached in Docker volumes.\n'
