from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

import _bootstrap  # noqa: F401

from scripts import aggregate_hard51


def make_attempt(run, task, reward, start, duration, *, tokens=10, fresh=20, cached=5, draft=(0, 0)):
    def window(begin, end):
        return {
            "started_at": datetime.fromtimestamp(begin, timezone.utc).isoformat(),
            "finished_at": datetime.fromtimestamp(end, timezone.utc).isoformat(),
        }

    trial = run / "jobs" / task
    (trial / "agent").mkdir(parents=True)
    result = trial / "result.json"
    result.write_text(json.dumps({
        **window(start, start + duration),
        "agent_execution": window(start + 1, start + 11),
        "verifier": window(start + 11, start + 13),
    }))
    (trial / "agent" / "mini-swe-agent.trajectory.json").write_text(json.dumps({
        "messages": [{"extra": {"response": {"timings": {
            "prompt_n": fresh, "prompt_ms": 2000 if fresh else 0,
            "prompt_per_second": fresh / 2, "cache_n": cached,
            "predicted_n": tokens, "predicted_ms": 3000,
            "predicted_per_second": tokens / 3,
            "draft_n": draft[0], "draft_n_accepted": draft[1],
        }}}}],
    }))
    return {
        "task_id": task, "trial": 1, "reward": reward,
        "status": "infra_error" if reward is None else "scored",
        "result_path": str(result.relative_to(run)),
        "started_at": window(start, start + duration)["started_at"],
        "elapsed_s": duration,
    }


