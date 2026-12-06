#!/usr/bin/env bash
# Run on the existing VPS from a trusted checkout, as the Docker administrator.
set -euo pipefail
cd "$(dirname "$(realpath "${BASH_SOURCE[0]}")")/.."

if [[ $# != 1 || ! "$1" =~ ^[0-9a-f]{40}$ ]]; then
    echo "Usage: $0 FULL_COMMIT_SHA" >&2
    exit 2
fi
release="$1"
state=.docwizard-release
exec 9>.docwizard-deploy.lock
flock -n 9 || { echo "Another deployment is running" >&2; exit 1; }

compose_release() {
    local tag="$1"
    shift
    DOCWIZARD_IMAGE_TAG="$tag" docker compose -f docker-compose.yml -f docker-compose.prod.yml "$@"
}
health() {
    local i
    for i in $(seq 1 60); do
        if curl -fsS --max-time 5 http://127.0.0.1:8081/api/ | grep -q '"status":"ok"' &&
           curl -fsS --max-time 5 http://127.0.0.1:8081/ | grep -q DocWizard; then
            return 0
        fi
        sleep 2
    done
    return 1
}
previous=""
if [[ -f "$state" ]]; then
    read -r previous < "$state"
    if [[ ! "$previous" =~ ^[0-9a-f]{40}$ ]]; then
        echo "Invalid previous release in $state" >&2
        exit 1
    fi
fi

# Pull all release images before touching running containers.
compose_release "$release" config --quiet
compose_release "$release" pull backend frontend knowledge-init

if compose_release "$release" up -d --no-build --pull never && health; then
    printf '%s\n' "$release" > "$state.tmp"
    mv "$state.tmp" "$state"
    echo "Deployment verified: $release"
    exit 0
fi

echo "Deployment failed; restoring previous application images" >&2
compose_release "$release" ps >&2 || true
if [[ -n "$previous" ]]; then
    if compose_release "$previous" up -d --no-build --pull never && health; then
        echo "Restored $previous" >&2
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
