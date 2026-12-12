# Deployment

Deploy DocWizard on Ubuntu 24.04 using Ansible, Docker Compose and Caddy.

The following abbreviations and placeholders are used throughout this guide:

- **LM**: Local machine from which you administer the server.
- **VPS**: Virtual private server (the remote Ubuntu virtual machine).
- **SERVER_IP**: IP address of your VPS.

## 1. Prepare the local machine

Requirements: a Linux/macOS shell, Python 3.11–3.13, Git, OpenSSH and an Ubuntu 24.04 VPS.

**a) Generate an SSH key on the LM**

```bash
# On the LM (generate only once per machine):
ssh-keygen -t ed25519 -f ~/.ssh/docwizard_admin

# On the LM (load the key into the SSH agent):
eval "$(ssh-agent -s)"
ssh-add ~/.ssh/docwizard_admin
```

> Use a separate key pair on each LM. If the key already exists on the current LM, reuse it rather than overwriting it.

**b) Authorize the public key on the VPS**

Verify the server's SSH host fingerprint against the provider console when connecting from a new LM:

```bash
# On the VPS (using the provider console):
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

Depending on whether the VPS has already been provisioned, follow one of these two procedures:

**For a new VPS with initial root SSH access:**

Install the public key for `root`:

```bash
# On the LM:
ssh-copy-id -i ~/.ssh/docwizard_admin.pub root@SERVER_IP
```

**For an already provisioned VPS:**

Authorize the new LM to access the `docadmin` account. Display the new public key on the new LM:

```bash
# On the new LM:
cat ~/.ssh/docwizard_admin.pub
```

Connect to the VPS from an already authorized LM:

```bash
# On an already authorized LM:
ssh -i ~/.ssh/docwizard_admin docadmin@SERVER_IP
```

```bash
# On the VPS (logged in as docadmin):
nano ~/.ssh/authorized_keys
```

Append the complete new public key on a separate line if it is not already present. Keep the existing keys.

**c) Test SSH access from the LM**

Run the appropriate command depending on whether the VPS has already been provisioned.

```bash
# On the LM (for an already provisioned VPS):
ssh -i ~/.ssh/docwizard_admin -o IdentitiesOnly=yes docadmin@SERVER_IP

# On the LM (for a new VPS before bootstrapping):
ssh -i ~/.ssh/docwizard_admin -o IdentitiesOnly=yes root@SERVER_IP
```

Run only the command appropriate to your VPS.

Exit the SSH session to return to the LM after the test.

**d) Prepare the project and Ansible on the LM**

Clone the repository and prepare the Python virtual environment on the LM. If the repository already exists, reuse it rather than cloning it again:

```bash
# On the LM:
git clone https://github.com/skrutikov/doc-wizard.git
cd doc-wizard
python3 -m venv .venv
source .venv/bin/activate
pip install -r deployment/ansible/requirements.txt
if [ ! -f deployment/ansible/inventory.ini ]; then
  cp deployment/ansible/inventory.example.ini deployment/ansible/inventory.ini
fi
```

Set `ansible_host` in `deployment/ansible/inventory.ini` to the VPS IP address. Run the setup scripts from the repository root on the LM, with the virtual environment active and the SSH key loaded into the agent.

**Notice:** If the VPS is already fully configured, the LM setup is complete; do not repeat server provisioning or generate a new CI deployment key. Otherwise, for a new VPS, continue with section 2.

## 2. Bootstrap the VPS

The Ansible playbook creates the `docadmin` administrator account with passwordless sudo, installs Docker and Docker Compose, and enables automatic security updates:

```bash
# On the LM:
./deployment/scripts/setup_vm.sh bootstrap
```
> The provisioning tasks are defined in `deployment/ansible/bootstrap.yml`.

Verify the new administrator:

```bash
# On the LM:
ssh -i ~/.ssh/docwizard_admin -o IdentitiesOnly=yes -o BatchMode=yes \
  docadmin@SERVER_IP 'sudo -n docker compose version'
