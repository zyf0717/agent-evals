import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import _bootstrap  # noqa: F401
from scripts import aggregate_hard51  # noqa: F401
from scripts.hard51_charts.throughput import runner_window
from agent_evals.index_studies import index_files
from agent_evals.publication import build_summary, check_metadata, read_study, validate_rows, write_study
from agent_evals.publish_study import select_trials


class ThroughputTest(unittest.TestCase):
    def test_wall_includes_gaps_and_counts_overlaps_once(self):
        attempts = [dict(task_id=task, trial=1, started_at=f"2026-12-12T00:00:{start:02}Z", elapsed_s=elapsed)
                    for task, start, elapsed in (("b", 3, 2), ("a", 0, 10), ("c", 13, 1.25))]
        start, end = runner_window(attempts, "abc")
        self.assertEqual((end - start).total_seconds(), 14.25)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            runner_window(attempts[:2], "abc")
        attempts[2]["reused"] = True
        with self.assertRaisesRegex(ValueError, "fresh"):
            runner_window(attempts, "abc")


class PublicationIntervalTest(unittest.TestCase):
    def test_mini_weights_tasks_and_requires_full_run_coverage(self):
        meta = {"task_set": "DeepSWE-mini", "runs": [{"id": "a", "group": "high", "cohort": "high"}]}
        rows = [dict(task_id=task, run="a", outcome="pass" if task == 0 else "fail",
                     recovery="", requests="") for task in range(16)]
        rows.append(dict(rows[0]))
        group = build_summary(meta, rows)["groups"]["high"]
        self.assertEqual(group["pass_rate_scored"], round(2 / 17, 6))
        self.assertEqual(group["task_pass_rate"], 1 / 16)
        self.assertEqual(group["task_cluster_ci95"], [0, 3 / 16])
        rows[1]["outcome"] = "infra_error"
        group = build_summary(meta, rows)["groups"]["high"]
        self.assertEqual(group["scored_tasks"], 15)
        self.assertIsNone(group["task_pass_rate"])
        self.assertIsNone(group["task_cluster_ci95"])

    def test_unbalanced_repeats_pool_trials_but_pair_tasks(self):
        meta = {"runs": [{"id": effort, "group": effort, "cohort": effort} for effort in ("high", "xhigh")]}
        rows = []
        for task in range(10):
            for effort in ("high", "xhigh"):
                outcomes = ["fail"] * 3
                if task == 0 and effort == "high":
                    outcomes = ["pass", "missing", "infra_error"]
                rows.extend(dict(task_id=task, run=effort, outcome=result, recovery="", requests="")
                            for result in outcomes)
        summary = build_summary(meta, rows)
        high = summary["groups"]["high"]
        self.assertEqual(high["pass_rate_scored"], round(1 / 28, 6))
        # The upper draw samples the passing task three times and seven three-trial failures.
        self.assertEqual(high["task_cluster_ci95"], [0, 3 / 24])
        self.assertEqual(summary["paired_effort"]["xhigh_minus_high"], -0.1)
        self.assertEqual(summary["paired_effort"]["task_cluster_ci95"], [-0.3, 0])


class PublicationRecoveryTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runs = Path(temp.name)
        self.keys = {(task, 1) for task in ("first", "second", "third")}

    def put(self, path, data):
        path = self.runs / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def scorecard(self, run, outcomes):
        rows = []
        for task, reward in outcomes.items():
            path = self.put(f"{run}/{task}.json", {
                "task_name": task,
                "verifier_result": {"rewards": {"reward": reward}},
                "exception_info": {"exception_type": "agent exit"} if reward is None else None,
                "private": "http://secret-host.internal/token",
            })
            rows.append({"task_id": task, "trial": 1, "reward": reward,
                         "status": "infra_error" if reward is None else "scored",
                         "result_path": path.name, "exception": "agent exit" if reward is None else None})
        self.put(f"{run}/results.json", {"trials": rows, "missing": []})
        return {"path": run}

    def test_only_unresolved_tasks_can_use_recovery(self):
        primary = self.scorecard("primary", {"first": 0, "second": None})
        retry = self.scorecard("retry", {"first": 1, "second": 0, "third": None})
        rows = select_trials(self.runs, self.keys, primary, [retry])
        self.assertEqual([(r["outcome"], r["recovery"]) for r in rows], [
            ("fail", ""), ("fail", "retry"), ("missing", ""),
        ])
        evidence = self.runs / "retry/second.json"
        self.assertEqual(rows[1]["result_sha256"], hashlib.sha256(evidence.read_bytes()).hexdigest())
        self.assertEqual(rows[2]["result_sha256"], "")
        self.assertNotIn("secret-host", json.dumps(rows))

    def test_overlapping_recovery_sources_require_selection(self):
        primary = self.scorecard("primary", {"first": None})
        first = self.scorecard("retry-a", {"first": 0})
        second = self.scorecard("retry-b", {"first": 1})
        with self.assertRaisesRegex(ValueError, "multiple recovered verdicts"):
            select_trials(self.runs, self.keys, primary, [first, second])
        rows = select_trials(self.runs, self.keys, primary, [second])
        self.assertEqual(rows[0]["outcome"], "pass")

    def test_mini_manual_timeout_needs_explicit_evidence_and_exclusive_budget(self):
        source = {"path": "run"}
        task = {"task_id": "first", "trial": 1}
        attempt = dict(task, status="infra_error", failure_kind="missing_result", reward=None,
                       started_at="2026-12-27T10:00:00Z", elapsed_s=12000)
        self.put("run/results.json", {"trials": [attempt]})
        self.put("run/run.json", {"concurrency": 2})
        config = self.runs / "run/tasks/first/task.toml"
        config.parent.mkdir(parents=True)
        config.write_text('metadata.base_commit_hash = "base"\nagent.timeout_sec = 10800\n')
        rows = select_trials(self.runs, self.keys, source, [], mini=True)
        self.assertEqual(rows[0]["outcome"], "infra_error")
        source["manual_timeout"] = "cutoff.json"
        record = dict(task, commit="base", manual_stop_utc="2026-12-27T13:20:00Z",
                      last_competing_response_utc="2026-12-27T10:20:01Z")
        self.put("run/cutoff.json", record)
        with self.assertRaisesRegex(ValueError, "exclusive access"):
            select_trials(self.runs, self.keys, source, [], mini=True)
        record["last_competing_response_utc"] = "2026-12-27T10:20:00Z"
        cutoff = self.put("run/cutoff.json", record)
        row = select_trials(self.runs, self.keys, source, [], mini=True)[0]
        self.assertEqual((row["outcome"], row["recovery"], row["workers"]), ("fail", "manual_timeout", 2))
        self.assertEqual(row["verdict_sha256"], hashlib.sha256(cutoff.read_bytes()).hexdigest())
        self.assertEqual((row["result_sha256"], row["patch_sha256"], row["f2p_total"]), ("", "", ""))
        self.assertEqual(row["predicted_n"], "")

        def response(n):
            timings = dict(prompt_n=10, prompt_ms=5, predicted_n=n, predicted_ms=100, cache_n=30)
            return {"extra": {"response": {"timings": timings}}}

        trajectory = self.put("run/agent/mini-swe-agent.trajectory.json", {"messages": [response(7), response(12)]})
        source["manual_timeout_trajectory_sha256"] = hashlib.sha256(trajectory.read_bytes()).hexdigest()
        row = select_trials(self.runs, self.keys, source, [], mini=True)[0]
        self.assertEqual((row["predicted_n"], row["requests"], row["agent_seconds"]), (19, 2, ""))
        meta = {"task_set": "DeepSWE-mini", "task_set_sha256": hashlib.sha256(b"first\n").hexdigest(),
                "runs": [{"id": "example", "repeats": 1, "group": "high", "cohort": "high"}]}
        row["run"] = "example"
        validate_rows(meta, [row])
        summary = build_summary(meta, [row])["cohorts"]["high"]
        self.assertEqual((summary["failed"], summary["timed_trials"], summary["decode_tokens_per_second"]), (1, 1, 95))
        with self.assertRaisesRegex(ValueError, "incomplete timing evidence"):
            validate_rows(meta, [dict(row, trajectory_sha256="")])
        source["manual_timeout_trajectory_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "trajectory hash mismatch"):
            select_trials(self.runs, self.keys, source, [], mini=True)

    def test_mini_model_failure_is_bound_to_an_ungraded_timeout_and_committed_patch(self):
        primary = self.scorecard("primary", {"first": None})
        raw = dict(task_name="first", verifier_environment_mode="separate", verifier_result=None,
                   exception_info={"exception_type": "VerifierTimeoutError"})
        self.put("primary/first.json", raw)
        self.put("primary/run.json", {"concurrency": 2})
        self.put("primary/artifacts/manifest.json", [{"destination": "artifacts/logs/artifacts", "status": "ok"}])
        patch = self.put("primary/artifacts/logs/artifacts/model.patch", "committed")
        patch_hash = hashlib.sha256(patch.read_bytes()).hexdigest()
        self.assertEqual(select_trials(self.runs, self.keys, primary, [], mini=True)[0]["outcome"], "infra_error")
        record = self.put("primary/model-failure.json", dict(task_id="first", trial=1, reason="Reproduced loop",
                          outcome="fail", classification="model_failure", patch_sha256=patch_hash))
        row = select_trials(self.runs, self.keys, primary, [], mini=True)[0]
        self.assertEqual((row["outcome"], row["recovery"], row["patch_sha256"]), ("fail", "model_failure", patch_hash))
        self.assertEqual(row["verdict_sha256"], hashlib.sha256(record.read_bytes()).hexdigest())
        self.assertEqual((row["f2p_total"], row["p2p_total"]), ("", ""))
        self.put("primary/first.json", dict(raw, verifier_result={"rewards": {"reward": 1}}))
        with self.assertRaisesRegex(ValueError, "verifier timeout"):
            select_trials(self.runs, self.keys, primary, [], mini=True)
        self.put("primary/first.json", raw)
        patch.write_text("different patch")
        with self.assertRaisesRegex(ValueError, "matching patch"):
            select_trials(self.runs, self.keys, primary, [], mini=True)

    def test_mini_audits_the_committed_patch_and_selected_recovery(self):
        primary = self.scorecard("primary", {"first": None})
        retry = self.scorecard("retry", {"first": 1})
        self.put("retry/run.json", {"concurrency": 1})
        rewards = dict(reward=1, f2p_passed=1, f2p_total=1, p2p_passed=0, p2p_total=0)
        self.put("retry/first.json", dict(task_name="first", verifier_environment_mode="separate",
                 reward_valid=True, verifier_result={"rewards": rewards}))
        self.put("retry/verifier/reward.json", rewards)
        self.put("retry/verifier/ctrf.json", {"results": {"tests": [{"status": "passed"}]}})
        self.put("retry/artifacts/manifest.json", [{"destination": "artifacts/logs/artifacts", "status": "ok"}])
        patch = self.put("retry/artifacts/logs/artifacts/model.patch", "committed")
        self.put("retry/agent/model.patch", "uncommitted")
        row = select_trials(self.runs, self.keys, primary, [retry], mini=True)[0]
        self.assertEqual((row["workers"], row["recovery"]), (1, "retry"))
        self.assertEqual(row["patch_sha256"], hashlib.sha256(patch.read_bytes()).hexdigest())
        self.put("retry/verifier/ctrf.json", {"results": {"tests": [{"status": "failed"}]}})
        with self.assertRaisesRegex(ValueError, "inconsistent separate verifier"):
            select_trials(self.runs, self.keys, primary, [retry], mini=True)

    def test_exact_review_checks_recorded_verifier_reward(self):
        primary = self.scorecard("primary", {"first": None, "second": None})
        self.put("primary/first.json", {
            "task_name": "first", "exception_info": {"exception_type": "NonZeroAgentExitCodeError"},
            "verifier_result": {"rewards": {"reward": 1}},
        })
        primary["reviews"] = [{"task_id": "first", "trial": 1, "reward": 1}]
        rows = select_trials(self.runs, self.keys, primary, [])
        self.assertEqual((rows[0]["outcome"], rows[0]["recovery"]), ("pass", "review"))
        self.assertEqual(rows[1]["outcome"], "infra_error")
        self.assertEqual(rows[2]["outcome"], "missing")
        primary["reviews"][0]["reward"] = 0
        with self.assertRaisesRegex(ValueError, "review.*verifier"):
            select_trials(self.runs, self.keys, primary, [])

    def test_replay_counts_clean_verifier_instead_of_patch_attempt_reward(self):
        primary = self.scorecard("primary", {"first": None})
        report = self.put("replay/results.json", [
            {"task_id": "first", "verdict": "failed"},
            {"task_id": "second", "verdict": "inconclusive"},
        ])
        self.put("replay/attempts/instance_first/t1/job/trial/result.json", {
            "task_name": "first", "verifier_result": {"rewards": {"reward": 1}},
        })
        rows = select_trials(self.runs, self.keys, primary, [{"path": "replay", "format": "replay"}])
        self.assertEqual((rows[0]["outcome"], rows[0]["recovery"]), ("fail", "replay"))
        self.assertEqual(rows[0]["verdict_sha256"], hashlib.sha256(report.read_bytes()).hexdigest())
        self.assertEqual(rows[1]["outcome"], "missing")

    def test_legacy_zero_with_agent_exit_leaves_slot_open_for_recovery(self):
        primary = self.scorecard("primary", {"first": 0})
        scorecard = self.runs / "primary/results.json"
        raw = json.loads(scorecard.read_text())
        raw["trials"][0].pop("status")
        raw["trials"][0]["exception"] = "NonZeroAgentExitCodeError"
        self.put("primary/results.json", raw)
        retry = self.scorecard("retry", {"first": 1})
        rows = select_trials(self.runs, self.keys, primary, [retry])
        self.assertEqual((rows[0]["outcome"], rows[0]["recovery"]), ("pass", "retry"))

    def test_legacy_exception_pass_leaves_slot_open_for_recovery(self):
        primary = {"format": "harbor", "path": "legacy"}
        self.put("legacy/jobs/instance_first/t1/job/trial/result.json", {
            "task_name": "first", "exception_info": {"exception_type": "VerifierTimeoutError"},
            "verifier_result": {"rewards": {"reward": 1}},
        })
        retry = self.scorecard("retry", {"first": 0})
        rows = select_trials(self.runs, self.keys, primary, [retry])
        self.assertEqual((rows[0]["outcome"], rows[0]["recovery"]), ("fail", "retry"))

    def test_scored_row_cannot_hide_a_verifier_exception(self):
        primary = self.scorecard("primary", {"first": 1})
        self.put("primary/first.json", {
            "task_name": "first", "exception_info": {"exception_type": "VerifierTimeoutError"},
            "verifier_result": {"rewards": {"reward": 1}},
        })
        with self.assertRaisesRegex(ValueError, "scorecard does not match"):
            select_trials(self.runs, self.keys, primary, [])

    def test_public_study_rebuilds_from_csv_and_detects_changes(self):
        primary = self.scorecard("primary", {"first": 1, "second": 0})
        rows = [{"run": "example", **row} for row in select_trials(self.runs, self.keys, primary, [])]
        metadata = {
            "schema_version": 1, "id": "example", "title": "Example study",
            "article": "https://example.org/article", "benchmark_sha": "a" * 40,
            "task_set": "HARD-51",
            "task_set_sha256": hashlib.sha256(b"first\nsecond\nthird\n").hexdigest(),
            "model": {
                "name": "Example model", "artifact": "https://example.org/model", "quantization": "4 bit",
                "hardware": "Test hardware", "context_tokens": 1024, "kv_cache": "INT8",
            },
            "runs": [{
                "id": "example", "cohort": "example", "group": "high", "date": "2026-12-12",
                "repeats": 1, "concurrency": 1, "engine": "Engine 0.1.75.1", "speculation": "off",
                "cache": "off", "harness_sha": "a" * 40, "runner": "Harbor", "agent": "mini-swe-agent",
                "verifier": "Pinned upstream", "sampling": {"reasoning_effort": "high"}, "notes": [],
            }],
            "notes": [],
        }
        run = metadata["runs"][0]
        second = dict(run, id="second", hardware="Other hardware")
        with self.assertRaisesRegex(ValueError, "same configuration"):
            check_metadata(dict(metadata, runs=[run, second]))
        check_metadata(dict(metadata, runs=[run, dict(second, cohort="second")]))
        out = self.runs / "public"
        write_study(out, metadata, rows)
        write_study(out, metadata, list(reversed(rows)))
        study = out / "studies/example"
        _, summary = read_study(study)
        self.assertEqual(summary["cohorts"]["example"]["passed"], 1)
        self.assertEqual(summary["cohorts"]["example"]["missing"], 1)
        revision = dict(metadata, id="example-v2", supersedes="example", notes=["Added trials."])
        write_study(out, revision, rows)
        index = index_files(out, [task for task, _ in self.keys])
        self.assertEqual(len(index["results.csv"].splitlines()), 2)
        self.assertIn("### Example model", index["README.md"])
        self.assertIn("studies/example-v2/", index["README.md"])
        self.assertNotIn("studies/example/", index["README.md"])
        with (study / "summary.json").open("a") as stream:
            stream.write(" ")
        with self.assertRaisesRegex(ValueError, "differs from"):
            read_study(study)
        metadata["notes"] = ["Endpoint http://10.0.0.3/test"]
        with self.assertRaisesRegex(ValueError, "non-public IP"):
            write_study(out, metadata, rows)
