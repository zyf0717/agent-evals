import csv
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import _bootstrap  # noqa: F401
from scripts.hard51_charts import output_timeline as chart
from scripts.hard51_charts.slot_timeline import Run
from test_metrics import write_rows


class OutputTimelineTests(unittest.TestCase):
    def test_strata_progress_keeps_idle_and_prefill_flat(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            run = Run("S", 4, 1, {"a"}, [0, 10], [(1, 8)])
            write_rows(path / "native-events.jsonl", [
                {"request_id": "r", "event": "first_token", "at": 3},
            ])
            write_rows(path / "native-requests.jsonl", [{"id": "r", "output_tokens": 100}])
            journal = path / "journal"
            write_rows(journal, [
                {"__REALTIME_TIMESTAMP": "5000000", "MESSAGE": "[strata] thinking: 30 of budget 100"},
                {"__REALTIME_TIMESTAMP": "8000100", "MESSAGE": "[strata] done: 100 tokens in 7 s"},
            ])
            points = chart.strata_points(path, journal, run)
            rates, total = chart.window_rates(points, 0, 10, 2)
            self.assertEqual((rates, total), ([6, 14], 100))

    def test_interpolation_conserves_output_and_rejects_counter_resets(self):
        points = [(0, 20), (4, 20), (8, 100), (11, 100)]
        self.assertEqual(chart.window_rates(points, 1, 9, 2), ([5, 15], 80))
        with self.assertRaisesRegex(ValueError, "monotonic"):
            chart.window_rates([(0, 20), (1, 0), (2, 100)], 0, 2, 2)

    def test_peak_normalization_preserves_aggregate_rates(self):
        runs = [(Run("S", 4, 1, {"a"}, [0, 10], []), [100] * 10, 1000),
                (Run("H", 4, 4, {"a"}, [0, 10], []), [50] * 10, 500)]
        for shared, expected in [(False, 100), (True, 50)]:
            stream = StringIO()
            chart.render(runs, shared, csv.writer(stream))
            last = list(csv.DictReader(StringIO(stream.getvalue())))[-1]
            self.assertEqual(float(last["output_tokens_per_s"]), 50)
            self.assertEqual(float(last["gradient_pct"]), expected)
