# Infrastructure

Deploy DocWizard on Ubuntu 24.04 using Ansible, Docker Compose and Caddy.

## 1. Prepare the local machine

Requirements: a Linux/macOS shell, Python 3.11+, Git, OpenSSH and an Ubuntu 24.04 VPS with initial root SSH access.

Verify the server's SSH host fingerprint against the provider console:

```bash
# On the VPS console
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

On the local machine (replace `SERVER_IP` with the VPS address):

```bash
ssh-keygen -t ed25519 -f ~/.ssh/docwizard_admin
eval "$(ssh-agent -s)"
ssh-add ~/.ssh/docwizard_admin
ssh-copy-id -i ~/.ssh/docwizard_admin.pub root@SERVER_IP

git clone https://github.com/skrutikov/doc-wizard.git
cd doc-wizard
python3 -m venv .venv
source .venv/bin/activate
pip install -r infra/ansible/requirements.txt
cd infra/ansible
cp inventory.example.ini inventory.ini
```

Set `ansible_host` in `inventory.ini` to the VPS IP address.

Run the following Ansible commands from `infra/ansible` on the local machine. If deploying a non-default branch, check it out in both clones.

## 2. Bootstrap the VPS

`bootstrap.yml` creates the `docadmin` administrator with passwordless sudo, installs Docker and Compose, and enables automatic security updates.

```bash
ansible -i inventory.ini vps -u root --private-key ~/.ssh/docwizard_admin -m ping

ansible-playbook -i inventory.ini bootstrap.yml \
  -u root --private-key ~/.ssh/docwizard_admin \
  -e "admin_public_key_file=$HOME/.ssh/docwizard_admin.pub"
```

Verify the new administrator before hardening:

```bash
ssh -i ~/.ssh/docwizard_admin -o IdentitiesOnly=yes -o BatchMode=yes \
  docadmin@SERVER_IP 'sudo -n docker compose version'
```

## 3. Harden the VPS

`harden.yml` disables root and password SSH login, enables UFW with SSH access, configures 4 GiB of swap (if no other swap is active), and enables Docker log rotation.

Keep an existing SSH session open until a fresh `docadmin` login succeeds.

```bash
ansible-playbook -i inventory.ini harden.yml \
  -u docadmin --private-key ~/.ssh/docwizard_admin \
  -e confirm_hardening=true
```

## 4. Deploy DocWizard

From the local machine, connect to the VPS:

```bash
ssh -i ~/.ssh/docwizard_admin docadmin@SERVER_IP
```

On the VPS:

```bash
git clone https://github.com/skrutikov/doc-wizard.git
cd doc-wizard
sudo docker compose up -d --build
curl -fsS http://127.0.0.1:8081/api/
```

Expected API response: `{"status":"ok"}`.

To test privately, open a separate terminal on the local machine:

```bash
ssh -i ~/.ssh/docwizard_admin -N -L 8082:127.0.0.1:8081 docadmin@SERVER_IP
```

Open http://localhost:8082.

## 5. Configure DNS

Create a DNS A record pointing your application hostname to the VPS IP. For DocWizard, the hostname is `doc-wizard.krutikov.com`.

```bash
nslookup doc-wizard.krutikov.com
```

## 6. Enable HTTPS

`publish.yml` installs Caddy as a host service, configures HTTP Basic Authentication, opens ports 80 and 443, and verifies HTTPS access. Caddy manages TLS certificates automatically.

From `infra/ansible` on the local machine:

```bash
ansible-playbook -i inventory.ini publish.yml \
  -u docadmin --private-key ~/.ssh/docwizard_admin \
  -e confirm_publish=true -e demo_user=testuser
```

Enter and confirm a website password (16–72 printable ASCII characters). The username defaults to `demo` if `demo_user` is omitted. For a different hostname, add `-e docwizard_domain=YOUR_HOSTNAME`.

Open https://doc-wizard.krutikov.com and sign in with the configured credentials.

The frontend and backend bind to localhost; Ollama is accessible only within the Docker network. Caddy manages the single-site configuration and limits request bodies to 32 KB.

## 7. Deploy prebuilt images

GitHub Actions publishes backend, frontend and ingestion images to GHCR after CI passes on pushes to `main` or `ci-cd`. Each image is tagged with the full commit SHA.

For public repository images, set the three GHCR packages to public in GitHub after their first publication. Alternatively, authenticate the VPS Docker client to GHCR with read access.

On the existing VPS, update the checkout to the branch containing the deployment script and run:

```bash
cd ~/doc-wizard
git fetch origin
git switch ci-cd
git pull --ff-only
sudo bash infra/deploy.sh "$(git rev-parse HEAD)"
```

Use a commit whose publish jobs have all succeeded. After merging this feature, use `main` instead of `ci-cd`.

The script pulls application images before restarting services, checks the local HTTP endpoints and records the last successful release in `.docwizard-release`. On failure it attempts to restore the previous image release (or the locally built stack on the first migration). Models and the knowledge index remain in the existing named volumes. This rollback restores application images, not changes to data or Compose configuration.

To redeploy a previous published image release, pass its full SHA instead.
