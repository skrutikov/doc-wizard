#!/usr/bin/env bash
# Run on the local machine; Ctrl+C closes the foreground tunnel.
set -euo pipefail
if [[ $# != 1 || "$1" == -* ]]; then
    echo "Usage: $0 SERVER_IP_OR_HOSTNAME" >&2
    exit 2
fi
key="${DOCWIZARD_SSH_KEY:-$HOME/.ssh/docwizard_admin}"
port="${DOCWIZARD_LOCAL_PORT:-8082}"
echo "DocWizard: http://localhost:$port (Ctrl+C to close)"
exec ssh -i "$key" -o IdentitiesOnly=yes -o ExitOnForwardFailure=yes \
    -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
    -N -L "127.0.0.1:$port:127.0.0.1:8081" "docadmin@$1"
