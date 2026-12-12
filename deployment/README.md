# Deployment

Deploy DocWizard on Ubuntu 24.04 using Ansible, Docker Compose and Caddy.

In the following these shortcuts are used:

- **LM**: Local machine from which you administer the server.
- **VPS**: Virtual private server (the remote Ubuntu virtual machine).
- **SERVER_IP**: IP address of your VPS.

## 1. Prepare the local machine

Requirements: a Linux/macOS shell, Python 3.11+, Git, OpenSSH and an Ubuntu 24.04 VPS.

**a) Generate an SSH key on the LM**

```bash
# on the LM (generate only once per machine):
ssh-keygen -t ed25519 -f ~/.ssh/docwizard_admin

# on the LM (load the key into the SSH agent):
eval "$(ssh-agent -s)"
ssh-add ~/.ssh/docwizard_admin
```

> Use a separate key pair on each LM. If the key already exists on the current LM, reuse it rather than overwriting it.

**b) Authorize the public key on the VPS**

Verify the server's SSH host fingerprint against the provider console when connecting from a new LM:

```bash
# on VPS (using provider console):
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

Depending on whether VPS has been already provisioned for a LM or not:

- either authorize the new LM for `docadmin` or an already provisioned VPS;

- or install the key for `root` for a new VPS with initial root SSH access:

```bash
# on LM:
ssh-copy-id -i ~/.ssh/docwizard_admin.pub root@SERVER_IP
```

Connect to the VPS from an already authorized LM as `docadmin`:

```bash
# on (already authorized) LM:
ssh -i ~/.ssh/docwizard_admin docadmin@SERVER_IP
```

```bash
# on VPS (logged in as docadmin):
nano ~/.ssh/authorized_keys
```

Append the complete new public key on a separate line if it is not already present. Keep the existing keys.
> You can display this public key on LM with `cat ~/.ssh/docwizard_admin.pub`

**c) Test SSH access from the LM**

Depending on whether VPS has been already provisioned for a LM or not:

- either run for already provisioned VPS:
```bash
# on the LM (for already provisioned VPS):
ssh -i ~/.ssh/docwizard_admin -o IdentitiesOnly=yes docadmin@SERVER_IP
```

- or run for a new VPS before bootstrap
```bash
# on the LM (for a new VPS before bootstup):
ssh -i ~/.ssh/docwizard_admin -o IdentitiesOnly=yes root@SERVER_IP
```

Exit the SSH session to return to the LM after the test.

**d) Prepare the project and Ansible on the LM**

Run from the repository root:

```bash
# on the LM:
git clone https://github.com/skrutikov/doc-wizard.git
cd doc-wizard
python3 -m venv .venv
source .venv/bin/activate
pip install -r deployment/ansible/requirements.txt
cp deployment/ansible/inventory.example.ini deployment/ansible/inventory.ini
```

Set `ansible_host` in `deployment/ansible/inventory.ini` to the VPS IP address.

**Notice:** If the VPS is already fully configured, the LM setup is complete; do not repeat server provisioning or generate a new CI deployment key. Otherwise, for a new VPS, continue with section 2.

## 2. Bootstrap the VPS

Creates the `docadmin` administrator with passwordless sudo, install Docker and Compose, and enable automatic security updates: 

```bash
# on the LM:
./deployment/scripts/setup_vm.sh bootstrap
```
> All settings are defined in `bootstrap.yml`.

Verify the new administrator:

```bash
# on the LM:
ssh -i ~/.ssh/docwizard_admin -o IdentitiesOnly=yes -o BatchMode=yes \
  docadmin@SERVER_IP 'sudo -n docker compose version'
```

## 3. Harden the VPS

Disables root and password SSH login, Enables UFW with SSH access, Configure 4 GiB of swap (if no other swap is active), and enable Docker log rotation:

```bash
# LM
./deployment/scripts/setup_vm.sh harden -e confirm_hardening=true
```
> All settings are defined in `harden.yml`.

> Keep an existing SSH session open until a fresh `docadmin` login succeeds.

## 4. Deploy DocWizard

From the **LM**, connect to the **VPS**:

```bash
# on the LM:
ssh -i ~/.ssh/docwizard_admin docadmin@SERVER_IP
```

```bash
# on the VPS:
git clone https://github.com/skrutikov/doc-wizard.git
cd doc-wizard
sudo docker compose up -d --build
curl -fsS http://127.0.0.1:8081/api/
```

Expected API response: `{"status":"ok"}`.

To test locally, open a separate terminal on the **LM** and run:

```bash
./deployment/scripts/open_access_to_vm.sh SERVER_IP
```

Open http://localhost:8082 in your browser.

> You can close the tunnel with Ctrl+C if you do not need the access from your local browser.

## 5. Configure DNS

Create a DNS A record pointing your application hostname to the VPS IP:

```bash
nslookup doc-wizard.krutikov.com
```

## 6. Enable HTTPS

Installs Caddy as a host service, configure HTTP Basic Authentication, open ports 80 and 443, and verify HTTPS access from the repository root on the **LM**:

```bash
# on the LM:
./deployment/scripts/setup_vm.sh publish -e confirm_publish=true -e demo_user=testuser
```

> Caddy manages TLS certificates automatically.
> All settings are defined in `publish.yml`.

Enter and confirm a website password (16–72 printable ASCII characters). The username defaults to `demo` if `demo_user` is omitted. For a different hostname, add `-e docwizard_domain=YOUR_HOSTNAME`.

Open https://doc-wizard.krutikov.com and sign in with the configured credentials.

> The frontend and backend bind to localhost; Ollama is accessible only within the Docker network. Caddy manages the single-site configuration and limits request bodies to 32 KB.

## 7. Deploy prebuilt images

> GitHub Actions publishes three application images to GHCR after CI passes and produces a `release-manifest` artifact containing `release.json`. Git commit tags identify the source version; deployment uses the exact registry digests from the manifest.

Either set the three GHCR packages to public, or authenticate the VPS Docker client with GHCR read access.

Download the `release-manifest` artifact from the successful GitHub Actions workflow to the **LM**, extract `release.json` from it and run:

```bash
# on the LM:
scp -i ~/.ssh/docwizard_admin release.json docadmin@SERVER_IP:~/release.json
```

On the VPS, update the checkout to the branch containing the deployment script and deploy:

```bash
# on the VPS:
cd ~/doc-wizard
git fetch origin
git switch main
git pull --ff-only
sudo bash deployment/scripts/deploy.sh ~/release.json
```

> Use the checkout matching the release's source commit. This manual deployment is required once before enabling CD. The script pulls digest-pinned images, checks the HTTP endpoints and saves the last successful manifest in `.docwizard-release.json`. If deployment fails, it attempts to restore that manifest or the original locally built stack on first deployment.

> To redeploy an earlier release, use the `release.json` from the corresponding `release-manifest`. The model and knowledge volumes are preserved. Rollback covers the three application images, not persistent data, Compose changes or the external Ollama image.

## 8. Enable automatic deployment

### 8.1. Create a dedicated deployment key

On the **LM*** (with running Ansible):

```bash
# on the LM:
ssh-keygen -t ed25519 -f ~/.ssh/docwizard_deploy -C docwizard-ci -N ''
./deployment/scripts/setup_vm.sh cd -e confirm_cd=true \
  -e "deploy_public_key_file=$HOME/.ssh/docwizard_deploy.pub"
