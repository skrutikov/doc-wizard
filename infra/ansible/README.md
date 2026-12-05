# Ubuntu VPS bootstrap

Phase 1 provisions a fresh Ubuntu 24.04 server. It installs Docker Engine from its official APT repository and creates a key-only administrator (`docadmin`). This administrator has passwordless sudo and therefore root-equivalent access; protect its private key with a passphrase. No deployment, public HTTP ports, firewall changes, or SSH authentication restrictions are applied yet.

## Controller (local WSL, not the VPS)

Use Python 3.11 or newer. Generate a dedicated Ed25519 key if it does not exist:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/docwizard_admin
ssh-add ~/.ssh/docwizard_admin
```

If no agent is running, first run `eval "$(ssh-agent -s)"`. Verify the server SSH host key fingerprint using the provider's trusted console before accepting it. Connect to the VPS with its initial root credentials, then install the public key using `ssh-copy-id -i ~/.ssh/docwizard_admin.pub root@SERVER_IP`. Never paste credentials into Git or chat.

From the repo root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r infra/ansible/requirements.txt
cd infra/ansible
cp inventory.example.ini inventory.ini
# Edit inventory.ini: replace 192.0.2.10 with the server IP
ansible -i inventory.ini vps -u root --private-key ~/.ssh/docwizard_admin -m ping
ansible-playbook -i inventory.ini bootstrap.yml -u root --private-key ~/.ssh/docwizard_admin -e "admin_public_key_file=$HOME/.ssh/docwizard_admin.pub"
```

Keep the original root SSH session open. From another terminal test:

```bash
ssh -i ~/.ssh/docwizard_admin docadmin@SERVER_IP
sudo -n docker compose version
sudo -n docker info
```

Only after verifying a fresh administrator login and sudo access should SSH password/root access be disabled and firewall rules enabled. Keep provider console recovery access available. Docker group membership is intentionally avoided. Do not expose Ollama or the backend directly. The current Compose services bind HTTP ports to loopback only; use an SSH tunnel for private tests. A reverse proxy, authentication, rate limiting, DNS and CI/CD deployment are subsequent steps.

The inventory is local and ignored by Git. CI checks the playbook syntax without accessing any VPS.
