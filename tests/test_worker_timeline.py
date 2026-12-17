from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

import _bootstrap  # noqa: F401
from scripts.hard51_charts import worker_timeline as chart
from scripts.hard51_charts.timeline_output import PALETTE


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def attempt(run, start, end, **phases):
    run.mkdir()
    result = {key: {"started_at": iso(lo), "finished_at": iso(hi)}
              for key, (lo, hi) in phases.items()}
    (run / "result.json").write_text(json.dumps(result))
    row = {"task_id": "example", "trial": 1, "started_at": iso(start),
           "elapsed_s": end - start, "result_path": "result.json", "reward": None}
    (run / "attempts.jsonl").write_text(json.dumps(row) + "\n")


def native_events(run, events):
    for stage, seq in (("before", 0), ("after", len(events))):
        snapshot = {"instance": {"id": "strata"}, "activity": {"last_seq": seq}}
        (run / f"telemetry-{stage}.json").write_text(json.dumps(snapshot))
    (run / "native-events.jsonl").write_text("".join(
        json.dumps(dict(seq=i, request_id=k, event=kind, at=t)) + "\n"
        for i, (k, kind, t) in enumerate(events, 1)))


class WorkerTimelineTests(unittest.TestCase):
    def test_html_embeds_themed_svg_and_escapes_run_label(self):
        with TemporaryDirectory() as tmp:
            run, out = Path(tmp) / "run", Path(tmp) / "chart.html"
            attempt(run, 0, 5, agent_setup=(1, 4))
            chart.main(["--run", "1", str(run), "--label", "A & B </title><script>", "--out", str(out)])
            page = out.read_text()
            self.assertIn("<title>A &amp; B &lt;/title&gt;&lt;script&gt;", page)
            self.assertNotIn("</title><script>", page)
            self.assertIn("hard51Theme", page)
            self.assertNotIn("<script src=", page)
            self.assertIn("--paper: light-dark(", page)
            svg = ET.fromstring(page[page.index("<svg "):page.index("</svg>") + 6])
            bars = svg.findall(".//{*}rect[@fill='var(--setup)'][{*}title]")
            self.assertEqual(len(bars), 3)  # Agent setup and both runner gaps

    def test_phase_contrast_decreases_from_inference_to_idle_in_both_themes(self):
        def luminance(color):
            rgb = (v / 255 for v in bytes.fromhex(color[1:]))
            linear = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb)
            return sum(w * v for w, v in zip((0.2126, 0.7152, 0.0722), linear))

        order = ("inference", "queue", "other", "setup", "verifier", "idle")
        light, dark = zip(*(PALETTE[key] for key in order))
        for steps in (light, reversed(dark)):
            values = list(map(luminance, steps))
            self.assertTrue(all(a < b for a, b in zip(values, values[1:])), values)

    def test_slots_use_runner_clock_and_reject_excess_overlap(self):
        def trial(key, start, end):
            return chart.Trial(key, (start, end), None, None, True)

        a, b = trial("a", 0, 12), trial("b", 0, 8.5)
        wave = chart.assign_lanes([trial("c", 8, 14), b, a], 2)
        self.assertEqual(wave.wall, 14)
        self.assertEqual([[t.key for t, _ in lane] for lane in wave.lanes], [["b", "c"], ["a"]])
        self.assertEqual(wave.lanes[0][1].trial.window, (8.5, 14))  # Legacy rounded start
        with self.assertRaisesRegex(ValueError, "simultaneous"):
            chart.assign_lanes([a, b, trial("c", 7, 10)], 2)

    def test_phase_gaps_and_invalid_order(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp) / "run"
            attempt(run, 0, 12, environment_setup=(1, 2), agent_setup=(2, 4),
                    agent_execution=(4, 8), verifier=(9, 11))
            trial = chart.read_wave(1, [run]).lanes[0][0].trial
            self.assertEqual(list(chart.phases(trial)), [
                ("runner", 0, 1), ("environment_setup", 1, 2), ("agent_setup", 2, 4),
                ("agent_execution", 4, 8), ("runner", 8, 9), ("verifier", 9, 11),
                ("runner", 11, 12),
            ])
            bad = run.parent / "bad"
            attempt(bad, 0, 12, agent_setup=(1, 5), agent_execution=(4, 8))
            with self.assertRaisesRegex(ValueError, "agent_execution"):
                chart.render([chart.read_wave(1, [bad])], "test")

    def test_comparison_retains_failed_setup_retry_and_idle_gap_on_same_scale(self):
        with TemporaryDirectory() as tmp:
            base, retry, other, out = [Path(tmp) / name for name in ("base", "retry", "other", "chart.svg")]
            attempt(base, 0, 3, environment_setup=(0, 1), agent_setup=(1, 3))
            attempt(retry, 5, 10, agent_execution=(5, 9))
            attempt(other, 100, 120, agent_execution=(100, 104))
            chart.main(["--run", "1", str(base), str(retry), "--run", "2", str(other),
                        "--label", "A & B", "--out", str(out)])
            svg = ET.parse(out)
            labels = [t.text for t in svg.findall(".//{*}text")]
            self.assertIn("A & B", labels)
            self.assertTrue(any("2 attempts · 1 retry" in label for label in labels))
            self.assertEqual(labels.count("Unmeasured"), 1)
            self.assertEqual(labels.count("Idle"), 1)  # Legend only
            first = labels.index("Worker 1")
            self.assertEqual(labels[first + 1:first + 6], ["—", "—", "—", "40.0%", "0.0%"])
            self.assertEqual(labels.count("—"), 6)  # Both agent phases lack request timings
            bars = svg.findall(f".//{{*}}rect[@fill='{PALETTE['unknown'][0]}'][{{*}}title]")
            self.assertEqual(len(bars), 2)
            self.assertEqual(bars[0].get("width"), bars[1].get("width"))
            self.assertAlmostEqual(float(bars[0].get("x")) - float(bars[1].get("x")),
                                   (chart.RIGHT - chart.LEFT) / 4)

    def test_open_attempt_needs_explicit_snapshot_and_has_no_invented_phases(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "attempts.jsonl").touch()
            row = {"trial": "running/t1", "started_at": iso(1)}
            (run / "trial-starts.jsonl").write_text(json.dumps(row) + "\n")
            with self.assertRaisesRegex(ValueError, "--live"):
                chart.read_wave(1, [run])
            wave = chart.read_wave(1, [run], as_of=11)
            self.assertEqual(list(chart.phases(wave.lanes[0][0].trial)), [("unknown", 1, 11)])
            svg = chart.render([wave], "test").svg()
            self.assertIn("In progress", svg)
            self.assertEqual(svg.count("—"), 5)

    def test_interrupted_final_step_requires_console_and_cache_continuity(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp) / "run"
            attempt(run, 0, 20, agent_execution=(1, 18))
            result = run / "result.json"
            data = json.loads(result.read_text())
            data["exception_info"] = {"exception_type": "NonZeroAgentExitCodeError"}
            result.write_text(json.dumps(data))
            native_events(run, [(1, "queued", 2), (1, "admitted", 3), (1, "finished", 5),
                                (2, "queued", 9), (2, "admitted", 10), (2, "finished", 13)])
            records = run / "native-requests.jsonl"
            first = dict(id=1, reused=0, prompt_read=10, engine_generated=5, prompt_ms=500, decode_ms=1500)
            last = dict(id=2, reused=14, prompt_read=2, engine_generated=8, prompt_ms=500, decode_ms=2400)
            records.write_text(json.dumps(first) + "\n" + json.dumps(last) + "\n")
            agent = run / "agent"
            agent.mkdir()
            timings = dict(cache_n=0, prompt_n=10, predicted_n=5, prompt_ms=500, predicted_ms=1500)
            messages = [{"role": "assistant", "extra": {"timestamp": 6, "response": {"timings": timings}}},
                        {"role": "tool", "extra": {"timestamp": 8}}]
            (agent / "mini-swe-agent.trajectory.json").write_text(json.dumps(
                {"info": {"model_stats": {"api_calls": 1}}, "messages": messages}))
            with self.assertRaisesRegex(ValueError, "uniquely attribute"):
                chart.read_wave(1, [run])
            (agent / "mini-swe-agent.txt").write_text("mini-swe-agent (step 2, $0.00):\n")
            wave = chart.read_wave(1, [run])
            self.assertEqual(wave.requests[wave.lanes[0][0].trial], [
                chart.Request(2, 3, 5, 2), chart.Request(9, 10, 13, 2.9)])
            last["reused"] = 12
            records.write_text(json.dumps(first) + "\n" + json.dumps(last) + "\n")
            with self.assertRaisesRegex(ValueError, "uniquely attribute"):
                chart.read_wave(1, [run])

    def test_queue_and_execution_match_individual_workers_across_retry_recorders(self):
        with TemporaryDirectory() as tmp:
            base, retry = (Path(tmp) / name for name in ("base", "retry"))
            for path, tokens in [(base, 10), (retry, 20)]:
                attempt(path, 0, 20, agent_execution=(1, 19))
                timings = dict(cache_n=0, prompt_n=tokens, predicted_n=5,
                               prompt_ms=500, predicted_ms=1500)
                (path / "agent").mkdir()
                msg = {"role": "assistant", "extra": {"timestamp": 19, "response": {"timings": timings}}}
                (path / "agent/mini-swe-agent.trajectory.json").write_text(json.dumps({"messages": [msg]}))
                # Both recorders saw both requests. The second spent five seconds queued.
                native_events(path, [(10, "queued", 2), (10, "admitted", 3), (20, "queued", 4),
                                     (10, "finished", 5), (20, "admitted", 9), (20, "finished", 11)])
                (path / "native-requests.jsonl").write_text("".join(
                    json.dumps(dict(id=k, reused=0, prompt_read=k, engine_generated=5,
                                    prompt_ms=500, decode_ms=1500)) + "\n" for k in (10, 20)))
            wave = chart.read_wave(2, [base, retry])
            self.assertEqual(sum(map(len, wave.requests.values())), 2)
            trial = wave.lanes[1][0].trial
            self.assertEqual(list(chart.phases(trial, wave.requests[trial])), [
                ("runner", 0, 1), ("other", 1, 4), ("queue", 4, 9), ("inference", 9, 11),
                ("other", 11, 19), ("runner", 19, 20),
            ])
            svg = ET.fromstring(chart.render([wave], "test").svg())
            labels = [t.text for t in svg.findall(".//{*}text")]
            self.assertNotIn("Unmeasured", labels)
            header = labels.index("Inference")
            self.assertEqual(labels[header:header + 5], ["Inference", "Queue", "Tools", "Setup", "Verify"])
            second = labels.index("Worker 2")
            self.assertEqual(labels[second + 1:second + 6], ["10.0%", "25.0%", "55.0%", "10.0%", "0.0%"])
            (retry / "native-events.jsonl").write_text("")
            (base / "native-events.jsonl").write_text("")
            with self.assertRaisesRegex(ValueError, "incomplete Strata"):
                chart.read_wave(2, [base, retry])
