# Deployment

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
pip install -r deployment/ansible/requirements.txt
cd deployment/ansible
cp inventory.example.ini inventory.ini
```

Set `ansible_host` in `inventory.ini` to the VPS IP address. For an existing checkout, move the ignored inventory from `infra/ansible/inventory.ini` to `deployment/ansible/inventory.ini` instead of creating a new one.

Return to the repository root (`cd ../..`). Run the setup scripts from there on the local machine. If deploying a non-default branch, check it out in both clones.

## 2. Bootstrap the VPS

`bootstrap.yml` creates the `docadmin` administrator with passwordless sudo, installs Docker and Compose, and enables automatic security updates.

```bash
./deployment/scripts/setup_vm.sh bootstrap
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
./deployment/scripts/setup_vm.sh harden -e confirm_hardening=true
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
./deployment/scripts/open_access_to_vm.sh SERVER_IP
```

Open http://localhost:8082. Press Ctrl+C to close the tunnel.

## 5. Configure DNS

Create a DNS A record pointing your application hostname to the VPS IP. For DocWizard, the hostname is `doc-wizard.krutikov.com`.

```bash
nslookup doc-wizard.krutikov.com
```

## 6. Enable HTTPS

`publish.yml` installs Caddy as a host service, configures HTTP Basic Authentication, opens ports 80 and 443, and verifies HTTPS access. Caddy manages TLS certificates automatically.

From the repository root on the local machine:

```bash
./deployment/scripts/setup_vm.sh publish -e confirm_publish=true -e demo_user=testuser
```

Enter and confirm a website password (16–72 printable ASCII characters). The username defaults to `demo` if `demo_user` is omitted. For a different hostname, add `-e docwizard_domain=YOUR_HOSTNAME`.

Open https://doc-wizard.krutikov.com and sign in with the configured credentials.

The frontend and backend bind to localhost; Ollama is accessible only within the Docker network. Caddy manages the single-site configuration and limits request bodies to 32 KB.

## 7. Deploy prebuilt images

GitHub Actions publishes three application images to GHCR after CI passes and produces a `release-manifest` artifact containing `release.json`. Git commit tags identify the source version; deployment uses the exact registry digests from the manifest.

Set the three GHCR packages to public, or authenticate the VPS Docker client with GHCR read access.

Download the `release-manifest` artifact from the successful workflow run and extract `release.json`. From the local machine:

```bash
scp -i ~/.ssh/docwizard_admin release.json docadmin@SERVER_IP:~/release.json
```

On the VPS, update the checkout to the branch containing the deployment script and deploy:

```bash
cd ~/doc-wizard
git fetch origin
git switch ci-cd
git pull --ff-only
sudo bash deployment/scripts/deploy.sh ~/release.json
```

Use the checkout matching the release's source commit. The script pulls digest-pinned images, checks the HTTP endpoints and saves the last successful manifest in `.docwizard-release.json`. If deployment fails, it attempts to restore that manifest or the original locally built stack on first deployment.

To redeploy an earlier release, supply its downloaded manifest. The model and knowledge volumes are preserved. Rollback covers the three application images, not persistent data, Compose changes or the external Ollama image.

## 8. Enable automatic deployment

On the local machine, generate a dedicated CI SSH key (no passphrase for the noninteractive runner):

```bash
ssh-keygen -t ed25519 -f ~/.ssh/docwizard_deploy -C docwizard-ci -N ''
./deployment/scripts/setup_vm.sh cd -e confirm_cd=true \
  -e "deploy_public_key_file=$HOME/.ssh/docwizard_deploy.pub"
```

This installs root-owned deployment files under `/opt/docwizard-release`, imports the current verified manifest and creates `docdeploy` with a forced SSH command. It does not restart the application.

In GitHub repository **Settings → Secrets and variables → Actions**, create:

| Type | Name | Value |
|---|---|---|
| Secret | `DOCWIZARD_DEPLOY_SSH_KEY` | Contents of `~/.ssh/docwizard_deploy` |
| Secret | `DOCWIZARD_SSH_KNOWN_HOSTS` | Verified SSH host key line for the VPS |
| Variable | `DOCWIZARD_DEPLOY_HOST` | VPS IP or hostname matching the host key |
| Variable | `DOCWIZARD_DEPLOY_BRANCH` | `ci-cd` for testing; `main` for production |

Use `ssh-keyscan -t ed25519 SERVER_IP` to obtain the host key line and compare its fingerprint with the provider console before adding it.

Test the restricted account from the local machine (invalid manifest, expected rejection):

```bash
printf '{}\n' | ssh -T -i ~/.ssh/docwizard_deploy -o IdentitiesOnly=yes docdeploy@SERVER_IP
```

Push a commit to the selected branch. The deploy job runs after image publication and sends only the release manifest over SSH. On the VPS, inspect the active release:

```bash
sudo cat /opt/docwizard-release/.docwizard-release.json
```

The root-owned Compose configuration and deployment scripts are updated only by rerunning the `cd` setup stage. After enabling CD, use the managed directory for manual deployment and rollback as well.

## 9. Test rollback

After two different releases have been deployed, execute on the VPS:

```bash
sudo bash /opt/docwizard-release/deployment/scripts/deploy.sh --test-rollback \
  /opt/docwizard-release/.docwizard-previous-release.json
```

This deploys the previous images, verifies them, simulates a failed verification and restores the current images. Expect `Rollback test passed`. There may be a short interruption. The current manifest and persistent volumes are retained.
