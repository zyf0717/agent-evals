import csv
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import _bootstrap

with patch.object(sys, "path", [str(_bootstrap.ROOT / "scripts/hard51_charts"), *sys.path]):
    import cumulative


class CumulativeTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.ada = cumulative.BENCHMARK / "studies/2026-12-22-qwen4-basalt-ada-c4"
        self.meta = json.loads((self.ada / "metadata.json").read_bytes())
        self.run = self.meta["runs"][0]
        self.run.update(engine="Basalt v0.10.0", hardware="Blackwell", concurrency=2)
        self.meta.update(id="basalt", runs=[self.run])
        self.study = self.root / "studies/basalt"
        self.study.mkdir(parents=True)
        (self.study.parent / self.ada.name).symlink_to(self.ada)
        (self.root / "results.csv").write_text(f"study\n{self.ada.name}\nbasalt\nbasalt\n")
        with (self.ada / "trials.csv").open() as stream:
            self.task = next(csv.DictReader(stream))["task_id"]
        (self.study / "trials.csv").write_text(
            "run,task_id,outcome,predicted_n\n"
            f"{self.run['id']},{self.task},pass,100\n{self.run['id']},{self.task},infra_error,\n")

    def collect(self):
        (self.study / "metadata.json").write_text(json.dumps(self.meta))
        return cumulative.cumulative_runs(self.root)

    def test_pool_by_trial_across_engines_and_keep_provenance(self):
        runs, scores = self.collect()
        key = ("Qwen4-35B-A3B", "NVFP4", "high")
        self.assertEqual(list(scores), [key])
        self.assertEqual(sum(r["passed"] for r in runs[key]), 114)
        self.assertEqual(sum(r["scored"] for r in runs[key]), 154)
        self.assertEqual(len(scores[key][self.task]), 4)
        detail = cumulative.breakdown(runs[key])
        self.assertIn("Basalt-Ada", detail)
        self.assertIn("Basalt v0.10.0", detail)
        self.assertIn("Blackwell</td><td>2", detail)
        self.assertIn("113/153", detail)

    def test_separate_quantization_and_effort(self):
        self.run["sampling"]["reasoning_effort"] = "xhigh"
        self.assertEqual(len(self.collect()[0]), 2)
        self.run["sampling"]["reasoning_effort"] = "high"
        self.meta["model"]["quantization"] = "HT4"
        self.assertEqual(len(self.collect()[0]), 2)

    def test_tables_order_models_by_first_release_then_effort(self):
        expected = [
            ("Muse Glimmer 1.5 30B", "Q4", "xhigh"),
            ("Mistral 5 Nano", "Q4", "high"),
            ("Qwen4-35B-A3B", "Q4", "high"),
            ("Qwen4-35B-A3B", "Q4", "xhigh"),
            ("Qwen3.8-Flash-Next", "Q4", "xhigh"),
            ("A model without a date", "Q4", "high"),
        ]
        self.assertEqual(list(cumulative.display_groups(reversed(expected))), expected)

    def test_summary_pools_by_attempt_and_preserves_checkpoint_details(self):
        ht4 = ("Model", "HT4", "high")
        nvfp4 = ("Model", "NVFP4", "high")
        xhigh = ("Model", "NVFP4", "xhigh")
        scores = {
            ht4: {"task": [(True, 100)]},
            nvfp4: {"task": [(False, 200), (False, 300)]},
            xhigh: {"task": [(True, None)]},
        }
        runs = {ht4: [{}], nvfp4: [{}, {}], xhigh: [{}]}
        html, readme = cumulative.summary_tables(cumulative.display_groups(scores), runs, scores)
        self.assertIn('<tbody data-effort="xhigh">', html)
        self.assertIn('<tbody data-effort="high">', html)
        for table in (html, readme):
            self.assertEqual(table.count("<summary>Q4</summary>"), 2)
            self.assertIn("HT4", table)
            self.assertIn("NVFP4", table)
            self.assertIn("0/2", table)
        self.assertIn("| 3 | 1/3 | 33.33% |", readme)
        self.assertIn("<td>200<span> avg. output tokens", html)
        self.assertIn("<td>—<span> avg. output tokens", html)

    def test_ranking_and_repository_pool_trials_but_keep_exact_formats(self):
        self.meta["model"]["quantization"] = "HT4"
        runs, scores = self.collect()
        groups = cumulative.display_groups(scores)
        ranking = cumulative.leaderboard_rows(runs, groups)
        self.assertEqual(ranking.count('class="local"'), 1)
        self.assertIn('class="local" data-effort="high"', ranking)
        self.assertIn("Qwen4-35B-A3B · Q4 (high)", ranking)
        self.assertIn("114/154 trials passed", ranking)
        self.assertIn("68.63–100.00%", ranking)
        self.assertIn("<td>HT4</td>", ranking)
        self.assertIn("<td>NVFP4</td>", ranking)

        with patch.object(cumulative, "OUT", self.root):
            repositories = cumulative.repository_rows(scores, groups)
        for label in ("NodeBB", "8168c6c"):
            self.assertIn(f'<span>{label}</span><span style="--rate:75">3/4 (75%)</span>', repositories)
        with (self.root / "cumulative.csv").open() as stream:
            results = [(r["quantization"], r["passed"], r["scored"])
                       for r in csv.DictReader(stream) if r["task_id"] == self.task]
        self.assertEqual(results, [("HT4", "1", "1"), ("NVFP4", "2", "3")])

    def test_score_row_formats_rates_and_distinguishes_missing_trials(self):
        counts = {"a": (0, 3), "b": (1, 8), "c": (2, 3), "d": (3, 3), "e": (0, 0)}
        row = cumulative.score_row("repo", counts, {key: [key] for key in counts})
        for value in ("0/3 (0%)", "1/8 (12.5%)", "2/3 (66.67%)", "3/3 (100%)", "—"):
            self.assertIn(f">{value}</span>", row)

    def test_reject_incompatible_runs(self):
        for target, field, value in [
            (self.meta["model"], "artifact", "https://example.org/other"),
            (self.run, "sampling", dict(self.run["sampling"], max_tokens=1024)),
            (self.run, "verifier", "Pinned upstream task verifier"),
        ]:
            with self.subTest(field=field), patch.dict(target, {field: value}):
                with self.assertRaisesRegex(ValueError, f"incompatible {field}"):
                    self.collect()
