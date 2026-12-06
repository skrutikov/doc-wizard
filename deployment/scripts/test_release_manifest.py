import json
import tempfile
import unittest
from pathlib import Path

from release_manifest import COMPONENTS, PREFIX, create, validate


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.commit = "a" * 40
        self.data = {
            "commit": self.commit,
            "images": {
                name: PREFIX + name + "@sha256:" + digit * 64
                for name, digit in zip(COMPONENTS, "123")
            },
        }

    def test_create_from_build_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            for name in COMPONENTS:
                digest = self.data["images"][name].split("@")[1]
                (path / f"{name}.json").write_text(json.dumps({"containerimage.digest": digest}))
            self.assertEqual(create(self.commit, path), self.data)

    def test_accept_valid_manifest(self):
        self.assertEqual(validate(self.data), self.data)

    def test_reject_mutable_tag(self):
        self.data["images"]["backend"] = PREFIX + "backend:" + self.commit
        with self.assertRaises(ValueError):
            validate(self.data)

    def test_reject_wrong_repository(self):
        self.data["images"]["backend"] = self.data["images"]["frontend"]
        with self.assertRaises(ValueError):
            validate(self.data)

    def test_reject_missing_component(self):
        del self.data["images"]["ingest"]
        with self.assertRaises(ValueError):
            validate(self.data)

    def test_reject_invalid_digest(self):
        self.data["images"]["backend"] = PREFIX + "backend@sha256:abc"
        with self.assertRaises(ValueError):
            validate(self.data)

    def test_reject_invalid_commit(self):
        self.data["commit"] = "main"
        with self.assertRaises(ValueError):
            validate(self.data)


if __name__ == "__main__":
    unittest.main()