```

## 3. Harden the VPS

The Ansible playbook disables root SSH login and password-based SSH authentication, enables UFW while allowing SSH access, creates a 4 GiB swap file if no swap is active and no swap file exists, and enables Docker log rotation:

```bash
# On the LM:
./deployment/scripts/setup_vm.sh harden -e confirm_hardening=true
```
> The hardening tasks are defined in `deployment/ansible/harden.yml`.

> Keep an existing SSH session open until a fresh `docadmin` login succeeds.

## 4. Deploy DocWizard

From the **LM**, connect to the **VPS**:

```bash
# On the LM:
ssh -i ~/.ssh/docwizard_admin docadmin@SERVER_IP
```

```bash
# On the VPS:
git clone https://github.com/skrutikov/doc-wizard.git
cd doc-wizard
sudo docker compose up -d --build
curl -fsS http://127.0.0.1:8081/api/
```

Expected API response: `{"status":"ok"}`.

To test the remotely deployed application through an SSH tunnel, open a separate terminal on the **LM** and run:

```bash
./deployment/scripts/open_access_to_vm.sh SERVER_IP
```

Open http://localhost:8082 in your browser.

> Keep the SSH tunnel running while accessing the application through `http://localhost:8082`. When you no longer need private access, press Ctrl+C to close the tunnel.

## 5. Configure DNS

Create a DNS A record in your DNS provider's control panel, pointing your application hostname to the VPS IP address.

Verify that the hostname resolves to the correct IP address:

```bash
# On the LM:
nslookup doc-wizard.krutikov.com
```

## 6. Enable HTTPS

The Ansible playbook installs Caddy as a system service on the VPS, configures HTTP Basic Authentication, opens ports 80 and 443, and verifies HTTPS access.

Run the following command from the repository root on the **LM**:

```bash
# On the LM:
./deployment/scripts/setup_vm.sh publish -e confirm_publish=true -e demo_user=testuser
```

> Caddy manages TLS certificates automatically.
>
> The provisioning tasks are defined in `deployment/ansible/publish.yml`.

Enter and confirm a website password (16–72 printable ASCII characters). The username defaults to `demo` if `demo_user` is omitted. For a different hostname, add `-e docwizard_domain=YOUR_HOSTNAME`.

Open https://doc-wizard.krutikov.com and sign in with the configured credentials.

> The frontend and backend bind to localhost; Ollama is accessible only within the Docker network. Caddy manages the single-site configuration and limits request bodies to 32 KB.

## 7. Deploy prebuilt images

> GitHub Actions publishes three application images to GHCR after CI passes and produces a `release-manifest` artifact containing `release.json`. Docker image tags based on Git commit SHAs identify the source version. Deployment uses the exact image digests specified in the manifest.

Either set the three GHCR packages to public, or authenticate the VPS Docker client with GHCR read access.

