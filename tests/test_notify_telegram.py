from collections import Counter
from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import _bootstrap  # noqa: F401
import benchlib  # noqa: F401  (make test also runs without an editable install)

from agent_evals import notify_telegram


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def write_rows(path, rows):
    path.write_bytes(b"".join(json.dumps(row).encode() + b"\n" for row in rows))


class NotifyTelegramTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.run = Path(directory.name)
        self.row = {"task_id": "instance_Example__example", "trial": 1,
                    "reward": 1, "status": "scored", "elapsed_s": 100,
                    "result_path": "result.json"}
        (self.run / "result.json").write_text(json.dumps({
            "started_at": stamp(0), "finished_at": stamp(98),
            "agent_execution": {"started_at": stamp(1), "finished_at": stamp(94)},
        }))
        agent = self.run / "agent"
        agent.mkdir()
        timing = {"predicted_n": 1000, "predicted_ms": 6250, "cache_n": 30,
                  "prompt_n": 50, "prompt_ms": 500}
        (agent / "mini-swe-agent.trajectory.json").write_text(json.dumps({"messages": [
            {"role": "assistant", "extra": {"timestamp": 42, "response": {"timings": timing}}},
        ]}))

    def test_serial_message_uses_trajectory_without_native_capture(self):
        actual = notify_telegram.message(self.run, "HARD-51", 51, self.row, Counter(passed=1))
        self.assertEqual(actual, "\n".join((
            "HARD-51 · 1/51",
            "✅ example · 1m 40s",
            "Output · 1.0k generated · 160 tok/s decode",
            "Run total · 1 passed · 0 failed · 100%",
        )))

    def test_pass_percentage_uses_all_completed_attempts(self):
        counts = Counter(passed=2, failed=3, infra=1)
        actual = notify_telegram.message(self.run, "HARD-51", 51, self.row, counts)
        self.assertEqual(actual.splitlines()[-1], "Run total · 2 passed · 3 failed · 1 infra · 33.33%")

    def test_concurrent_message_uses_only_matched_requests(self):
        native = {"id": "target", "engine_generated": 1000, "decode_ms": 6250,
                  "reused": 30, "prompt_read": 50, "prompt_ms": 500}
        write_rows(self.run / "native-requests.jsonl", [native, {**native, "id": "other"}])
        events = [
            {"request_id": "target", "event": "queued", "at": 5},
            {"request_id": "target", "event": "admitted", "at": 25},
            {"request_id": "target", "event": "finished", "at": 32},
            {"request_id": "other", "event": "queued", "at": 33},
            {"request_id": "other", "event": "admitted", "at": 40},
            {"request_id": "other", "event": "finished", "at": 47},
        ]
        write_rows(self.run / "native-events.jsonl", events)
        failed = {**self.row, "reward": 0}
        actual = notify_telegram.message(self.run, "HARD-51", 51, failed, Counter(failed=1))
        self.assertEqual(actual.splitlines()[1], "❌ example · 1m 40s")
        self.assertIn("Queue · 20.0s total (20% of wall) · p95 20.0s", actual)
        write_rows(self.run / "native-events.jsonl", events[:2])
        self.assertNotIn("Queue", notify_telegram.message(self.run, "HARD-51", 51, self.row, Counter(passed=1)))

        trajectory = self.run / "agent" / "mini-swe-agent.trajectory.json"
        data = json.loads(trajectory.read_text())
        response_message = data["messages"][0]
        response_message["role"] = "user"
        del response_message["extra"]["timestamp"]
        trajectory.write_text(json.dumps(data))

        write_rows(self.run / "native-events.jsonl", events)
        ambiguous = notify_telegram.message(self.run, "HARD-51", 51, failed, Counter(failed=1))
        self.assertNotIn("Queue", ambiguous)
        write_rows(self.run / "native-events.jsonl", events[:3])
        matched = notify_telegram.message(self.run, "HARD-51", 51, failed, Counter(failed=1))
        self.assertIn("Queue · 20.0s total (20% of wall) · p95 20.0s", matched)

    def test_concurrent_wave_adds_workers_to_label(self):
        (self.run / "manifest.jsonl").touch()
        (self.run / "run.json").write_text('{"concurrency": 1}')
        self.assertEqual(notify_telegram.identity(self.run, "HARD-51")[0], "HARD-51")
        (self.run / "wave.json").write_text('{"concurrency": 2}')
        self.assertEqual(notify_telegram.identity(self.run, "HARD-51")[0], "HARD-51 · 2 workers")

    def test_applies_review_to_scorecard_when_observer_finishes(self):
        (self.run / "result.json").write_text(json.dumps({
            "exception_info": {"exception_type": "NonZeroAgentExitCodeError"},
            "verifier_result": {"rewards": {"reward": 1}},
        }))
        (self.run / "reviewed-verdicts.json").write_text(json.dumps([{
            **self.row, "result": str(self.run / "result.json"), "reward": 1,
        }]))
        original = {**self.row, "reward": None, "status": "infra_error"}
        write_rows(self.run / "attempts.jsonl", [original])
        results = self.run / "results.json"
        results.write_text(json.dumps({"trials": [original]}))
        deliver = Mock(return_value=77)
        notify_telegram.watch(self.run, self.run / "progress.json", "HARD-51", 1, deliver)
        self.assertEqual(json.loads(results.read_text())["summary"]["resolved_trials"], 1)
        self.assertIn("✅", deliver.call_args.args[0])

    def test_review_cannot_override_verifier_or_process_failures(self):
        reviews = {notify_telegram.attempt_key(self.row): {"reward": 1}}
        for exception, reward, code in (("VerifierTimeoutError", 1, 0),
                                        ("NonZeroAgentExitCodeError", 0, 0),
                                        ("NonZeroAgentExitCodeError", 1, 1)):
            with self.subTest(exception=exception, reward=reward, code=code):
                (self.run / "result.json").write_text(json.dumps({
                    "exception_info": {"exception_type": exception},
                    "verifier_result": {"rewards": {"reward": reward}},
                }))
                row = dict(self.row, status="infra_error", reward=None, returncode=code)
                self.assertEqual(notify_telegram.apply_review(self.run, row, reviews), row)

    def test_resumes_legacy_checkpoint_and_counts_reused_trials_without_sending_them(self):
        state = self.run / "progress.json"
        journal = self.run / "attempts.jsonl"
        past = {**self.row, "task_id": "past"}
        old = {**self.row, "task_id": "reused", "reused": True}
        write_rows(journal, [past])
        state.write_text(json.dumps({"offset": journal.stat().st_size}))
        write_rows(journal, [past, old, self.row])
        (self.run / "results.json").touch()
        deliver = Mock(return_value=77)
        notify_telegram.watch(self.run, state, "HARD-51", 3, deliver)
        deliver.assert_called_once()
        self.assertIn("3/3", deliver.call_args.args[0])
        self.assertEqual(json.loads(state.read_text())["offset"], journal.stat().st_size)

        deliver.reset_mock()
        notify_telegram.watch(self.run, state, "HARD-51", 3, deliver)
        deliver.assert_not_called()

    def test_reports_early_runner_exit_once_without_a_journal(self):
        state = self.run / "progress.json"
        deliver = Mock()
        for _ in range(2):
            notify_telegram.watch(self.run, state, "HARD-51", 3, deliver, active=lambda: False)
        deliver.assert_called_once_with("HARD-51 · RUN ENDED EARLY\n0/3 attempts recorded.")

    def test_acknowledgement_uses_telegram_response_id(self):
        response = BytesIO(b'{"ok":true,"result":{"message_id":42}}')
        with patch.object(notify_telegram, "urlopen", return_value=response) as request:
            self.assertEqual(notify_telegram.send_message("test-token", "test-chat", "example"), 42)
        body = json.loads(request.call_args.args[0].data)
        self.assertEqual(body, {"chat_id": "test-chat", "text": "example"})
