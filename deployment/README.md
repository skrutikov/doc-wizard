# Deployment

Deploy DocWizard on Ubuntu 24.04 using Ansible, Docker Compose and Caddy.

## 1. Prepare the local machine

- **LM**: Local machine from which you administer the server.
- **VPS**: Virtual private server (the remote Ubuntu virtual machine).
- **SERVER_IP**: IP address of your VPS.

Requirements: a Linux/macOS shell, Python 3.11+, Git, OpenSSH and an Ubuntu 24.04 VPS.

**a) Generate an SSH key on the LM**

Use a separate key pair on each LM. If the key already exists, reuse it rather than overwriting it.

```bash
# LM (generate only once per machine)
ssh-keygen -t ed25519 -f ~/.ssh/docwizard_admin

# LM (load the key into the SSH agent)
eval "$(ssh-agent -s)"
ssh-add ~/.ssh/docwizard_admin
```

**b) Authorize the public key on the VPS**

Verify the server's SSH host fingerprint against the provider console when connecting from a new LM:

```bash
# VPS (provider console)
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

For a new VPS with initial root SSH access, install the key for `root`:

```bash
# LM
ssh-copy-id -i ~/.ssh/docwizard_admin.pub root@SERVER_IP
```

For an already provisioned VPS, authorize the new LM for `docadmin` instead. Display the public key:

```bash
# LM
cat ~/.ssh/docwizard_admin.pub
```

Connect to the VPS from an already authorized LM as `docadmin`:

```bash
# Already authorized LM
ssh -i ~/.ssh/docwizard_admin docadmin@SERVER_IP
```

```bash
# VPS (logged in as docadmin)
nano ~/.ssh/authorized_keys
```

Append the complete new public key on a separate line if it is not already present. Keep the existing keys.

**c) Test SSH access from the LM**

```bash
# LM — new VPS before bootstrap
ssh -i ~/.ssh/docwizard_admin -o IdentitiesOnly=yes root@SERVER_IP

# LM — already provisioned VPS
ssh -i ~/.ssh/docwizard_admin -o IdentitiesOnly=yes docadmin@SERVER_IP
```

Run only the command appropriate to your VPS. Exit the SSH session to return to the LM.

**d) Prepare the project and Ansible on the LM**

```bash
# LM
git clone https://github.com/skrutikov/doc-wizard.git
cd doc-wizard
python3 -m venv .venv
source .venv/bin/activate
pip install -r deployment/ansible/requirements.txt
cp deployment/ansible/inventory.example.ini deployment/ansible/inventory.ini
```

Set `ansible_host` in `deployment/ansible/inventory.ini` to the VPS IP address. If the repository or inventory already exists, reuse it. Run the setup scripts from the repository root.

For a new VPS, continue with section 2. If the VPS is already fully configured, the LM setup is complete; do not repeat server provisioning or generate a new CI deployment key.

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
git switch main
git pull --ff-only
sudo bash deployment/scripts/deploy.sh ~/release.json
```

Use the checkout matching the release's source commit. This manual deployment is required once before enabling CD. The script pulls digest-pinned images, checks the HTTP endpoints and saves the last successful manifest in `.docwizard-release.json`. If deployment fails, it attempts to restore that manifest or the original locally built stack on first deployment.

To redeploy an earlier release, supply its downloaded manifest. The model and knowledge volumes are preserved. Rollback covers the three application images, not persistent data, Compose changes or the external Ollama image.

## 8. Enable automatic deployment

### 8.1. Create a dedicated deployment key

On the local machine (Ansible virtual environment active):

```bash
ssh-keygen -t ed25519 -f ~/.ssh/docwizard_deploy -C docwizard-ci -N ''
./deployment/scripts/setup_vm.sh cd -e confirm_cd=true \
  -e "deploy_public_key_file=$HOME/.ssh/docwizard_deploy.pub"
```

The playbook creates the restricted `docdeploy` account, installs root-owned deployment files under `/opt/docwizard-release` and imports the verified manual release. It does not restart the application.

### 8.2. Add two repository secrets

Open the repository's **Settings → Secrets and variables → Actions → Secrets**. Under **Repository secrets**, select **New repository secret** for each entry:

| Name | Value |
|---|---|
| `DOCWIZARD_DEPLOY_SSH_KEY` | Entire contents of `~/.ssh/docwizard_deploy` (private key, not `.pub`) |
| `DOCWIZARD_SSH_KNOWN_HOSTS` | Entire verified SSH host key entry for the VPS |

To retrieve the private key:

```bash
cat ~/.ssh/docwizard_deploy
```

Copy all lines, including `-----BEGIN OPENSSH PRIVATE KEY-----` and `-----END OPENSSH PRIVATE KEY-----`, preserving line breaks.

Retrieve the already trusted server host key:

```bash
ssh-keygen -F SERVER_IP -f ~/.ssh/known_hosts
```

Copy the complete Ed25519 host entry, including the hostname (or hashed hostname beginning with `|1|`), `ssh-ed25519` and the public key. Omit comment lines. Use the same host/IP in the deployment variable below. Verify a new host key against the provider console before trusting it.

### 8.3. Add two repository variables

In **Settings → Secrets and variables → Actions → Variables**, under **Repository variables**, select **New repository variable** for each entry:

| Name | Value |
|---|---|
| `DOCWIZARD_DEPLOY_HOST` | VPS IP or hostname (e.g. `77.216.201.166`) |
| `DOCWIZARD_DEPLOY_BRANCH` | `main` |

Enter values without quotation marks. These are repository variables, not secrets. The workflow deploys only pushes to `main` when the branch variable matches.

### 8.4. Verify SSH and trigger deployment

From the local machine:

```bash
printf '{}\n' | ssh -T -i ~/.ssh/docwizard_deploy -o IdentitiesOnly=yes docdeploy@SERVER_IP
```

Expected rejection: `Invalid release manifest: Invalid manifest fields`. This confirms that the key authenticates and the gateway validates input.

Merge a change into `main`, or push an empty commit from an up-to-date `main` checkout:

```bash
git commit --allow-empty -m "Test automated deployment"
git push
```

Open **Actions → DocWizard CI**. After CI, image publishing and manifest generation succeed, the `deploy` job sends the manifest to the VPS. Verify on the VPS:

```bash
sudo cat /opt/docwizard-release/.docwizard-release.json
sudo ls -la /opt/docwizard-release/
```

The manifest commit must match the workflow's commit. Test the HTTPS website and ask a question.

If `deploy` is skipped, check the repository branch variable. If SSH reports `error in libcrypto`, check the private key's full multiline formatting and use **Re-run jobs → Re-run failed jobs**.

To update the installed Compose configuration or deployment scripts, rerun the Ansible `cd` stage from the updated local checkout. Use the managed directory for subsequent manual deployments as well.

## 9. Test rollback

After two different releases have been successfully deployed, run on the VPS:

```bash
sudo ls -la /opt/docwizard-release/
sudo bash /opt/docwizard-release/deployment/scripts/deploy.sh --test-rollback \
  /opt/docwizard-release/.docwizard-previous-release.json
```

The script deploys the previous images, verifies them, simulates a failed verification and restores the current images. Expect `Rollback test passed`. A brief interruption is possible.

The current manifest and persistent volumes are retained. Rollback restores application images, not persistent data, Compose configuration or the external Ollama image.
