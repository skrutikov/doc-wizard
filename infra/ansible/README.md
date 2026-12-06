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

## Phase 2: hardening

Keep a working SSH session open and ensure Contabo console recovery is available.
Use a dedicated passphrase-protected admin key with ssh-agent. From the local
controller, verify a fresh login using only that key and passwordless sudo:

```bash
ssh -i ~/.ssh/docwizard_admin -o IdentitiesOnly=yes -o BatchMode=yes docadmin@SERVER_IP 'sudo -n id -u'
```

Expected output: `0`. Then from `infra/ansible` in the active virtual environment:

```bash
ansible-playbook -i inventory.ini harden.yml -u docadmin --private-key ~/.ssh/docwizard_admin -e confirm_hardening=true
```

The playbook permits SSH before enabling UFW, validates SSH configuration before
reloading (restores the changed drop-in if validation fails), reconnects, and
sets up a 4 GiB swapfile if no other swap is active. It configures Docker's local
logging driver for new containers (20 MB x 3 files), preserving unrelated daemon
settings and refusing to change them while containers are running.
Keep the existing SSH session open until a separate fresh login succeeds.
UFW does not necessarily filter Docker-published ports: keep application port
bindings on 127.0.0.1 and never publish Ollama. Existing UFW rules are not erased.
Only SSH is intended to be externally accessible at this stage on a fresh host.
No HTTP/HTTPS ports are opened. The provider firewall is managed separately.
Swap is an emergency buffer, not additional fast model memory.

Run again to verify configuration convergence. The SSH reload and reconnect are
deliberate each time. If SSH fails after reload, use the existing open session
or provider console to inspect `/etc/ssh/sshd_config.d/00-docwizard-hardening.conf`,
validate with `sudo sshd -t`, and reload `sudo systemctl reload ssh` after correction.

## Phase 3: authenticated HTTPS reverse proxy

First deploy the Compose stack and verify `http://127.0.0.1:8081/api/` on
the VPS. Set the DNS A record for the site to the VPS IPv4 address. Do not
publish backend or Ollama ports. From the local controller (SSH agent loaded):

```bash
ansible-playbook -i inventory.ini publish.yml -u docadmin --private-key ~/.ssh/docwizard_admin -e confirm_publish=true
```

The playbook prompts privately for a separate website password and confirmation.
Use 16-72 printable ASCII characters, preferably a randomly generated password
from a password manager. The default website user is `demo`. Do not pass
passwords as CLI extra vars or commit them. Ansible hashes the password on
the server and stores only the bcrypt hash in the Caddyfile (root:caddy 0640).
Rerunning rotates the hash and reloads Caddy; enter the intended password again.
Caddy is installed from its official signed APT repository and runs as a host
systemd service. This initial playbook owns the entire single-site Caddyfile;
it creates backups, and must be adapted before hosting additional sites.
It limits request body size to 32 KB (not a request-rate limit), strips the
website Authorization header before proxying, and only opens TCP 80/443
after validating the authenticated configuration. Caddy obtains and renews
TLS certificates automatically. Ensure provider firewall permits TCP 80/443.

The playbook checks the HTTPS API returns 401 without credentials and 200 with
credentials, validating the public TLS certificate in both cases.
If TLS provisioning is delayed, inspect `sudo journalctl -u caddy -n 100 --no-pager`
and check DNS (including any unwanted AAAA record), network reachability and
`sudo ufw status`. Test from a separate client too. Keep this deployment
password-protected: request-rate limits, concurrency controls and production
authentication are not implemented by this playbook. Do not remove authentication
until abuse protection is implemented and tested.
