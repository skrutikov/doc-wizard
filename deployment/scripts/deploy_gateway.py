#!/usr/bin/python3
"""Root-owned forced SSH entry point: only accept a bounded release manifest."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path("/opt/docwizard-release")
LIMIT = 16 * 1024
sys.path.insert(0, str(ROOT / "deployment/scripts"))
from release_manifest import validate


def main():
    if len(sys.argv) != 1 or os.geteuid() != 0:
        raise SystemExit("Deployment gateway requires root and accepts no arguments")
    raw = sys.stdin.buffer.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise SystemExit("Manifest too large")
    try:
        data = validate(json.loads(raw))
    except (ValueError, UnicodeError) as exc:
        raise SystemExit(f"Invalid release manifest: {exc}")
    with tempfile.NamedTemporaryFile(mode="w", prefix="docwizard-release-", dir="/run", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
        file.write("\n")
        file.flush()
        return subprocess.run(
            ["/bin/bash", str(ROOT / "deployment/scripts/deploy.sh"), file.name],
            cwd=ROOT,
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "LANG": "C.UTF-8"},
            check=False,
        ).returncode


if __name__ == "__main__":
    sys.exit(main())
