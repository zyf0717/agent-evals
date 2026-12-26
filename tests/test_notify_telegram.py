from collections import Counter
from datetime import datetime, timezone
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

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
        (self.run / "run.json").write_text('{"engine": "Basalt 0.11.0", "serving_slots": 1}')
        actual = notify_telegram.message(self.run, "HARD-51", 51, self.row, Counter(passed=1))
        self.assertEqual(actual, "\n".join((
            "HARD-51 · 1/51",
            "Basalt 0.11.0 · 1 slot · 1 worker",
            "✅ example · 1m 40s",
            "Run total · 1 passed · 0 failed · 100%",
            "Output · 1.0k generated · 160 tok/s decode",
        )))

    def test_pass_percentage_uses_all_completed_attempts(self):
        counts = Counter(passed=2, failed=3, infra=1)
        actual = notify_telegram.message(self.run, "HARD-51", 51, self.row, counts)
        self.assertEqual(actual.splitlines()[3], "Run total · 2 passed · 3 failed · 1 infra · 33.33%")

    def test_in_run_verdicts_survive_restart_without_changing_scores(self):
        rows = []
        for code, reward in (("NonZeroAgentExitCodeError", 1), ("NetworkConnectionError", 0)):
            path = self.run / f"{code}.json"
            path.write_text(json.dumps({"exception_info": {"exception_type": code},
                                        "verifier_result": {"rewards": {"reward": reward}}}))
            rows.append(dict(self.row, task_id=code, result_path=path.name, exception=code,
                             status="infra_error", reward=None))
        journal = self.run / "attempts.jsonl"
        results = self.run / "results.json"
        results.write_text(json.dumps({"trials": rows}))
        state = self.run / "progress.json"
        deliver = Mock()
        write_rows(journal, rows[:1])
        notify_telegram.watch(self.run, state, "wave", 1, deliver)
        self.assertEqual(deliver.call_args.args[0].splitlines()[2], "✅ NonZeroAgentExitCodeError · 1m 40s")
        write_rows(journal, rows)
        notify_telegram.watch(self.run, state, "wave", 2, deliver)
        alert = deliver.call_args.args[0]
        self.assertEqual(alert.splitlines()[2], "❌ NetworkConnectionError · 1m 40s")
        self.assertIn("Run total · 1 passed · 1 failed · 50%", alert)
        self.assertEqual(notify_telegram.preview(self.run, "wave", 2), alert)
        self.assertEqual(json.loads(results.read_text()), {"trials": rows})

    def test_infra_when_no_binary_verifier_result_is_available(self):
        row = dict(self.row, status="infra_error", reward=None, failure_kind="verifier")
        for data in (None, "{", "[1]", "{}", '{"verifier_result":{"rewards":{"reward":true}}}'):
            with self.subTest(data=data):
                path = self.run / row["result_path"]
                if data is None:
                    path.unlink()
                else:
                    path.write_text(data)
                write_rows(self.run / "attempts.jsonl", [row])
                alert = notify_telegram.preview(self.run, "wave", 1)
                self.assertIn("⚠️ example · 1m 40s · infra · verifier", alert)
                self.assertIn("1 infra · 0%", alert)

    def test_estimate_excludes_tools_and_inference(self):
        (self.run / "run.json").write_text('{"engine":"Basalt 0.11.0","serving_slots":1}')
        trajectory = self.run / "agent" / "mini-swe-agent.trajectory.json"
        first = json.loads(trajectory.read_text())["messages"][0]
        messages = [first]
        for tool, reply in [(45, 61.75), (64, 90.75)]:
            messages.append({"role": "tool", "extra": {"timestamp": tool}})
            messages.append({"role": "assistant", "extra": {**first["extra"], "timestamp": reply}})
        trajectory.write_text(json.dumps({"messages": messages}))
        self.assertNotIn("Queue", notify_telegram.message(self.run, "HARD-51", 51, self.row, Counter(passed=1)))

        (self.run / "wave.json").write_text('{"concurrency":4}')
        actual = notify_telegram.message(self.run, "HARD-51", 51, self.row, Counter(passed=1))
        self.assertEqual(actual.splitlines()[-1], "Queue (est.) · 30.0s (30% of wall) · p95 20.0s")

    def test_oversubscribed_gufo_uses_native_queue_or_reports_unavailable(self):
        (self.run / "run.json").write_text('{"engine":"Gufo","serving_slots":1,"concurrency":4}')
        actual = notify_telegram.message(self.run, "HARD-51", 51, self.row, Counter(passed=1))
        self.assertEqual(actual.splitlines()[-1], "Queue · unavailable")
        directory = self.run / "telemetry"
        directory.mkdir()
        msg = ("event=completed prompt_tokens=80 cached_tokens=30 generated_tokens=1000 "
               "ttft_ms=1550 queue_ms=1000 cache_restore_ms=2")
        write_rows(directory / "gufo.jsonl", [{"MESSAGE": msg, "__REALTIME_TIMESTAMP": 42000000}])
        actual = notify_telegram.message(self.run, "HARD-51", 51, self.row, Counter(passed=1))
        self.assertEqual(actual.splitlines()[-1], "Queue · 1.0s (1% of wall) · p95 1.0s")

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
        self.assertEqual(actual.splitlines()[2], "❌ example · 1m 40s")
        self.assertEqual(actual.splitlines()[-1], "Queue · 20.0s (20% of wall) · p95 20.0s")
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
        self.assertIn("Queue · 20.0s (20% of wall) · p95 20.0s", matched)

    def test_deepswe_alert_uses_dataset_name_for_custom_run_ids(self):
        (self.run / "manifest.jsonl").touch()
        (self.run / "run.json").write_text(json.dumps({
            "dataset": "LocalLLaMA/deepswe-mini", "model_slug": "glimmer", "reasoning_effort": "xhigh",
        }))
        label, _, _ = notify_telegram.identity(self.run, None)
        self.assertEqual(label, "DeepSWE-mini · glimmer xhigh")

    def test_wave_workers_and_serving_slots_are_separate_on_second_line(self):
        (self.run / "manifest.jsonl").touch()
        (self.run / "run.json").write_text('{"concurrency": 1, "engine": "Crucible 0.57.0", "serving_slots": 4}')
        (self.run / "wave.json").write_text('{"concurrency": 2}')
        write_rows(self.run / "attempts.jsonl", [self.row])
        label, _, _ = notify_telegram.identity(self.run, "HARD-51")
        actual = notify_telegram.preview(self.run, label, 51)
        self.assertEqual(actual.splitlines()[:2], ["HARD-51 · 1/51", "Crucible 0.57.0 · 4 slots · 2 workers"])

    def test_receipt_supplies_missing_engine_name_and_slots(self):
        (self.run / "run.json").write_text('{"engine": "0.1.79", "concurrency": 4}')
        (self.run / "receipt.json").write_text('{"health": {"service": "strata", "slots": 1}}')
        actual = notify_telegram.message(self.run, "HARD-51", 51, self.row, Counter(passed=1))
        self.assertEqual(actual.splitlines()[1], "Strata 0.1.79 · 1 slot · 4 workers")
        self.assertEqual(actual.splitlines()[-1], "Queue · unavailable")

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
        deliver.assert_called_once_with("HARD-51 · RUN ENDED EARLY\n1 worker\n0/3 attempts recorded.")

    def test_replay_sends_one_comparison_after_all_tasks_and_resumes_without_duplicates(self):
        (self.run / "run.json").write_text('{"agent":"recovery_agents:ExactReplayAgent"}')
        rows = [
            {"task_id": "lost", "trial": 4, "reward": 0},
            {"task_id": "gained", "trial": 4, "reward": 1},
            {"task_id": "timeout", "trial": 4, "reward": 0, "status": "infra_error"},
            {"task_id": "same", "trial": 4, "reward": 1},
        ]
        inputs = {notify_telegram.attempt_key(row): {"source_reward": before}
                  for row, before in zip(rows, (1, 0, 1, 1), strict=True)}
        (self.run / "inputs.json").write_text(json.dumps(inputs))
        journal = self.run / "attempts.jsonl"
        write_rows(journal, rows[:-1])
        state = self.run / "progress.json"
        deliver = Mock(return_value=77)

        notify_telegram.watch(self.run, state, "C4", 4, deliver, active=lambda: False)
        deliver.assert_not_called()
        write_rows(journal, rows)
        (self.run / "results.json").touch()
        notify_telegram.watch(self.run, state, "C4", 4, deliver)
        notify_telegram.watch(self.run, state, "C4", 4, deliver)
        expected = "\n".join((
            "C4", "In-run · 3/4 passed · 1 failed", "Replay · 2/4 passed · 1 failed · 1 unscored",
            "Pass → fail (1) · lost", "Fail → pass (1) · gained", "Unscored (1) · timeout",
        ))
        deliver.assert_called_once_with(expected)
        self.assertEqual(notify_telegram.preview(self.run, "C4", 4), expected)

    def test_replay_reports_flips_by_trial_for_repeated_tasks(self):
        rows = [{"task_id": "same", "trial": i, "reward": 0} for i in (1, 2)]
        write_rows(self.run / "attempts.jsonl", rows)
        inputs = {notify_telegram.attempt_key(row): {"source_reward": 1} for row in rows}
        (self.run / "inputs.json").write_text(json.dumps(inputs))
        message = notify_telegram.replay_message(self.run, "wave", 2)
        self.assertIn("Pass → fail (2) · same t1, same t2", message)

    def test_replay_compares_against_unscored_source_verifier_result(self):
        source = self.run / "original"
        source.mkdir()
        (source / "trial.json").write_text('{"verifier_result":{"rewards":{"reward":0}}}')
        (self.run / "run.json").write_text(json.dumps({"source_run": str(source)}))
        inputs = {notify_telegram.attempt_key(self.row): {
            "source_reward": None, "source_run": source.name, "source_result": "trial.json",
        }}
        (self.run / "inputs.json").write_text(json.dumps(inputs))
        write_rows(self.run / "attempts.jsonl", [self.row])
        message = notify_telegram.replay_message(self.run, "wave", 1)
        self.assertIn("In-run · 0/1 passed · 1 failed", message)
        self.assertIn("Fail → pass (1) · example", message)

    def test_automatic_observer_requires_local_settings_only(self):
        settings = self.run / ".local/state/agent-evals/telegram/default.json"
        settings.parent.mkdir(parents=True)
        with (
            patch.dict(os.environ, {"HOME": str(self.run)}, clear=True),
            patch.object(notify_telegram, "urlopen") as request,
            patch.object(subprocess, "Popen") as launch,
            patch("sys.stderr", new_callable=StringIO) as warnings,
        ):
            notify_telegram.start_observer(self.run)
            self.assertEqual(warnings.getvalue(), "")
            settings.write_text('{"chat_id": 123}')
            notify_telegram.start_observer(self.run)
            os.environ["TELEGRAM_BOT_TOKEN"] = "private-token"
            settings.write_text('{"chat_id": " "}')
            notify_telegram.start_observer(self.run)
            self.assertIn("Warning", warnings.getvalue())
            launch.assert_not_called()

            settings.write_text('{"chat_id": 123}')
            notify_telegram.start_observer(self.run)
            command, = launch.call_args.args
            self.assertIn(str(settings), command)
            self.assertIn("--parent-pid", command)
            self.assertNotIn("private-token", str(command))
            request.assert_not_called()

    def test_frozen_harness_prefers_enclosing_checkout_for_alerts(self):
        checkout = self.run / "src"
        frozen = self.run / "runs/previous/harness/src"
        module = Path("agent_evals/notify_telegram.py")
        with patch.object(notify_telegram, "__file__", str(frozen / module)):
            self.assertEqual(notify_telegram.observer_source(), frozen)
            (checkout / module).parent.mkdir(parents=True)
            (checkout / module).touch()
            self.assertEqual(notify_telegram.observer_source(), checkout)

    def test_unit_observer_uses_external_config_and_does_not_restart_on_rejection(self):
        (self.run / "run.json").write_text('{"unit": "wave.service"}')
        settings = self.run / "settings.json"
        settings.write_text('{"chat_id": 123, "telegram_config": "bot.json"}')
        (self.run / "bot.json").write_text('{"channels":{"telegram":{"botToken":"private-token"}}}')
        with (
            patch.dict(os.environ, {"TELEGRAM_SETTINGS": str(settings)}, clear=True),
            patch.object(subprocess, "run") as launch,
        ):
            notify_telegram.start_observer(self.run)
            command, = launch.call_args.args
            self.assertIn("--unit=wave-tg", command)
            self.assertIn(f"--setenv=PYTHONPATH={notify_telegram.observer_source()}", command)
            self.assertIn("-P", command)
            self.assertIn("--property=Restart=on-abnormal", command)
            self.assertNotIn("private-token", str(command))
            self.assertIn(str(settings), command)

    def test_credential_rejection_stops_without_checkpoint_or_token_in_logs(self):
        write_rows(self.run / "attempts.jsonl", [self.row])
        (self.run / "results.json").touch()
        state = self.run / "progress.json"
        for error in (HTTPError("private-token", 401, "denied", {}, None),
                      BytesIO(b'{"ok":false,"error_code":403}')):
            with (
                patch.object(notify_telegram, "urlopen", side_effect=[error]),
                patch.object(notify_telegram.time, "sleep") as sleep,
                self.assertRaisesRegex(RuntimeError, "Stopping observer") as raised,
            ):
                notify_telegram.watch(self.run, state, "wave", 1,
                                      lambda text: notify_telegram.send_message("private-token", 123, text))
            sleep.assert_not_called()
            self.assertNotIn("private-token", str(raised.exception))
            self.assertFalse(state.exists())

    def test_transient_errors_retry_until_telegram_acknowledges(self):
        response = BytesIO(b'{"ok":true,"result":{"message_id":42}}')
        errors = [OSError("private-token"), HTTPError("", 429, "", {}, None), HTTPError("", 503, "", {}, None)]
        with (
            patch.object(notify_telegram, "urlopen", side_effect=[*errors, response]) as request,
            patch.object(notify_telegram.time, "sleep") as sleep,
            patch("sys.stderr", new_callable=StringIO) as warnings,
        ):
            self.assertEqual(notify_telegram.send_message("test-token", "test-chat", "example"), 42)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [5, 10, 20])
        self.assertEqual(warnings.getvalue().count("Warning"), 3)
        self.assertNotIn("private-token", warnings.getvalue())
        body = json.loads(request.call_args.args[0].data)
        self.assertEqual(body, {"chat_id": "test-chat", "text": "example"})
