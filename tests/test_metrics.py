from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import _bootstrap  # noqa: F401
from scripts import aggregate_hard51

from agent_evals import aggregate_hard51 as packaged_aggregate, capture_strata, metrics
from agent_evals.occupancy import occupancy


def iso(at):
    return datetime.fromtimestamp(at, timezone.utc).isoformat()


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def write_rows(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def trial(task, start, end, **fields):
    return {"task_id": task, "trial": 1, "started_at": iso(start),
            "elapsed_s": end - start, "reward": 1, **fields}


class MetricsTests(unittest.TestCase):
    def test_sampling_compares_requested_values_with_client_evidence(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp)
            write(run / "receipt.json", {"health": {"sessions": 4}, "sampling": {
                "temperature": 1.0, "top_k": 20, "preserve_thinking": False, "max_tokens": 1024,
            }})
            write_rows(run / "attempts.jsonl", [
                trial("first", 0, 1, result_path="result.json"), trial("second", 1, 2),
            ])
            write(run / "result.json", {})
            (run / "agent").mkdir()
            kwargs = {"temperature": 0.5, "max_completion_tokens": 1024, "api_key": "private",
                      "extra_body": {"chat_template_kwargs": {"preserve_thinking": False}}}
            write(run / "agent/mini-swe-agent.trajectory.json", {
                "info": {"config": {"model": {"model_kwargs": kwargs}}}, "messages": [],
            })
            report = metrics.summarize_wave(run)
        self.assertEqual(report["serving_slots"], 4)
        sampling = report["trajectory_sampling"]
        self.assertEqual(sampling["temperature"], dict(requested=1.0, matched=0, mismatched=1, unobserved=1))
        self.assertEqual(sampling["top_k"]["unobserved"], 2)
        self.assertEqual(sampling["preserve_thinking"]["matched"], 1)
        self.assertEqual(sampling["max_tokens"]["matched"], 1)
        self.assertNotIn("private", json.dumps(report))

    def test_occupancy_counts_boundary_ties_and_clips_intervals(self):
        worker_time, request_time, full_worker_time = occupancy(
            (0, 10), [(0, 6), (2, 10), (6, 10)], [(-1, 6), (4, 8), (8, 11)], 2,
        )
        self.assertEqual(worker_time, {1: 2, 2: 8})
        self.assertEqual(request_time, {1: 8, 2: 2})
        self.assertEqual(full_worker_time, {1: 6, 2: 2})

    def test_legacy_import_resolves_to_package_module(self):
        self.assertIs(aggregate_hard51, packaged_aggregate)

    def test_halogen_matches_both_phases_and_excludes_reused_trials(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp)
            write(run / "run.json", {"concurrency": 2})
            write(run / "receipt.json", {"health": {"slots": 4}})
            (run / "agent").mkdir()
            write(run / "result.json", {"agent_execution": {"started_at": iso(1), "finished_at": iso(9)}})
            write_rows(run / "attempts.jsonl", [
                trial("old", -100, -50, reused=True), trial("first", 0, 10, result_path="result.json"),
                trial("second", 3, 13),
            ])
            timing = {"prompt_n": 10, "cache_n": 0, "prompt_ms": 2000,
                      "predicted_n": 20, "predicted_ms": 1000, "predicted_per_second": 20}
            write(run / "agent/mini-swe-agent.trajectory.json", {"messages": [
                {"role": "assistant", "extra": {"response": {"timings": timing}}},
            ]})
            (run / "telemetry").mkdir()
            (run / "telemetry/halogen-samples.jsonl").touch()
            journal = run / "telemetry/halogen.jsonl"
            completion = {"__REALTIME_TIMESTAMP": "8000000",
                          "MESSAGE": "serve_api: stop 20 tok in 1.00s = 20.00 t/s | prompt 10, prefill 2.00s"}
            write_rows(journal, [completion])
            report = metrics.summarize_wave(run)
            write_rows(journal, [])
            incomplete = metrics.summarize_wave(run, halogen_journal=journal)

        self.assertEqual((report["wall_seconds"], report["completed_trials"], report["serving_slots"]), (13, 2, 4))
        occupancy_report = report["inference"]["occupancy"]
        self.assertEqual(occupancy_report["all_wall"][1]["seconds"], 3)
        self.assertEqual(occupancy_report["while_all_workers_active"][0]["seconds"], 4)
        self.assertEqual(report["throughput"]["generated_tokens"], 20)
        self.assertIsNone(incomplete["inference"]["occupancy"])

    def test_live_open_request_and_missing_capture_events(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp)
            write(run / "wave.json", {"concurrency": 2})
            write(run / "telemetry-before.json", {"activity": {"last_seq": 10}, "work": {"slots_effective": 1}})
            write_rows(run / "attempts.jsonl", [trial("done", 0, 8)])
            write_rows(run / "trial-starts.jsonl", [{"trial": "open/t1", "started_at": iso(4)}])
            events = [
                {"seq": 11, "request_id": "active", "event": "queued", "at": 5},
                {"seq": 12, "request_id": "active", "event": "admitted", "at": 6},
                {"seq": 13, "request_id": "active", "event": "first_token", "at": 9},
            ]
            write_rows(run / "native-events.jsonl", events)
            report = metrics.summarize_wave(run, as_of=10)
            write_rows(run / "native-events.jsonl", [events[0], events[2]])
            incomplete = metrics.summarize_wave(run, as_of=10)

        native = report["strata"]
        self.assertEqual(report["workers"][2]["seconds"], 4)
        self.assertEqual(native["admitted_slots"]["all_wall"][1]["seconds"], 3)
        self.assertEqual(native["coverage"]["unobserved_tail_seconds"], 1)
        self.assertEqual(native["coverage"]["phase_observed_through"], 6)
        self.assertEqual(incomplete["strata"]["coverage"]["missing_events"], 1)
        self.assertIsNone(incomplete["strata"]["admitted_slots"])

    def test_legacy_worker_timestamps_do_not_create_phantom_overlap(self):
        trials = [metrics.Trial("a", (0.0, 5.2), None, None, True),
                  metrics.Trial("b", (5.0, 8.0), None, None, True)]
        self.assertEqual(list(metrics.runner_windows(trials, 1)), [(0, 5.2), (5.2, 8)])

    def test_strata_capture_writes_readable_artifacts_and_returns_wave_exit(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp)
            record = {"id": "request"}
            initial = {"activity": {"last_seq": 0, "events": []}, "work": {}, "instance": {"id": "engine"}}
            event = {"seq": 1, "request_id": "request", "event": "finished", "at": 1}
            finished = {**initial, "activity": {"last_seq": 1, "events": [event]}}

            def fetch(_, path):
                if path == "/metrics?requests=all":
                    return {"requests": []}
                if path == "/metrics":
                    return {"requests": [record]}
                return snapshots.pop(0) if snapshots else finished

            snapshots = [initial]
            with patch.object(capture_strata, "fetch", side_effect=fetch):
                rc = capture_strata.capture(run, "http://unused", [sys.executable, "-c", "raise SystemExit(7)"])
            self.assertEqual(rc, 7)
            self.assertEqual(list(aggregate_hard51.read_jsonl(run / "native-events.jsonl")), [event])
            self.assertEqual(list(aggregate_hard51.read_jsonl(run / "native-requests.jsonl")), [record])
            self.assertTrue((run / "telemetry-after.json").is_file())
