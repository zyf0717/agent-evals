"""Offline end-to-end CLI test: build manifest -> render (with fixture receipt)
-> synthetic harbor trial results -> collect. Everything under a tmpdir,
subprocesses only, zero network."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _bootstrap

from benchlib import harbor

ROOT = _bootstrap.ROOT


def run_script(name, *args, cwd):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / name), *[str(a) for a in args]],
        capture_output=True, text=True, cwd=str(cwd),
    )


class TestOfflineRunFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.run_id = "cli-test"
        self.run_dir = self.tmp / "runs" / self.run_id

        self.model_cfg = self.tmp / "model.json"
        self.model_cfg.write_text(json.dumps({
            "base_url": "http://127.0.0.1:9/v1",
            "model": "auto",
            "slug": "fixture",
            "sampling": {"reasoning_effort": "low", "temperature": 1.0},
        }))
        # Legacy configs may carry a backend field. The renderer always uses Docker.
        self.bench_cfg = self.tmp / "bench.json"
        bench = json.loads((ROOT / "configs" / "swe-bench-pro-v2.json").read_text())
        bench["protocol"]["environment"] = "podman"
        self.bench_cfg.write_text(json.dumps(bench))
        self.tasks = self.tmp / "tasks.txt"
        self.tasks.write_text("instance_Fixture__task-a\n")
        self.receipt = self.tmp / "receipt.json"
        self.receipt.write_text(json.dumps({
            "resolved_model": "fixture-served-model",
            "sampling_fingerprint": "fixturefp",
        }))

    def test_manifest_render_collect(self):
        # 1. manifest defaults into runs/<run-id>/ and drops run.json meta
        m = run_script("build_manifest.py",
                       "--model-config", self.model_cfg,
                       "--bench-config", self.bench_cfg,
                       "--tasks", self.tasks,
                       "--run-id", self.run_id, "--trials", 1,
                       cwd=self.tmp)
        self.assertEqual(m.returncode, 0, m.stderr)
        manifest = self.run_dir / "manifest.jsonl"
        self.assertTrue(manifest.is_file(), m.stdout)
        meta = json.loads((self.run_dir / "run.json").read_text())
        self.assertEqual(meta["run_id"], self.run_id)
        entries = [json.loads(l) for l in manifest.read_text().splitlines() if l.strip()]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["output_dir"], "instance_Fixture__task-a/t1")

        # 2. render refuses model=auto without a receipt
        r0 = run_script("render_commands.py",
                        "--model-config", self.model_cfg,
                        "--bench-config", self.bench_cfg,
                        "--manifest", manifest,
                        "--out", self.run_dir / "nope.sh",
                        cwd=self.tmp)
        self.assertNotEqual(r0.returncode, 0)
        self.assertIn("receipt", r0.stderr + r0.stdout)

        # 3. render with fixture receipt resolves auto and uses the run jobs root
        r1 = run_script("render_commands.py",
                        "--model-config", self.model_cfg,
                        "--bench-config", self.bench_cfg,
                        "--manifest", manifest,
                        "--receipt", self.receipt,
                        "--out", self.run_dir / "run_commands.sh",
                        cwd=self.tmp)
        self.assertEqual(r1.returncode, 0, r1.stderr)
        sh = (self.run_dir / "run_commands.sh").read_text()
        self.assertIn(" -e docker ", sh)
        self.assertIn("fixture-served-model", sh)
        self.assertIn("--env-file", sh)
        jobs_root = self.run_dir / "jobs"
        self.assertIn(f"{jobs_root}/instance_Fixture__task-a/t1", sh,
                      "rendered --jobs-dir must live under the run jobs root")
        self.assertIn("# NOT EXECUTED", sh)

        # 4. synthetic harbor trial result under exactly that jobs dir
        result = {
            "task_name": "swebench-pro/instance_Fixture__task-a",
            "verifier_result": {"rewards": {"reward": 1.0}},
        }
        trial = jobs_root / "instance_Fixture__task-a" / "t1" / "job-s" / "trial-s"
        trial.mkdir(parents=True)
        (trial / "result.json").write_text(json.dumps(result))

        # 5. collect finds it through the same run-relative layout
        c = run_script("collect.py",
                       "--manifest", manifest,
                       "--out", self.run_dir / "results.json",
                       cwd=self.tmp)
        self.assertEqual(c.returncode, 0, c.stderr + c.stdout)
        out = json.loads((self.run_dir / "results.json").read_text())
        self.assertEqual(out["summary"]["n_scored"], 1)
        self.assertEqual(out["summary"]["resolved_trials"], 1)
        self.assertEqual(out["missing"], [])

    def test_collect_missing_result_is_retryable(self):
        m = run_script("build_manifest.py",
                       "--model-config", self.model_cfg,
                       "--bench-config", self.bench_cfg,
                       "--tasks", self.tasks,
                       "--run-id", self.run_id, "--trials", 1,
                       cwd=self.tmp)
        self.assertEqual(m.returncode, 0, m.stderr)
        c = run_script("collect.py",
                       "--manifest", self.run_dir / "manifest.jsonl",
                       "--out", self.run_dir / "results.json",
                       cwd=self.tmp)
        self.assertEqual(c.returncode, 2, c.stdout + c.stderr)

    def test_codex_render_and_agent_change_after_trials_exist(self):
        m = run_script("build_manifest.py",
                       "--model-config", self.model_cfg,
                       "--bench-config", self.bench_cfg,
                       "--tasks", self.tasks,
                       "--run-id", self.run_id, "--trials", 1,
                       cwd=self.tmp)
        self.assertEqual(m.returncode, 0, m.stderr)
        out = self.run_dir / "run_commands.sh"
        render_args = (
            "--model-config", self.model_cfg, "--bench-config", self.bench_cfg,
            "--manifest", self.run_dir / "manifest.jsonl", "--receipt", self.receipt,
            "--out", out,
        )
        r = run_script("render_commands.py", *render_args, "--agent", "codex",
                       cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        argv, = harbor.read_run_commands(out)
        self.assertEqual(argv[0], "env")
        self.assertTrue(argv[1].endswith("/v2/tooling"))
        self.assertEqual(argv[argv.index("-a") + 1], "locked_codex:LockedCodex")
        self.assertIn("openai/fixture-served-model", argv)
        self.assertIn("base_url=http://127.0.0.1:9/v1", argv)
        self.assertIn("MSWEA_API_KEY", argv)
        self.assertEqual(argv[argv.index("--effort") + 1], "low")
        self.assertNotIn("--mounts", argv)
        self.assertNotIn("version=2.4.6", argv)

        bench = json.loads(self.bench_cfg.read_text())
        bench["protocol"]["agent"] = "codex"
        self.bench_cfg.write_text(json.dumps(bench))
        r = run_script("render_commands.py", *render_args, cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(harbor.read_run_commands(out), [argv])

        (self.run_dir / "jobs").mkdir()
        r = run_script("render_commands.py", *render_args, "--agent", "mini-swe-agent",
                       cwd=self.tmp)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("use a new run ID", r.stderr)
        self.assertEqual(harbor.read_run_commands(out), [argv])


if __name__ == "__main__":
    unittest.main()
