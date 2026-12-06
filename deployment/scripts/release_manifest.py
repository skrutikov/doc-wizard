"""Create and validate digest-pinned application release manifests."""
import argparse
import json
import re
from pathlib import Path

COMPONENTS = ("backend", "frontend", "ingest")
PREFIX = "ghcr.io/skrutikov/doc-wizard-"
COMMIT = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def validate(data):
    if not isinstance(data, dict) or set(data) != {"commit", "images"}:
        raise ValueError("Invalid manifest fields")
    if not isinstance(data["commit"], str) or not COMMIT.fullmatch(data["commit"]):
        raise ValueError("Invalid commit SHA")
    images = data["images"]
    if not isinstance(images, dict) or set(images) != set(COMPONENTS):
        raise ValueError("Expected exactly backend, frontend and ingest images")
    for name in COMPONENTS:
        ref = images[name]
        prefix = PREFIX + name + "@"
        if not isinstance(ref, str) or not ref.startswith(prefix) or not DIGEST.fullmatch(ref[len(prefix):]):
            raise ValueError(f"Invalid digest-pinned image for {name}")
    return data


def create(commit, metadata_dir):
    images = {}
    for name in COMPONENTS:
        metadata = json.loads((metadata_dir / f"{name}.json").read_text())
        images[name] = PREFIX + name + "@" + metadata["containerimage.digest"]
    return validate({"commit": commit, "images": images})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("create")
    build.add_argument("commit")
    build.add_argument("metadata_dir", type=Path)
    build.add_argument("output", type=Path)
    read = commands.add_parser("env")
    read.add_argument("manifest", type=Path)
    args = parser.parse_args()
    if args.command == "create":
        data = create(args.commit, args.metadata_dir)
        args.output.write_text(json.dumps(data, indent=2) + "\n")
    else:
        data = validate(json.loads(args.manifest.read_text()))
        print(data["commit"])
        for name in COMPONENTS:
            print(data["images"][name])


if __name__ == "__main__":
    main()