```

> The playbook creates the restricted `docdeploy` account, installs root-owned deployment files under `/opt/docwizard-release` and imports the verified manual release. It does not restart the application.

### 8.2. Add two repository secrets

Open the repository's **Settings → Secrets and variables → Actions → Secrets**. Under **Repository secrets**, select **New repository secret** for each entry:

| Name | Value |
|---|---|
| `DOCWIZARD_DEPLOY_SSH_KEY` | Entire contents of `~/.ssh/docwizard_deploy` (private key, not `.pub`) |
| `DOCWIZARD_SSH_KNOWN_HOSTS` | Entire verified SSH host key entry for the VPS |

> You can retrieve the private key with `cat ~/.ssh/docwizard_deploy`. Copy all lines, including `-----BEGIN OPENSSH PRIVATE KEY-----` and `-----END OPENSSH PRIVATE KEY-----`, preserving line breaks.

> You can retrieve the already trusted server host key on the **VPS** with `ssh-keygen -F SERVER_IP -f ~/.ssh/known_hosts`. Copy the complete Ed25519 host entry, including the hostname (or hashed hostname beginning with `|1|`), `ssh-ed25519` and the public key. Omit comment lines.

> Verify a new host key against the provider console before trusting it.

### 8.3. Add two repository variables 

In **Settings → Secrets and variables → Actions → Variables**, under **Repository variables**, select **New repository variable** for each entry:

| Name | Value |
|---|---|
| `DOCWIZARD_DEPLOY_HOST` | VPS IP or hostname (e.g. `77.216.201.166`) |
| `DOCWIZARD_DEPLOY_BRANCH` | `main` |

> Enter values without quotation marks. These are repository variables, not secrets. The workflow deploys only pushes to `main` when the branch variable matches.

### 8.4. Verify SSH and trigger deployment

Verify that the SSH key authenticates and the gateway validates input on the **LM**:

```bash
# on the LM:
printf '{}\n' | ssh -T -i ~/.ssh/docwizard_deploy -o IdentitiesOnly=yes docdeploy@SERVER_IP
```

> Expected rejection: `Invalid release manifest: Invalid manifest fields`. 

Merge a change into `main`, or push an empty commit from an up-to-date `main` checkout.

> You can create an empty commit with `git commit --allow-empty -m "Test automated deployment"`.

After CI On GitHub has finished (**Actions → DocWizard CI**) and image publishing with manifest generation succeeded, verify that the manifest commit matches the workflow's commit on the **VPS**:

```bash
# on the VPS:
sudo cat /opt/docwizard-release/.docwizard-release.json
sudo ls -la /opt/docwizard-release/
```
>  The `deploy` job sends the manifest to the **VPS** automatically.

> If `deploy` is skipped, check the repository branch variable. If SSH reports `error in libcrypto`, check the private key's full multiline formatting and use **Re-run jobs → Re-run failed jobs**.

Test the HTTPS website and ask a question.

> To update the installed Compose configuration or deployment scripts, rerun the Ansible `cd` stage from the updated local checkout. Use the managed directory for subsequent manual deployments as well.

## 9. Test rollback

After two different releases have been successfully deployed, run on the **VPS**:

```bash
# on the VPS
sudo ls -la /opt/docwizard-release/
sudo bash /opt/docwizard-release/deployment/scripts/deploy.sh --test-rollback \
  /opt/docwizard-release/.docwizard-previous-release.json
```

> The script deploys the previous images, verifies them, simulates a failed verification and restores the current images. Expect `Rollback test passed`. A brief interruption is possible.

> The current manifest and persistent volumes are retained. Rollback restores application images, not persistent data, Compose configuration or the external Ollama image.
