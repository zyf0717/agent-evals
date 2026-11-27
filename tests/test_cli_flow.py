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
        # shipped bench config is fine offline; it points builder vars at
        # placeholders we never touch (no execution happens here)
        self.bench_cfg = self.tmp / "bench.json"
        self.bench_cfg.write_text(
            (ROOT / "configs" / "swe-bench-pro-v2.json").read_text()
        )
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
        self.assertIn("export PODMAN_COMPOSE_WARNING_LOGS=false\n", sh)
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


if __name__ == "__main__":
    unittest.main()
