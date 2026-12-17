import csv
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

import _bootstrap  # noqa: F401
from scripts.hard51_charts import llm_timeline as chart
from scripts.hard51_charts.worker_timeline import Request, Wave
from test_worker_timeline import attempt


class LlmTimelineTests(unittest.TestCase):
    def test_coarse_bins_exclude_queue_and_server_overhead(self):
        requests = [Request(100, 104, 140, 35), Request(105, 140, 165, 10)]
        wave = Wave(100, 65, [], {"trial": requests})
        self.assertEqual(chart.busy_bins(wave), [25, 15, 5])
        svg = chart.render([wave], "example", csv.writer(StringIO())).svg()
        labels = [node.text for node in ET.fromstring(svg).findall(".//{*}text")]
        self.assertNotIn("Occupied", labels)
        self.assertIn("69.2%", labels)  # Prefill and decode for 45 seconds
        self.assertIn("0m 20s", labels)  # Remaining wall time
        requests.append(Request(105, 164, 165, 1))
        with self.assertRaisesRegex(ValueError, "single inference slot"):
            chart.busy_bins(wave)

    def test_legacy_trajectory_and_failed_setup_use_full_wall_and_count_retry_once(self):
        with TemporaryDirectory() as tmp:
            base, retry, out = (Path(tmp) / name for name in ("base", "retry", "plot.svg"))
            attempt(base, 0, 5, agent_setup=(1, 4))
            attempt(retry, 10, 40, agent_execution=(11, 38), verifier=(38, 39))
            result = retry / "result.json"
            data = json.loads(result.read_text())
            data["verifier_result"] = {"rewards": {"reward": 0}}
            result.write_text(json.dumps(data))
            args = ["--run", "1", str(base), str(retry), "--out", str(out)]
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                chart.main(args)
            self.assertFalse(out.with_suffix(".csv").exists())

            (retry / "agent").mkdir()
            timing = {"prompt_ms": 1000, "predicted_ms": 9000}
            msg = {"role": "assistant", "extra": {"timestamp": 35, "response": {"timings": timing}}}
            (retry / "agent/mini-swe-agent.trajectory.json").write_text(json.dumps({"messages": [msg]}))
            chart.main(args)
            with out.with_suffix(".csv").open() as stream:
                first, last = csv.DictReader(stream)
            self.assertEqual(float(first["busy_s"]), 5)
            self.assertEqual(float(last["interval_s"]), 10)
            self.assertEqual(float(last["utilization_pct"]), 50)
            labels = [t.text for t in ET.parse(out).findall(".//{*}text")]
            self.assertIn("C1 *", labels)
            self.assertIn("* Estimated from trajectory timings.", labels)
            self.assertIn("25.0%", labels)
            self.assertIn("90.00", labels)

            html = out.with_name("themed.html")
            chart.main([*args[:-1], str(html)])
            page = html.read_text()
            svg = ET.fromstring(page[page.index("<svg "):page.index("</svg>") + 6])
            first, last = svg.findall(".//{*}rect[{*}title]")
            self.assertNotEqual(first.get("fill"), last.get("fill"))
            light, dark = chart.color(0.5)
            self.assertEqual(last.get("fill"), f"light-dark({light}, {dark})")
            self.assertIn("50.0% busy", last.findtext("{*}title"))
            self.assertEqual(html.with_suffix(".csv").read_bytes(), out.with_suffix(".csv").read_bytes())
