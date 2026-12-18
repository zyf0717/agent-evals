import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

import _bootstrap  # noqa: F401
from scripts.hard51_charts import slot_timeline as chart
from test_metrics import trial, write, write_rows


class SlotTimelineTests(unittest.TestCase):
    def test_overlapping_admissions_partial_window_and_mid_window_completion(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            strata, halogen = root / "strata", root / "halogen"
            for run, slots, model in [
                (strata, 1, {"model_slug": "qwen4-35b-a3b", "reasoning_effort": "high"}),
                (halogen, 2, {"model_slug": "qwen3.8-flash-next", "effort": "xhigh"}),
            ]:
                run.mkdir()
                write(run / "run.json", {"entries": 2, "concurrency": 2, "serving_slots": slots, **model})
                write_rows(run / "attempts.jsonl", [trial("a", 100, 135), trial("b", 100, 175)])
            write(strata / "telemetry-before.json", {"activity": {"last_seq": 0}})
            write(strata / "telemetry-after.json", {"activity": {"last_seq": 2}, "captured_at": 175})
            write_rows(strata / "native-events.jsonl", [
                {"seq": 1, "request_id": "a", "event": "admitted", "at": 110},
                {"seq": 2, "request_id": "a", "event": "finished", "at": 130},
            ])
            write(halogen / "metrics.json", {"missing_trajectories": 0, "trajectory_requests": 2})
            write_rows(halogen / "halogen-slot-events.jsonl", [
                {"key": "a", "event": "admit", "at": 100},
                {"key": "b", "event": "admit", "at": 115},
                {"key": "a", "event": "release", "at": 135},
                {"key": "b", "event": "release", "at": 175},
            ])
            out = root / "plot.svg"
            chart.main(["--run", "S", str(strata), "--run", "H", str(halogen),
                        "--window", "60", "--out", str(out)])
            labels = [node.text for node in ET.parse(out).findall(".//{*}text")]
            self.assertIn("Qwen4-35B-A3B · high", labels)
            self.assertIn("Qwen3.8-Flash-Next · xhigh", labels)
            self.assertIn("26.67%", labels)  # 20 of 75 seconds
            self.assertIn("63.33%", labels)  # 95 of 150 slot-seconds
            self.assertIn("78.57%", labels)  # 55 of 70 before the first task finishes
            with out.with_suffix(".csv").open() as stream:
                _, _, first, last = csv.DictReader(stream)
            self.assertAlmostEqual(float(first["mean_occupied"]), 80 / 60, places=6)
            self.assertEqual(float(last["interval_s"]), 15)
            self.assertEqual(float(last["capacity_pct"]), 50)
            self.assertEqual(float(last["saturation_pct"]), 0)

    def test_percentage_windows_align_runs_and_measure_simultaneous_saturation(self):
        for window, count in [("0.5%", 200), ("0.1%", 1000)]:
            for wall in (75, 413):
                with self.subTest(window=window, wall=wall):
                    step = wall / count
                    run = chart.Run("test", 2, 2, {"a", "b"}, [0, wall / 2, wall],
                                    [(0, step * 2), (step / 2, step)])
                    cells = list(chart.samples(run, window))
                    self.assertEqual(len(cells), count)
                    self.assertEqual(cells[-1][1], wall)
                    self.assertEqual(cells[0][2]["saturation"], 0.5)
                    self.assertAlmostEqual(cells[0][2]["occupancy"], 0.75)
                    self.assertEqual(cells[1][2], {"saturation": 0, "occupancy": 0.5})

    def test_missing_releases_and_missing_request_pairs_are_not_idle_time(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp)
            write(run / "metrics.json", {"missing_trajectories": 0, "trajectory_requests": 1})
            for events in ([], [{"key": "a", "event": "admit", "at": 0}]):
                write_rows(run / "halogen-slot-events.jsonl", events)
                with self.assertRaisesRegex(ValueError, "incomplete Halogen"):
                    chart.halogen_windows(run)
