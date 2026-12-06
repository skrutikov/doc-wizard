"""Exercise deployment and rollback control flow without a Docker daemon."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from release_manifest import COMPONENTS, PREFIX


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        scripts = self.root / "deployment/scripts"
        scripts.mkdir(parents=True)
        for name in ("deploy.sh", "release_manifest.py"):
            shutil.copyfile(Path(__file__).with_name(name), scripts / name)
        self.script = scripts / "deploy.sh"
        self.state = self.root / ".docwizard-release.json"
        self.previous = self.root / ".docwizard-previous-release.json"
        self.old = self.manifest("a")
        self.new = self.manifest("b")
        self.state.write_text(json.dumps(self.old))
        self.candidate = self.root / "candidate.json"
        self.candidate.write_text(json.dumps(self.new))
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.mock("docker", '''#!/bin/bash
case " $* " in
    *" pull "*)
        [[ "${DOCWIZARD_BACKEND_IMAGE:-}" != "$FAIL_PULL" ]] ;;
    *" up "*)
        printf '%s\\n' "$DOCWIZARD_BACKEND_IMAGE" >> "$MOCK_LOG"
        [[ "$DOCWIZARD_BACKEND_IMAGE" != "$FAIL_UP" ]] ;;
    *) exit 0 ;;
esac
''')
        self.mock("curl", '''#!/bin/bash
case "$*" in
    */api/) printf '{"status":"ok"}' ;;
    *) printf 'DocWizard' ;;
esac
''')
        self.log = self.root / "docker.log"
        self.env = dict(os.environ, PATH=str(self.bin) + ":" + os.environ["PATH"],
                        DOCWIZARD_DEPLOY_LOCK=str(self.root / "lock"),
                        MOCK_LOG=str(self.log), FAIL_PULL="", FAIL_UP="")

    @staticmethod
    def manifest(digit):
        return {"commit": digit * 40, "images": {
            name: PREFIX + name + "@sha256:" + digit * 64 for name in COMPONENTS
        }}

    def mock(self, name, content):
        path = self.bin / name
        path.write_text(content)
        path.chmod(0o755)

    def deploy(self, *args):
        return subprocess.run(
            ["bash", str(self.script), *args, str(self.candidate)],
            cwd=self.root, env=self.env, capture_output=True, text=True, timeout=15,
        )

    def started_images(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_success_records_current_and_previous_release(self):
        result = self.deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.state.read_text()), self.new)
        self.assertEqual(json.loads(self.previous.read_text()), self.old)
        self.assertEqual(self.started_images(), [self.new["images"]["backend"]])

    def test_failed_pull_leaves_running_release_untouched(self):
        self.env["FAIL_PULL"] = self.new["images"]["backend"]
        result = self.deploy()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(json.loads(self.state.read_text()), self.old)
        self.assertEqual(self.started_images(), [])

    def test_failed_start_restores_current_digest(self):
        self.env["FAIL_UP"] = self.new["images"]["backend"]
        result = self.deploy()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Restored previous digest-pinned release", result.stderr)
        self.assertEqual(json.loads(self.state.read_text()), self.old)
        self.assertEqual(self.started_images(), [
            self.new["images"]["backend"], self.old["images"]["backend"]
        ])

    def test_controlled_rollback_restores_current_digest(self):
        result = self.deploy("--test-rollback")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Rollback test passed", result.stdout)
        self.assertEqual(json.loads(self.state.read_text()), self.old)
        self.assertFalse(self.previous.exists())
        self.assertEqual(self.started_images(), [
            self.new["images"]["backend"], self.old["images"]["backend"]
        ])

    def test_reject_same_release_for_rollback_test(self):
        self.candidate.write_text(json.dumps(self.old))
        result = self.deploy("--test-rollback")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.started_images(), [])
