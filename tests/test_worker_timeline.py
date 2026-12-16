from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

import _bootstrap  # noqa: F401
from scripts.hard51_charts import worker_timeline as chart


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


class WorkerTimelineTests(unittest.TestCase):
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
            attempt(base, 0, 3, agent_setup=(1, 3))
            attempt(retry, 5, 10, agent_execution=(5, 9))
            attempt(other, 100, 120, agent_execution=(100, 104))
            chart.main(["--run", "1", str(base), str(retry), "--run", "2", str(other),
                        "--label", "A & B", "--out", str(out)])
            svg = ET.parse(out)
            labels = [t.text for t in svg.findall(".//{*}text")]
            self.assertIn("A & B", labels)
            self.assertTrue(any("2 attempts · 1 retry" in label for label in labels))
            self.assertIn("40.0%", labels)
            self.assertIn("100.0%", labels)  # Unused second slot
            bars = svg.findall(f".//{{*}}rect[@fill='{chart.PHASES['agent_execution'][1]}'][{{*}}title]")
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
            self.assertIn("In progress", chart.render([wave], "test"))
