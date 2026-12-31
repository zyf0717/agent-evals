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
            "✅ 1/51 · 1 passed · 0 failed · 100%",
            "HARD-51",
            "example · 1m 40s",
            "Basalt C1 · 160 tok/s decode",
            "",
            "Basalt 0.11.0 · 1 slot · 1 worker",
            "Agent · 1m 33s",
            "Output · 1.0k generated · 1 request",
            "Decode · 160 tok/s · 0m 06s",
            "Effective · 10.0 tok/s",
            "Prefill · 0.5s",
            "Peak input · 80",
            "Cache reuse · 37.50%",
        )))

    def test_halogen_details_use_weighted_counts_and_preserve_zeroes(self):
        (self.run / "receipt.json").write_text(json.dumps({
            "resolved_model": "halogen-qwen", "health": {"version": {"engine": "0.22"}, "context": 200},
        }))
        (self.run / "result.json").write_text(json.dumps({
            "verifier": {"started_at": stamp(94), "finished_at": stamp(99)},
            "verifier_result": {"rewards": {"f2p_passed": 0, "f2p_total": 2, "p2p_passed": 8, "p2p_total": 9}},
        }))
        trajectory = self.run / "agent" / "mini-swe-agent.trajectory.json"
        data = json.loads(trajectory.read_text())
        data["info"] = {"context": {"n_compactions": 0}}
        timing = data["messages"][0]["extra"]["response"]["timings"]
        timing["speculation"] = {"head": {"drafted": 10, "accepted": 2}}
        second = dict(timing, cache_n=90, prompt_n=30, speculation={"head": {"drafted": 30, "accepted": 24}})
        data["messages"].append({"role": "assistant", "extra": {"response": {"timings": second}}})
        trajectory.write_text(json.dumps(data))
        alert = notify_telegram.message(self.run, "wave", 1, self.row, Counter(passed=1))
        for detail in ("Halogen 0.22", "Verification · 0m 05s", "Prompt · 1.0s", "Peak input · 120 / 200 · 60%",
                       "Cache reuse · 60.00%", "Compactions · 0", "Draft acceptance · 65.0%",
                       "New tests · 0/2 passed", "Regression tests · 8/9 passed"):
            self.assertIn(detail, alert)

    def test_crucible_prefill_requires_native_match(self):
        (self.run / "run.json").write_text('{"engine":"Crucible"}')
        entry = {"output_dir": notify_telegram.attempt_key(self.row), "seed": "trial"}
        write_rows(self.run / "manifest.jsonl", [entry])
        alert = notify_telegram.message(self.run, "wave", 1, self.row, Counter(passed=1))
        self.assertNotIn("Prefill", alert)
        directory = self.run / "telemetry"
        directory.mkdir()
        event = {"prompt_tokens": 80, "cached_tokens": 30, "completion_tokens": 1000,
                 "client_request_id": notify_telegram.harbor.crucible_trial_id(entry),
                 "decode_s": 6.25, "queue_s": 1.0, "prefill_s": 0.3}
        write_rows(directory / "crucible.jsonl", [
            {"MESSAGE": "crucible_turn " + json.dumps(event), "__REALTIME_TIMESTAMP": 42000000},
        ])
        alert = notify_telegram.message(self.run, "wave", 1, self.row, Counter(passed=1))
        self.assertIn("Prefill · 0.3s", alert)
        self.assertIn("Queue · 1.0s", alert)

    def test_progress_excludes_reused_and_future_trials_and_keeps_preview_offline(self):
        (self.run / "receipt.json").write_text('{"base_url":"http://localhost/v1"}')
        (self.run / "metrics-before.txt").write_text("llamacpp:tokens_predicted_total 100")
        write_rows(self.run / "trial-starts.jsonl", [
            {"trial": notify_telegram.attempt_key(self.row), "started_at": stamp(10)},
            {"trial": "other/t1", "started_at": stamp(15)},
            {"trial": "later/t1", "started_at": stamp(130)},
        ])
        write_rows(self.run / "attempts.jsonl", [
            dict(self.row, task_id="old", reused=True), dict(self.row, started_at=stamp(10)),
        ])
        with patch.object(notify_telegram.receipts, "http_get_text") as fetch:
            alert = notify_telegram.preview(self.run, "wave", 4)
            fetch.assert_not_called()
        self.assertIn("Run · 1m 40s elapsed · 1 active · 2 remaining", alert)
        self.assertNotIn("ETA", alert)
        self.assertNotIn("Endpoint", alert)

    def test_live_eta_uses_task_history_and_median_completed_wall_speed(self):
        run = self.run / "current"
        run.mkdir()
        meta = dict(dataset="mini", dataset_revision="v1", model_slug="qwen4", reasoning_effort="xhigh")
        (run / "run.json").write_text(json.dumps(dict(meta, engine="Basalt", model_slug="qwen4-nvfp4")))
        (run / "metrics-before.txt").write_text("llamacpp:tokens_predicted_total 100")
        manifest = [dict(task_id=task, trial=1, seed="seed", output_dir=f"{task}/t1")
                    for task in ("old", "first", "second", "stalled", "active", "queued")]
        write_rows(run / "manifest.jsonl", manifest)
        write_rows(run / "trial-starts.jsonl", [
            {"trial": "stalled/t1", "started_at": stamp(0)}, {"trial": "first/t1", "started_at": stamp(0)},
            {"trial": "second/t1", "started_at": stamp(180)}, {"trial": "active/t1", "started_at": stamp(405)},
        ])
        row = dict(self.row, task_id="stalled", started_at=stamp(0), elapsed_s=1000)
        write_rows(run / "attempts.jsonl", [
            dict(self.row, task_id="old", reused=True),
            dict(row, task_id="first", elapsed_s=180),
            dict(row, task_id="second", started_at=stamp(180), elapsed_s=225),
            row,
        ])
        (run / "result.json").write_text('{"agent_result":{"n_output_tokens":9000}}')
        for name, tokens, effort in (("first", 3000, "xhigh"), ("second", 4000, "xhigh"),
                                     ("outlier", 50000, "xhigh"), ("other", 100, "high")):
            prior = self.run / name
            prior.mkdir()
            (prior / "run.json").write_text(json.dumps(dict(meta, engine="Gufo", reasoning_effort=effort)))
            (prior / "result.json").write_text(json.dumps({"agent_result": {"n_output_tokens": tokens}}))
            write_rows(prior / "attempts.jsonl", [
                dict(row, task_id="active"), dict(row, task_id="queued"),
                dict(row, task_id="active", reused=True, result_path="missing"),
            ])

        receipt = {"base_url": "http://localhost/v1"}
        with (patch.object(notify_telegram.time, "time", return_value=1000),
              patch.object(notify_telegram.receipts, "http_get_text",
                           return_value="llamacpp:tokens_predicted_total 28100")):
            lines = list(notify_telegram.run_progress(run, receipt, 1, 2, row, 4, 6, live=True))
            write_rows(run / "manifest.jsonl", [*manifest, dict(manifest[-1], task_id="new", output_dir="new/t1")])
            partial = list(notify_telegram.run_progress(run, receipt, 1, 2, row, 4, 7, live=True))
            self.assertEqual(partial, [
                "Run · 16m 40s elapsed · 1 active · 3 remaining",
                datetime.fromtimestamp(1137.5).astimezone().strftime("ETA (est.) · %H:%M %Z")
                + " · 11.0k left at 80.0 tok/s",
                "Endpoint · 28.0 tok/s",
            ])
            write_rows(run / "manifest.jsonl", manifest)
        # 2 × 4000 expected less 1000 in flight, at 2 workers × median(50, 40, 9).
        self.assertEqual(lines[1], datetime.fromtimestamp(1087.5).astimezone().strftime("ETA (est.) · %H:%M %Z")
                         + " · 7.0k left at 80.0 tok/s")
        done = {notify_telegram.attempt_key(r): r for r in notify_telegram.read_jsonl(run / "attempts.jsonl")}
        self.assertEqual(notify_telegram.estimate_remaining(run, done, {"active/t1"}, 35000, 2), (4000, 80))
        write_rows(run / "manifest.jsonl", manifest[:-1])
        self.assertEqual(notify_telegram.estimate_remaining(run, done, {"active/t1"}, 28000, 2), (3000, 40))
        (run / "run.json").write_text(json.dumps(dict(meta, dataset_revision="v2")))
        self.assertIsNone(notify_telegram.estimate_remaining(run, done, {"active/t1"}, 28000, 2))

    def eta_runs(self, pending, history):
        current, prior = self.run / "current", self.run / "prior"
        for run in (current, prior):
            run.mkdir()
            (run / "run.json").write_text('{"model_slug":"flash-next","reasoning_effort":"xhigh"}')
        write_rows(current / "manifest.jsonl", [
            dict(task_id=task, trial=1, seed="seed", output_dir=f"{task}/t1") for task in pending
        ])
        rows = []
        for i, (task, tokens, fields) in enumerate(history, 1):
            path = prior / f"{i}.json"
            path.write_text(json.dumps({"agent_result": {"n_output_tokens": tokens}}))
            rows.append(dict(self.row, task_id=task, trial=i, result_path=path.name, **fields))
        write_rows(prior / "attempts.jsonl", rows)
        (current / "result.json").write_text('{"agent_result":{"n_output_tokens":2000}}')
        return current

    def test_eta_uses_completed_agent_output_after_verifier_timeouts(self):
        task = "koota-composite-trait-aspects"
        timeout = dict(status="infra_error", failure_kind="verifier", exception="VerifierTimeoutError", reward=None)
        run = self.eta_runs([task], [
            (task, 155210, timeout), (task, 147773, timeout), (task, 143220, timeout),
            (task, 500, dict(status="infra_error", failure_kind="agent", exception="AgentTimeoutError")),
            (task, 500, dict(reused=True)), (task, 500, dict(replayed=True)), ("other", 1000, {}),
        ])
        done = {"done/t1": dict(self.row, **timeout)}
        self.assertEqual(notify_telegram.estimate_remaining(run, done, {f"{task}/t1"}, 3000, 4), (146773, 20))

    def test_eta_falls_back_to_median_task_demand_without_weighting_repeats(self):
        run = self.eta_runs(["unknown"], [
            ("small", 2000, {}), ("small", 4000, {}), ("large", 9000, {}),
            ("unknown", 500, dict(status="infra_error", failure_kind="endpoint")),
        ])
        done = {"done/t1": self.row}
        self.assertEqual(notify_telegram.estimate_remaining(run, done, set(), 2000, 2), (6000, 20))

    def test_eta_ignores_bad_samples_and_credits_only_known_in_flight_output(self):
        invalid = [None, True, "1000", 0, -1, float("nan"), float("inf")]
        run = self.eta_runs(["active"], [("active", value, {}) for value in [*invalid, 5000]])
        estimate = notify_telegram.estimate_remaining
        active = {"active/t1"}
        done = {"done/t1": self.row}
        for value in invalid:
            with self.subTest(value=value):
                (run / "bad.json").write_text(json.dumps({"agent_result": {"n_output_tokens": value}}))
                bad = {"bad/t1": dict(self.row, result_path="bad.json")}
                self.assertEqual(estimate(run, done | bad, active, 5000, 2), (5000, 20))
                self.assertIsNone(estimate(run, bad, active, 5000, 2))
                untimed = {"untimed/t1": dict(self.row, elapsed_s=value)}
                self.assertEqual(estimate(run, done | untimed, active, 5000, 2), (4000, 20))
                self.assertIsNone(estimate(run, untimed, active, 5000, 2))
                self.assertIsNone(estimate(run, done, active, value, 2))

    def test_live_alert_keeps_eta_when_latest_trial_lacks_usable_timing(self):
        run = self.eta_runs(["active"], [("active", 5000, {})])
        (run / "receipt.json").write_text('{"base_url":"http://localhost/v1"}')
        (run / "metrics-before.txt").write_text("llamacpp:tokens_predicted_total 0")
        write_rows(run / "trial-starts.jsonl", [{"trial": "active/t1", "started_at": stamp(0)}])
        for wall in (None, float("nan")):
            latest = dict(self.row, task_id="latest", elapsed_s=wall)
            write_rows(run / "attempts.jsonl", [self.row, latest])
            with patch.object(notify_telegram.receipts, "http_get_text",
                              return_value="llamacpp:tokens_predicted_total 5000"):
                alert = notify_telegram.message(run, "wave", 3, latest, Counter(passed=2), live=True)
            self.assertIn("ETA (est.)", alert)
            self.assertIn("4.0k left at 20.0 tok/s", alert)

    def test_live_counters_only_for_latest_attempt_and_fail_open(self):
        (self.run / "receipt.json").write_text('{"base_url":"http://localhost/v1"}')
        (self.run / "metrics-before.txt").write_text("llamacpp:tokens_predicted_total 100")
        write_rows(self.run / "trial-starts.jsonl", [{"trial": "first/t1", "started_at": stamp(0)}])
        write_rows(self.run / "attempts.jsonl", [dict(self.row, task_id="first", started_at=stamp(0)),
                                                 dict(self.row, started_at=stamp(100))])
        for sample, expected in (("llamacpp:tokens_predicted_total 2100", True), (TimeoutError(), False)):
            with (
                self.subTest(sample=sample),
                patch.object(notify_telegram.time, "time", return_value=200),
                patch.object(notify_telegram.time, "sleep"),
                patch.object(notify_telegram.receipts, "http_get_text", side_effect=[sample]) as fetch,
            ):
                deliver = Mock()
                notify_telegram.watch(self.run, self.run / str(expected), "wave", 2, deliver,
                                      active=Mock(side_effect=[True, False]))
                fetch.assert_called_once_with("http://localhost/metrics", timeout=2)
                self.assertEqual(deliver.call_count, 2)
                self.assertEqual("Endpoint · 10.0 tok/s" in deliver.call_args.args[0], expected)

    def test_endpoint_deltas_skip_resets_and_overlapping_busy_clocks(self):
        (self.run / "metrics-before.json").write_text(
            '{"started":1,"totals":{"written":100,"prompt_ms":300,"decode_ms":700}}')
        final = self.run / "metrics-after.json"
        final.write_text('{"started":1,"totals":{"written":2100,"prompt_ms":1300,"decode_ms":89700}}')
        summary = notify_telegram.endpoint_summary
        self.assertEqual(summary(self.run, {}, 1, 100, False), ("Endpoint · 20.0 tok/s · 90% busy (est.)", 2000))
        self.assertEqual(summary(self.run, {}, 2, 100, False), ("Endpoint · 20.0 tok/s", 2000))
        final.write_text('{"started":2,"totals":{"written":2100}}')
        self.assertIsNone(summary(self.run, {}, 1, 100, False))

    def test_pass_percentage_uses_all_completed_attempts(self):
        counts = Counter(passed=2, failed=3, infra=1)
        actual = notify_telegram.message(self.run, "HARD-51", 51, self.row, counts)
        self.assertEqual(actual.splitlines()[0], "✅ 6/51 · 2 passed · 3 failed · 1 infra · 33.33%")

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
        self.assertEqual(deliver.call_args.args[0].splitlines()[2], "NonZeroAgentExitCodeError · 1m 40s")
        write_rows(journal, rows)
        notify_telegram.watch(self.run, state, "wave", 2, deliver)
        alert = deliver.call_args.args[0]
        self.assertEqual(alert.splitlines()[2], "NetworkConnectionError · 1m 40s")
        self.assertIn("❌ 2/2 · 1 passed · 1 failed · 50%", alert)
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
                self.assertTrue(alert.startswith("⚠️ 1/1"))
                self.assertIn("example · 1m 40s · infra · verifier", alert)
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
        summary, details = actual.split("\n\n")
        self.assertIn("Basalt C4 · 160 tok/s decode · 30% queue (est.)", summary)
        self.assertIn("Queue (est.) · 30.0s · p95 20.0s", details)

    def test_oversubscribed_gufo_requires_native_queue(self):
        (self.run / "run.json").write_text('{"engine":"Gufo","serving_slots":1,"concurrency":4}')
        actual = notify_telegram.message(self.run, "HARD-51", 51, self.row, Counter(passed=1))
        self.assertNotIn("Queue", actual)
        directory = self.run / "telemetry"
        directory.mkdir()
        msg = ("event=completed prompt_tokens=80 cached_tokens=30 generated_tokens=1000 "
               "ttft_ms=1550 queue_ms=1000 cache_restore_ms=2")
        write_rows(directory / "gufo.jsonl", [{"MESSAGE": msg, "__REALTIME_TIMESTAMP": 42000000}])
        actual = notify_telegram.message(self.run, "HARD-51", 51, self.row, Counter(passed=1))
        self.assertIn("1% queue", actual.splitlines()[3])
        self.assertIn("Queue · 1.0s · p95 1.0s", actual)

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
        self.assertTrue(actual.startswith("❌ 1/51"))
        self.assertIn("Queue · 20.0s · p95 20.0s", actual)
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
        self.assertIn("Queue · 20.0s · p95 20.0s", matched)

    def test_deepswe_alert_uses_dataset_name_for_custom_run_ids(self):
        (self.run / "manifest.jsonl").touch()
        (self.run / "run.json").write_text(json.dumps({
            "dataset": "LocalLLaMA/deepswe-mini", "model_slug": "glimmer", "reasoning_effort": "xhigh",
        }))
        label, _, _ = notify_telegram.identity(self.run, None)
        self.assertEqual(label, "DeepSWE-mini · glimmer xhigh")

    def test_saved_telegram_label_is_free_text_and_cli_override_is_temporary(self):
        (self.run / "manifest.jsonl").touch()
        write_rows(self.run / "attempts.jsonl", [self.row])
        saved = "🧪 My model (A/B) · lab box #2 · final rerun"
        (self.run / "run.json").write_text(json.dumps({"telegram_label": saved, "model_slug": "fixture"}))
        for args, expected in [(["--label", "One-off preview"], "One-off preview"), ([], saved)]:
            with patch("sys.stdout", new_callable=StringIO) as output:
                self.assertEqual(notify_telegram.main([str(self.run), "--preview", *args]), 0)
                self.assertEqual(output.getvalue().splitlines()[1], expected)

    def test_headline_uses_wave_workers_and_details_include_serving_slots(self):
        (self.run / "manifest.jsonl").touch()
        (self.run / "run.json").write_text('{"concurrency": 1, "engine": "Crucible 0.57.0", "serving_slots": 4}')
        (self.run / "wave.json").write_text('{"concurrency": 2}')
        write_rows(self.run / "attempts.jsonl", [self.row])
        label, _, _ = notify_telegram.identity(self.run, "HARD-51")
        actual = notify_telegram.preview(self.run, label, 51)
        summary, details = actual.split("\n\n")
        self.assertIn("Crucible C2", summary)
        self.assertIn("Crucible 0.57.0 · 4 slots · 2 workers", details)

    def test_receipt_supplies_missing_engine_name_and_slots(self):
        (self.run / "run.json").write_text('{"engine": "0.1.79", "concurrency": 4}')
        (self.run / "receipt.json").write_text('{"health": {"service": "strata", "slots": 1}}')
        actual = notify_telegram.message(self.run, "HARD-51", 51, self.row, Counter(passed=1))
        self.assertIn("Strata 0.1.79 · 1 slot · 4 workers", actual)
        self.assertNotIn("Queue", actual)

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
            "", "Pass → fail (1) · lost", "Fail → pass (1) · gained", "Unscored (1) · timeout",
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

    def test_telegram_collapses_only_details_with_utf16_offsets_and_literal_text(self):
        label = "DeepSWE-mini · 🧪 <Qwen> & friends"
        text = notify_telegram.message(self.run, label, 16, self.row, Counter(passed=7, failed=5))
        response = BytesIO(b'{"ok":true,"result":{"message_id":42}}')
        with patch.object(notify_telegram, "urlopen", return_value=response) as request:
            notify_telegram.send_message("token", 123, text)
        body = json.loads(request.call_args.args[0].data)
        summary, details = text.split("\n\n", 1)
        self.assertEqual(body["text"], f"{summary}\n{details}")
        self.assertNotIn("parse_mode", body)
        encoded = body["text"].encode("utf-16-le")

        def span(entity):
            start = entity["offset"] * 2
            return encoded[start:start + entity["length"] * 2].decode("utf-16-le")

        bold, quote = body["entities"]
        self.assertEqual(bold["type"], "bold")
        self.assertEqual(span(bold), "✅ 12/16 · 7 passed · 5 failed · 58.33%")
        self.assertEqual(quote["type"], "expandable_blockquote")
        self.assertEqual(span(quote), details)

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
        self.assertEqual(body, {"chat_id": "test-chat", "text": "example",
                                "entities": [{"type": "bold", "offset": 0, "length": 7}]})
