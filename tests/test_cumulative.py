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

    def test_embed_metadata_matches_local_exports(self):
        report = (cumulative.OUT / "cumulative.html").read_text()
        for fragment, section in (("summary", "summary"), ("leaderboard", "leaderboard"),
                                  ("repositories", "task-outcomes")):
            with self.subTest(section=section):
                block = report.partition(f'id="embed-{fragment}">')[2].partition("</script>")[0]
                script = f'<script type="application/json" id="metadata-{section}">'
                data = json.loads(block.partition(script)[2])
                self.assertEqual(data["section"], section)
                self.assertFalse(data["cross_benchmark_aggregation"])
                if section == "leaderboard":
                    self.assertEqual(data["whiskers"]["default"], "sd")
                    self.assertFalse(data["whiskers"]["confidence_interval"])
                self.assertEqual(set(data["benchmarks"]), {"HARD-51", "DeepSWE-mini"})
                for name, benchmark in data["benchmarks"].items():
                    mini = name == "DeepSWE-mini"
                    self.assertEqual(benchmark["aggregation"],
                                     "mean_per_task_pass_rate" if mini else "pooled_trial_pass_rate")
                    folder = cumulative.DEEPSWE / "charts" if mini else cumulative.OUT
                    with (folder / "cumulative-runs.csv").open() as stream:
                        runs = list(csv.DictReader(stream))
                    self.assertEqual(benchmark["local_runs"], len(runs))
                    self.assertEqual(benchmark["local_scored_trials"], sum(int(r["scored"]) for r in runs))
                    self.assertIn(f'href="{benchmark["task_csv"]}" download', report)
                    self.assertIn(f'href="{benchmark["run_csv"]}" download', report)

    def test_pool_by_trial_across_engines_and_keep_provenance(self):
        runs, scores = self.collect()
        key = ("Qwen4-35B-A3B", "NVFP4", "high")
        self.assertEqual(list(scores), [key])
        self.assertEqual(sum(r["passed"] for r in runs[key]), 114)
        self.assertEqual(sum(r["scored"] for r in runs[key]), 154)
        self.assertEqual(len(scores[key][self.task]), 4)
        detail = cumulative.breakdown(key[0], runs[key])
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

    def test_flash_next_groups_exl3_and_nvfp4_under_q4(self):
        model = "Qwen3.8-Flash-Next"
        keys = [(model, quant, "xhigh") for quant in ("EXL3 4.05 bpw", "NVFP4")]
        self.assertEqual(cumulative.display_groups(keys), {(model, "Q4", "xhigh"): keys})

    def test_summary_pools_by_attempt_and_preserves_checkpoint_details(self):
        ht4 = ("Qwen4-35B-A3B", "HT4", "high")
        nvfp4 = ("Qwen4-35B-A3B", "NVFP4", "high")
        xhigh = ("Qwen3.8-Flash-Next", "Peonist Halogen v2 checkpoint", "xhigh")
        scores = {
            ht4: {"task": [(True, 100)]},
            nvfp4: {"task": [(False, 200), (False, 300)]},
            xhigh: {"task": [(True, None)]},
        }
        passed = dict(passed=1, scored=1)
        failed = dict(passed=0, scored=1)
        runs = {ht4: [passed], nvfp4: [failed, failed], xhigh: [passed]}
        tables = {"HARD-51": (runs, scores), "DeepSWE-mini": ({}, {})}
        html, readme = cumulative.summary_tables(cumulative.display_groups(scores), tables)
        self.assertIn('<tbody data-effort="xhigh">', html)
        self.assertIn('<tbody data-effort="high">', html)
        for table in (html, readme):
            self.assertEqual(table.count("<summary>Q4</summary>"), 2)
            self.assertIn("HT4", table)
            self.assertIn("NVFP4 + INT8", table)
            self.assertIn("4-bit + 6-bit (v2)", table)
            self.assertIn("0/2", table)
        self.assertIn("| 33.33% (3 runs · 1/3) | — |", readme)
        self.assertIn("1/3 · 3 runs · 200 tokens", html)
        self.assertIn("1/1 · 1 run · — tokens", html)

    def test_qwen4_summary_pools_ud_packs_and_keeps_engine_breakdown(self):
        model = "Qwen4-35B-A3B"
        runs, scores = {}, {}
        for quant, engine, results in (("UD-Q4_K_XL", "Gufo", [(True, 100), (True, 200)]),
                                       ("UD-Q4_K_XL (Basalt)", "Basalt", [(False, 300)]),
                                       ("NVFP4", "Basalt", [(False, 400)])):
            key = model, quant, "high"
            scores[key] = {"task": results}
            runs[key] = [dict(quantization=quant, engine=engine, hardware="test", concurrency=2,
                              passed=int(passed), scored=1) for passed, _ in results]
        html, readme = cumulative.summary_tables(cumulative.display_groups(scores), {"HARD-51": (runs, scores)})
        for table in (html, readme):
            self.assertEqual(table.count("UD-Q4_K_XL"), 1)
            self.assertIn("NVFP4 + INT8", table)
        self.assertIn("2/3 · 3 runs · 200 tokens", html)
        self.assertIn("UD-Q4_K_XL · HARD-51 66.67% (3 runs · 2/3)", readme)
        detail = cumulative.breakdown(model, [run for group in runs.values() for run in group])
        self.assertIn("UD-Q4_K_XL (GGUF)</td><td>Gufo", detail)
        self.assertIn("UD-Q4_K_XL (Basalt)</td><td>Basalt", detail)

    def test_mini_excludes_incomplete_runs_before_pooling(self):
        self.meta["task_set"] = "DeepSWE-mini"
        self.meta["runs"] = [dict(self.run, id=name) for name in ("a", "b", "c")]
        (self.root / "results.csv").write_text("study\nbasalt\n")
        tasks = cumulative.MINI_TASKS
        rows = ["run,task_id,outcome,predicted_n,workers,recovery,agent_seconds"]
        for name, missing in (("a", 0), ("b", 1), ("c", None)):
            for i, task in enumerate(tasks):
                if i != missing:
                    if i == 0:
                        rows.append(f"{name},{task},fail,,4,manual_timeout,")
                    elif i == 1:
                        rows.append(f"{name},{task},fail,10,4,model_failure,900")
                    else:
                        rows.append(f"{name},{task},fail,10,4,,10800")
            rows.append(f"{name},{tasks[-1]},pass,10,1,,10801")
        (self.study / "trials.csv").write_text("\n".join(rows))
        runs, scores = self.collect()
        key, = scores
        self.assertEqual([r["run"] for r in runs[key]], ["c"])
        self.assertEqual(runs[key][0]["manual_timeouts"], 2)
        self.assertEqual(runs[key][0]["verified_within_3h"], 14)
        self.assertEqual(cumulative.rate(runs[key]), 0.5 / 16)
        self.assertEqual(len(scores[key][tasks[-1]]), 2)
        groups = cumulative.display_groups([key, ("Absent", "INT4", "high")])
        ranking = cumulative.leaderboard_rows(runs, groups, mini=True)
        self.assertIn("16 × C4, 1 × C1", ranking)
        self.assertNotIn("Absent", ranking)
        self.assertEqual(ranking.count('class="local"'), 1)
        self.assertNotIn('class="whisker ', ranking)
        self.assertEqual(ranking.count('class="published"'), 92)
        self.assertEqual(ranking.count('data-agent="mini-swe-agent"'), 78)
        example, = [row for row in ranking.splitlines() if 'claude-opus-5 (low)' in row]
        self.assertIn("40/61 scored attempts passed", example)
        self.assertIn("62.50%", example)

    def test_mini_pools_mistral_q4_with_separate_engine_rows(self):
        runs = {}
        for quant, engine, passed in (("MXFP4", "Basalt", 10), ("UD-Q4_K_XL", "Gufo 0.45.0 (3b440f2)", 12)):
            runs["Mistral 5 Nano", quant, "xhigh"] = [dict(
                quantization=quant, engine=engine, hardware="test", concurrency=4, date="2026-12-27",
                passed=passed, scored=16, by_task={t: [i < passed] for i, t in enumerate(cumulative.MINI_TASKS)},
            )]
        ranking = cumulative.leaderboard_rows(runs, cumulative.display_groups(runs), mini=True)
        row, = [line for line in ranking.splitlines() if 'class="local"' in line]
        self.assertIn("Mistral 5 Nano · Q4 (xhigh)", row)
        self.assertIn("<strong>68.75%</strong>", row)
        self.assertIn("Run SD 8.84 pp", row)
        self.assertIn('class="whisker sd" style="left: 59.91117%; width: 17.67767%"', row)
        self.assertIn('class="whisker range" style="left: 62.50000%; width: 12.50000%"', row)
        self.assertIn("<td>MXFP4 + MXFP8</td><td>Basalt</td>", row)
        self.assertIn("<td>UD-Q4_K_XL</td><td>Gufo 0.45.0</td>", row)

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
        self.assertIn("<td>NVFP4 + INT8</td>", ranking)

        with patch.object(cumulative, "OUT", self.root):
            repositories = cumulative.repository_rows(scores, groups)
        for label in ("NodeBB", "8168c6c"):
            self.assertIn(f'<span>{label}</span><span style="--rate:75">3/4 (75%)</span>', repositories)
        with (self.root / "cumulative.csv").open() as stream:
            results = [(r["quantization"], r["passed"], r["scored"])
                       for r in csv.DictReader(stream) if r["task_id"] == self.task]
        self.assertEqual(results, [("HT4", "1", "1"), ("NVFP4", "2", "3")])

    def test_whiskers_clip_to_score_scale_without_changing_sample_sd(self):
        for passes, expected in ((1, (0, 75)), (3, (25, 100))):
            counts = [(int(i < passes), 1) for i in range(4)]
            rates = [100 * p for p, _ in counts]
            _, score, detail, bounds = cumulative.local_entry("Model", "high", counts, rates)
            self.assertEqual(score, 25 * passes)
            self.assertEqual(bounds, {"sd": expected, "range": (0, 100)})
            self.assertIn("Run SD 50.00 pp", detail)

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