Open the latest successful release workflow run on `main` under [GitHub Actions](https://github.com/skrutikov/doc-wizard/actions). Download its `release-manifest` artifact to the **LM**, extract `release.json`, and run the following command from the directory containing the extracted file:

```bash
# On the LM:
scp -i ~/.ssh/docwizard_admin release.json docadmin@SERVER_IP:~/release.json
```

On the VPS, update the checkout to the source commit corresponding to the downloaded release. If the release corresponds to the current tip of `main`, run:

```bash
# On the VPS:
cd ~/doc-wizard
git fetch origin
git switch main
git pull --ff-only
sudo bash deployment/scripts/deploy.sh ~/release.json
```

If `main` has advanced beyond the release's source commit, check out the matching commit before running the deployment script instead. This manual deployment is required once before enabling CD.

> The script pulls digest-pinned images, checks the HTTP endpoints and saves the last successful manifest in `.docwizard-release.json`. If deployment fails, it attempts to restore that manifest or the original locally built stack on first deployment.

> To redeploy an earlier application version, use the `release.json` file extracted from the corresponding `release-manifest` artifact. Ensure that the current Compose configuration is compatible with that release. The model and knowledge volumes are preserved. Rollback covers the three application images, not persistent data, Compose changes or the external Ollama image.

## 8. Enable automatic deployment

### 8.1. Create a dedicated deployment key

On the **LM**, activate the Python virtual environment containing Ansible from the repository root, if it is not already active:

```bash
# On the LM:
source .venv/bin/activate
```

Generate a dedicated deployment key and run the Ansible playbook. If the deployment key already exists, reuse it rather than overwriting it.

```bash
# On the LM:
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

> You can retrieve the private key on the **LM** with `cat ~/.ssh/docwizard_deploy`. Copy all lines, including `-----BEGIN OPENSSH PRIVATE KEY-----` and `-----END OPENSSH PRIVATE KEY-----`, preserving line breaks.

> You can retrieve the already trusted server host key on the **LM** with `ssh-keygen -F SERVER_IP -f ~/.ssh/known_hosts`. Copy the complete Ed25519 host entry, including the hostname (or hashed hostname beginning with `|1|`), `ssh-ed25519` and the public key. Omit comment lines. Use the same host/IP in the deployment variable below.

> Verify a new host key against the provider console before trusting it.

### 8.3. Add two repository variables

In **Settings → Secrets and variables → Actions → Variables**, under **Repository variables**, select **New repository variable** for each entry:

| Name | Value |
|---|---|
| `DOCWIZARD_DEPLOY_HOST` | VPS IP or hostname (e.g. `77.216.201.166`) |
| `DOCWIZARD_DEPLOY_BRANCH` | `main` |

> Enter values without quotation marks. These are repository variables, not secrets. The workflow deploys only pushes to `main` when the branch variable matches.

### 8.4. Verify SSH and trigger deployment

Run the following command on the **LM** to verify that SSH authentication succeeds and that the deployment gateway on the VPS validates incoming manifests:

```bash
# On the LM:
printf '{}\n' | ssh -T -i ~/.ssh/docwizard_deploy -o IdentitiesOnly=yes docdeploy@SERVER_IP
```

> Expected rejection: `Invalid release manifest: Invalid manifest fields`.

Merge a change into `main`, or push an empty commit from an up-to-date `main` checkout.

```bash
# On the LM (on an up-to-date main branch):
git commit --allow-empty -m "Test automated deployment"
git push
```

Once the GitHub Actions workflow (**Actions → DocWizard CI**) has completed successfully, including the `deploy` job, verify on the **VPS** that the deployed manifest's commit SHA matches the workflow's commit SHA:

```bash
# On the VPS:
sudo cat /opt/docwizard-release/.docwizard-release.json
sudo ls -la /opt/docwizard-release/
```
> The `deploy` job sends the manifest to the **VPS** automatically.

> If `deploy` is skipped, check the repository branch variable. If SSH reports `error in libcrypto`, check the private key's full multiline formatting and use **Re-run jobs → Re-run failed jobs**.

Test the HTTPS website and ask a question.

> To update the installed Compose configuration or deployment scripts, rerun the Ansible `cd` stage from the updated local checkout. Use the managed directory for subsequent manual deployments as well.

## 9. Test rollback

After two different releases have been successfully deployed, run on the **VPS**:

```bash
# On the VPS:
sudo ls -la /opt/docwizard-release/
sudo bash /opt/docwizard-release/deployment/scripts/deploy.sh --test-rollback \
  /opt/docwizard-release/.docwizard-previous-release.json
```

> The script deploys the previous images, verifies them, simulates a failed verification and restores the current images. The script should report `Rollback test passed`. The application may be temporarily unavailable during the test.

> The current manifest and persistent volumes are retained. Rollback restores application images, not persistent data, Compose configuration or the external Ollama image.