def write_journal(run, rows):
    (run / "attempts.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))


class AggregateHard51Tests(unittest.TestCase):
    def test_turn_without_draft_rounds(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            row = make_attempt(run, "short", 1, 0, 15, tokens=1)
            path = (run / row["result_path"]).parent / "agent/mini-swe-agent.trajectory.json"
            trajectory = json.loads(path.read_text())
            timings = trajectory["messages"][0]["extra"]["response"]["timings"]
            del timings["draft_n"], timings["draft_n_accepted"]
            path.write_text(json.dumps(trajectory))
            write_journal(run, [row])
            attempts = dict(aggregate_hard51.collected_results(run.parent, [run.name]))
            report = aggregate_hard51.summarize(attempts)
            self.assertEqual(report["drafted_tokens"], 0)
            self.assertIsNone(report["draft_acceptance_percent"])

    def test_compares_shared_attempts_and_uses_reviewed_verdicts(self):
        with tempfile.TemporaryDirectory() as directory:
            runs = Path(directory)
            target = runs / "current"
            baseline = runs / "baseline"
            write_journal(target, [
                make_attempt(target, "win", 1, 10, 60),
                make_attempt(target, "loss", 0, 40, 60, tokens=15),
                make_attempt(target, "unscored", None, 120, 30, tokens=5),
                make_attempt(target, "target-only", 1, 150, 20),
            ])
            with (target / "attempts.jsonl").open("a") as stream:
                stream.write('{"task_id": "incomplete write"')
            rows = [
                make_attempt(baseline, "win", 0, 0, 60),
                make_attempt(baseline, "loss", None, 60, 60),
                make_attempt(baseline, "unscored", 0, 120, 60),
            ]
            write_journal(baseline, rows)
            collected = [
                {k: v for k, v in row.items() if k not in ("started_at", "elapsed_s")}
                for row in rows
            ]
            collected[1].update(reward=1, status="scored")
            collected[2] = {"task_id": "unscored", "trial": 1, "reward": None}
            collected.append({"task_id": "target-only", "trial": 1, "reward": None})
            (baseline / "results.json").write_text(json.dumps({
                "trials": collected, "missing": ["unscored:t1", "target-only:t1"],
            }))

            output = StringIO()
            with redirect_stdout(output):
                aggregate_hard51.main(["current", directory, "--baseline", "baseline"])
            report = json.loads(output.getvalue())

        self.assertEqual((report["passed"], report["failed"], report["unscored"]), (1, 1, 1))
        self.assertEqual(report["passes_per_active_hour"], 30)
        self.assertEqual(report["output_tokens_per_pass"], 30)
        self.assertEqual(report["wall_time_seconds"], {
            "trials": 3, "active": 120, "median": 60, "p90": 60,
        })
        phases = report["phase_seconds"]
        self.assertEqual({phase: (stats["mean"], stats["trials"]) for phase, stats in phases.items()},
                         {"prefill": (2, 3), "decode": (3, 3), "agent_other": (5, 3), "verifier": (2, 3)})
        comparison = report["baselines"]["baseline"]
        self.assertEqual((comparison["paired_scored_trials"], comparison["wins"], comparison["losses"]),
                         (2, 1, 1))
        self.assertEqual(comparison["failed"], 2)
        self.assertEqual(comparison["wall_time_seconds"]["active"], 180)

    def test_all_cached_without_drafting_or_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            runs = Path(directory)
            run = runs / "cached"
            row = make_attempt(run, "fail", 0, 0, 15, fresh=0)
            row.pop("started_at")
            row.pop("elapsed_s")
            (run / "results.json").write_text(json.dumps({"trials": [row]}))
            report = aggregate_hard51.summarize(aggregate_hard51.select_results(runs, run.name))

        self.assertEqual(report["fully_cached_requests"], 1)
        self.assertEqual(report["prompt_cache_percent"], 100)
        self.assertEqual(report["wall_time_seconds"]["p90"], 15)
        self.assertEqual(report["passes_per_active_hour"], 0)
        for key in ("prefill_tokens_per_second", "fresh_tokens_per_prefill_range",
                    "draft_acceptance_percent", "output_tokens_per_pass"):
            self.assertIsNone(report[key], key)

    def test_strata_offload_metrics_and_bucket_boundaries(self):
        def completion(time, tokens, hit, pcie):
            return json.dumps({
                "__REALTIME_TIMESTAMP": str(time * 1_000_000),
                "MESSAGE": f"[strata] done: {tokens} tokens in 3 s ({tokens / 3:.1f} tok/s) "
                           f"(stop, cancel=False), expert cache {hit}% hit "
                           f"(+{pcie}% of the routed experts over PCIe)",
            })

        with tempfile.TemporaryDirectory() as directory:
            runs = Path(directory)
            run = runs / "current"
            baseline = runs / "baseline"
            write_journal(run, [
                make_attempt(run, "a", 1, 10, 20, cached=20460, draft=(10, 6)),
                make_attempt(run, "b", 1, 40, 20, fresh=129, cached=20352, tokens=15),
                make_attempt(run, "c", 0, 70, 20, fresh=0, cached=140000, tokens=30),
            ])
            write_journal(baseline, [
                make_attempt(baseline, task, 1, start, 20)
                for task, start in zip("abc", (100, 130, 160))
            ])
            (run / "run.json").write_text(json.dumps({"strata_engine": {"expert_slots": 3997}}))
            journal = runs / "strata.jsonl"
            journal.write_text("\n".join([
                completion(16, 10, 90, 0.4), completion(46, 15, 50, 2),
                completion(47, 15, 60, 3), completion(76, 30, 98, 1.6),
                completion(106, 10, 91, 0.3),
            ]) + "\n")
            output = StringIO()
            with redirect_stdout(output):
                aggregate_hard51.main(["current", directory, "--baseline", "baseline", "--strata-journal", str(journal)])
            report = json.loads(output.getvalue())

        self.assertEqual(report["strata_config"], {"current": {"expert_slots": 3997}})
        self.assertEqual(report["strata_offload"], {
            "matched_requests": 2,
            "expert_cache_hit_percent": {"median": 94, "p10": 90},
            "pcie_routed_percent": {"median": 1, "p90": 1.6},
        })
        decode = report["decode_by_context"]
        self.assertEqual([row["max_context_tokens"] for row in decode], [20480, 32768, None])
        self.assertEqual([row["strata_offload"]["matched_requests"] for row in decode], [1, 0, 1])
        self.assertEqual(decode[0]["draft_acceptance_percent"], 60)
        self.assertEqual(report["prefill_by_fresh_tokens"], [
            {"max_fresh_tokens": 128, "requests": 1, "tokens_per_second": 10},
            {"max_fresh_tokens": 512, "requests": 1, "tokens_per_second": 64.5},
        ])
        self.assertEqual(report["baselines"]["baseline"]["strata_offload"]["matched_requests"], 1)
