#!/usr/bin/env bash
# Run on the local machine with Ansible installed and the SSH agent loaded.
set -euo pipefail

usage() {
    echo "Usage: $0 bootstrap|harden|publish|cd [ANSIBLE_EXTRA_ARGS...]"
}
if [[ $# -lt 1 ]]; then usage >&2; exit 2; fi
phase="$1"
shift
case "$phase" in
    -h|--help) usage; exit 0 ;;
    bootstrap|harden|publish|cd) ;;
    *) usage >&2; exit 2 ;;
esac
repo_root="$(cd -- "$(dirname -- "$0")/../.." && pwd)"
cd "$repo_root/deployment/ansible"
key="${DOCWIZARD_SSH_KEY:-$HOME/.ssh/docwizard_admin}"
inventory="${DOCWIZARD_INVENTORY:-inventory.ini}"
[[ -r "$inventory" ]] || { echo "Missing inventory: $inventory" >&2; exit 1; }
[[ -r "$key" ]] || { echo "Missing SSH key: $key" >&2; exit 1; }
command -v ansible-playbook >/dev/null || { echo "Activate the Ansible virtual environment first." >&2; exit 1; }
common=(-i "$inventory" --private-key "$key")
case "$phase" in
    bootstrap)
        ansible-playbook bootstrap.yml "${common[@]}" -u root \
            -e "admin_public_key_file=$key.pub" "$@"
        ;;
    harden)
        ansible-playbook harden.yml "${common[@]}" -u docadmin "$@"
        ;;
    publish)
        ansible-playbook publish.yml "${common[@]}" -u docadmin "$@"
        ;;
    cd)
        ansible-playbook enable-cd.yml "${common[@]}" -u docadmin "$@"
        ;;
esac
