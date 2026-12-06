#!/usr/bin/env bash
# Run on the existing VPS from a trusted checkout, as the Docker administrator.
set -euo pipefail

test_rollback=false
if [[ "${1:-}" == "--test-rollback" ]]; then
    test_rollback=true
    shift
fi
if [[ $# != 1 || ! -f "$1" ]]; then
    echo "Usage: $0 [--test-rollback] RELEASE_MANIFEST.json" >&2
    exit 2
fi
manifest="$(realpath "$1")"
cd "$(dirname "$(realpath "${BASH_SOURCE[0]}")")/../.."
state=.docwizard-release.json
exec 9>"${DOCWIZARD_DEPLOY_LOCK:-/run/lock/docwizard-deploy.lock}"
flock -n 9 || { echo "Another deployment is running" >&2; exit 1; }

# Snapshot the input under the deployment lock and validate before using it.
candidate="$(mktemp)"
trap 'rm -f "$candidate"' EXIT
cp "$manifest" "$candidate"
release_values="$(python3 deployment/scripts/release_manifest.py env "$candidate")"
release_commit="$(head -n 1 <<< "$release_values")"

compose_release() (
    local values
    values="$(python3 deployment/scripts/release_manifest.py env "$1")" || exit 1
    shift
    local -a fields
    mapfile -t fields <<< "$values"
    export DOCWIZARD_BACKEND_IMAGE="${fields[1]}"
    export DOCWIZARD_FRONTEND_IMAGE="${fields[2]}"
    export DOCWIZARD_INGEST_IMAGE="${fields[3]}"
    docker compose -f docker-compose.yml -f docker-compose.prod.yml "$@"
)
health() {
    local i api page
    for i in $(seq 1 60); do
        if api="$(curl -fs --max-time 5 http://127.0.0.1:8081/api/)" &&
           [[ "$api" == *'"status":"ok"'* ]] &&
           page="$(curl -fs --max-time 5 http://127.0.0.1:8081/)" &&
           [[ "$page" == *DocWizard* ]]; then
            return 0
        fi
        sleep 2
    done
    return 1
}

if [[ -f "$state" ]]; then
    python3 deployment/scripts/release_manifest.py env "$state" >/dev/null
fi
if $test_rollback; then
    [[ -f "$state" ]] || { echo "A successful release is required for a rollback test" >&2; exit 1; }
    if [[ "$(python3 deployment/scripts/release_manifest.py env "$state")" == "$release_values" ]]; then
        echo "Use a different release for the rollback test" >&2; exit 1
    fi
fi

# Pull every application image by digest before touching running containers.
compose_release "$candidate" config --quiet
compose_release "$candidate" pull backend frontend knowledge-init

candidate_healthy=false
if compose_release "$candidate" up -d --no-build --pull never && health; then
    candidate_healthy=true
    if ! $test_rollback; then
        if [[ -f "$state" ]] && [[ "$(python3 deployment/scripts/release_manifest.py env "$state")" != "$release_values" ]]; then
            cp "$state" .docwizard-previous-release.json.tmp
            mv .docwizard-previous-release.json.tmp .docwizard-previous-release.json
        fi
        cp "$candidate" "$state.tmp"
        mv "$state.tmp" "$state"
        echo "Deployment verified: $release_commit"
        exit 0
    fi
    echo "Rollback test: candidate is healthy; simulating a failed deployment verification" >&2
fi

echo "Deployment failed; restoring previous application images" >&2
compose_release "$candidate" ps >&2 || true
if [[ -f "$state" ]]; then
    if compose_release "$state" pull backend frontend knowledge-init &&
       compose_release "$state" up -d --no-build --pull never && health; then
        echo "Restored previous digest-pinned release" >&2
        if $test_rollback && $candidate_healthy; then
            echo "Rollback test passed"
            exit 0
        fi
    else
        echo "Rollback failed; inspect Compose services" >&2
    fi
else
    # First migration from the manually built Compose stack.
    if docker compose -f docker-compose.yml up -d --no-build --pull never && health; then
        echo "Restored locally built stack" >&2
    else
        echo "No verified release available; restore the original Compose deployment manually" >&2
    fi
fi
exit 1
