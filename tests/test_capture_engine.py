import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import _bootstrap  # noqa: F401
from agent_evals import capture_engine, telemetry
from agent_evals.harbor import crucible_trial_id


class CaptureTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run = Path(temp.name)
        self.directory = self.run / "telemetry"
        self.directory.mkdir()
        self.args = SimpleNamespace(engine="halogen", endpoint="http://localhost", device=self.run)
        timing = dict(cache_n=12, prompt_n=3, predicted_n=5, predicted_ms=123.45, prompt_ms=234)
        self.response = ("task/t1", (1, 4), {"timings": timing}, 3, None)

    def write(self, name, *rows):
        (self.directory / name).write_text("".join(json.dumps(row) + "\n" for row in rows))

    def test_halogen_counter_format_and_outage(self):
        (self.run / "gpu_busy_percent").write_text("53\n")
        with patch.object(capture_engine, "fetch", side_effect=[
            "# HELP counter\nllamacpp:tokens_predicted_total 12\n", TimeoutError("timeout"),
        ]):
            good, gap = (capture_engine.sample(self.args) for _ in range(2))
        self.assertEqual(good["values"], {"llamacpp:tokens_predicted_total": 12})
        self.assertEqual(gap["gpu_busy_pct"], 53)
        self.assertEqual(gap["metrics_error"], "timeout")
        self.assertNotIn("values", gap)

    def test_basalt_rolling_requests_deduplicate_per_instance(self):
        self.args.engine = "basalt"
        request = dict(id="r1", time=2, path="/v1/chat/completions", prompt_tokens=15, reused=12,
                       output_tokens=5, ttft_s=0.25, prompt_ms=234)
        with patch.object(capture_engine, "fetch", return_value=json.dumps({"started": 0, "requests": [request]})):
            sample = capture_engine.sample(self.args)
        self.write("basalt-samples.jsonl", sample, sample, {"metrics_error": "unavailable"})
        report = telemetry.engine_metrics(self.run, [self.response])
        self.assertEqual(report["seconds"]["ttft_s"]["p50"], 0.25)
        self.assertIsNone(report["seconds"]["queue_s"])
        self.assertEqual(report["metrics_errors"], 1)
        self.write("basalt-samples.jsonl", sample, {"metrics": {"started": 1, "requests": [request]}})
        self.assertEqual(telemetry.engine_metrics(self.run, [self.response])["coverage"]["matched_requests"], 0)

    def test_gufo_matches_within_execution_and_rejects_multiple_claims(self):
        self.write("gufo-samples.jsonl", {"gpu_busy_pct": 99})
        msg = ("[http] request=r1 event=completed method=POST path=/v1/chat/completions "
               "prompt_tokens=15 cached_tokens=12 generated_tokens=5 ttft_ms=300 queue_ms=25 cache_restore_ms=2")
        self.write("gufo.jsonl", *({"MESSAGE": msg, "__REALTIME_TIMESTAMP": t} for t in (2000000, 6000000)))
        report = telemetry.engine_metrics(self.run, [self.response])
        self.assertEqual(report["host"]["gpu_busy_pct"]["max"], 99)
        self.assertEqual(report["seconds"]["queue_s"]["p95"], 0.025)
        duplicate = telemetry.engine_metrics(self.run, [self.response] * 2)
        self.assertEqual(duplicate["coverage"]["matched_requests"], 0)

    def test_crucible_checks_trial_and_rounded_decode_duration(self):
        entry = {"output_dir": "task/t1", "seed": "run:task:t1"}
        (self.run / "manifest.jsonl").write_text(json.dumps(entry) + "\n")
        self.write("crucible-samples.jsonl")
        turn = dict(prompt_tokens=15, cached_tokens=12, completion_tokens=5, ttft_s=1, prefill_s=0.3,
                    client_request_id=crucible_trial_id(entry), decode_s=0.1235)
        rows = [turn, turn | {"client_request_id": "unrelated"}, turn | {"decode_s": 0.124}]
        self.write("crucible.jsonl", *({"MESSAGE": "crucible_turn " + json.dumps(row),
                                       "__REALTIME_TIMESTAMP": "2000000"} for row in rows))
        report = telemetry.engine_metrics(self.run, [self.response])
        self.assertEqual(report["coverage"], {"matched_requests": 1, "trajectory_requests": 1})
        self.assertEqual(report["seconds"]["prefill_s"]["p50"], 0.3)
        self.assertEqual(report["seconds"]["ttft_s"]["p50"], 1)
