import json
import tempfile
import unittest
from pathlib import Path

from llmops import track


class ImportTests(unittest.TestCase):
    def entry(self):
        return {"id": "test", "date": "2026-12-13", "change": "Test", "notes": "",
                "provenance": "report", "threshold": .7,
                "metrics": {"correctness": {"mean": .8, "scored": 1, "applicable": 1, "errors": 0}}}

    def test_summary_metrics_and_missing_value(self):
        entry = self.entry()
        entry["metrics"]["faithfulness"] = {"mean": None, "scored": 0, "applicable": 1, "errors": 0}
        track.validate_entry(entry)
        metrics = track.recorded_metrics(entry)
        self.assertEqual(metrics["correctness"], .8)
        self.assertNotIn("faithfulness", metrics)
        self.assertEqual(metrics["coverage.faithfulness.scored"], 0)

    def test_identity_preserves_new_report_revision(self):
        entry = self.entry()
        entry["report_sha256"] = "a"*64
        key = track.import_key(entry)
        self.assertEqual(key, track.import_key({**entry, "notes": "edited"}))
        self.assertNotEqual(key, track.import_key({**entry, "report_sha256": "b"*64}))

    def test_report_hash_validation(self):
        entry = self.entry()
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            path = directory / "test.report.json"
            payload = {"summary": entry["metrics"], "cases": []}
            path.write_text(json.dumps(payload))
            entry["report_sha256"] = track.sha(path.read_bytes())
            self.assertEqual(track.load_report(entry, directory), payload)
            path.write_text("{}")
            with self.assertRaisesRegex(ValueError, "checksum"):
                track.load_report(entry, directory)

    def test_latency_and_case_metrics(self):
        row = {"case": {"id": "question"}, "total_ms": 2000, "first_text_ms": 500,
               "repeat": 2, "metrics": {"correctness": {"score": .8}}}
        extra, cases = track.report_metrics({"cases": [row]})
        self.assertEqual(extra["latency.total_ms.median"], 2000)
        self.assertEqual(cases, [("case.question.correctness", .8, 1)])

    def test_bad_id_and_coverage_rejected(self):
        entry = self.entry()
        with self.assertRaises(ValueError):
            track.validate_entry({**entry, "id": "../secret"})
        entry["metrics"]["correctness"]["scored"] = 2
        with self.assertRaises(ValueError):
            track.validate_entry(entry)


if __name__ == "__main__":
    unittest.main()
