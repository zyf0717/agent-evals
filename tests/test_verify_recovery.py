import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.verify_recovery import replay_verdict, run_serial


class RecoveryTests(unittest.TestCase):
    def test_replay_requires_reported_failures(self):
        with tempfile.TemporaryDirectory() as directory:
            trial = Path(directory)
            result = trial / "result.json"
            result.write_text(json.dumps({"verifier_result": {"rewards": {"reward": 0}}}))
            report = trial / "verifier/output.json"
            report.parent.mkdir()
            report.write_text(json.dumps({"tests": [{"name": "first", "status": "PASSED"}]}))
            with self.assertRaisesRegex(RuntimeError, "second"):
                replay_verdict(result, {"first", "second"})
            report.write_text(json.dumps({"tests": [{"name": "first", "status": "PASSED"},
                                                    {"name": "second", "status": "FAILED"}]}))
            self.assertEqual(replay_verdict(result, {"first", "second"})["failed_tests"], ["second"])

    def test_recovery_continues_after_a_failed_step(self):
        entries = [{"task_id": "first"}, {"task_id": "second"}]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            with patch("scripts.verify_recovery.run_task", side_effect=[RuntimeError("control failed"),
                                                                       {"verdict": "passed"}]), \
                 patch("scripts.verify_recovery.event"):
                run_serial(entries, entries, output, None, {"protocol": {}}, None)
            results = json.loads((output / "results.json").read_text())
            self.assertEqual([(x["task_id"], x["verdict"]) for x in results],
                             [("first", "inconclusive"), ("second", "passed")])
