"""Offline end-to-end CLI test: build manifest -> render (with fixture receipt)
-> synthetic harbor trial results -> collect. Everything under a tmpdir,
subprocesses only, zero network."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _bootstrap

from benchlib import config, harbor, manifest

ROOT = _bootstrap.ROOT


def run_script(name, *args, cwd):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / name), *[str(a) for a in args]],
        capture_output=True, text=True, cwd=str(cwd),
    )


class TestOfflineRunFlow(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.run_id = "cli-test"
        self.run_dir = self.tmp / "runs" / self.run_id

        self.model_cfg = self.tmp / "model.json"
        model = {
            "base_url": "http://127.0.0.1:9/v1",
            "model": "auto",
            "slug": "fixture",
            "sampling": {"reasoning_effort": "low", "temperature": 1.0},
        }
        self.model_cfg.write_text(json.dumps(model))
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
            "sampling_fingerprint": config.sampling_fingerprint(model["sampling"]),
            "base_url": "http://upstream:1234/v1",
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
        self.assertEqual(meta["harbor_version"], "0.27.0")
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
        self.assertIn("/harbor-0.27.0/bin/harbor run ", sh)
        self.assertIn("version=2.4.6", sh)
        self.assertIn(" -e docker ", sh)
        self.assertIn("fixture-served-model", sh)
        self.assertIn("base_url=http://127.0.0.1:9/v1", sh)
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
                       "--run-id", self.run_id, "--trials", 2,
                       cwd=self.tmp)
        self.assertEqual(m.returncode, 0, m.stderr)
        first, second = manifest.read_manifest(self.run_dir / "manifest.jsonl")
        trial = self.run_dir / "jobs" / first["output_dir"] / "job" / "trial"
        trial.mkdir(parents=True)
        (trial / "result.json").write_text(json.dumps({
            "task_name": first["task_id"], "verifier_result": {"rewards": {"reward": 1}},
        }))
        out = self.run_dir / "results.json"
        collect_args = ("--manifest", self.run_dir / "manifest.jsonl", "--out", out)
        c = run_script("collect.py", *collect_args, cwd=self.tmp)
        self.assertEqual(c.returncode, 2, c.stdout + c.stderr)
        scorecard = json.loads(out.read_text())
        self.assertEqual([row["reward"] for row in scorecard["trials"]], [1, None])
        self.assertEqual(scorecard["summary"]["n_trials"], 2)
        self.assertEqual(scorecard["summary"]["n_infra_errors"], 1)
        self.assertEqual(scorecard["summary"]["tasks_all_trials_resolved"], [])
        self.assertEqual(scorecard["missing"], [f"{second['task_id']}:t2"])
        c = run_script("collect.py", *collect_args, "--allow-missing", cwd=self.tmp)
        self.assertEqual(c.returncode, 0, c.stdout + c.stderr)
        self.assertEqual(json.loads(out.read_text()), scorecard)

    def test_deepswe_mini_manifest_and_render(self):
        bench = ROOT / "configs/deepswe-mini.json"
        label = "DeepSWE-mini · Qwen4 UD3.5 high · GTi13 · 1/3"
        built = run_script("build_manifest.py", "--model-config", self.model_cfg,
                           "--bench-config", bench, "--run-id", self.run_id,
                           "--telegram-label", label,
                           "--out", self.run_dir / "manifest.jsonl", cwd=ROOT)
        self.assertEqual(built.returncode, 0, built.stderr)
        path = self.run_dir / "manifest.jsonl"
        entries = manifest.read_manifest(path)
        ids = manifest.manifest_task_ids(entries)
        self.assertEqual(len(ids), 16)
        self.assertEqual(entries, manifest.build_manifest(ids, 3, self.run_id))
        meta = config.load(self.run_dir / "run.json")
        self.assertEqual(meta["telegram_label"], label)
        self.assertEqual(meta["dataset"], "LocalLLaMA/deepswe-mini")
        self.assertEqual(meta["harbor_version"], "0.31.0")
        self.assertEqual(meta["dataset_revision"], config.load(bench)["dataset_revision"])

        out = self.run_dir / "run_commands.sh"
        args = ("render_commands.py", "--model-config", self.model_cfg, "--manifest", path,
                "--receipt", self.receipt, "--out", out, "--bench-config")
        missing = run_script(*args, bench, cwd=ROOT)
        self.assertEqual(missing.returncode, 2)
        self.assertIn("context_window", missing.stderr)
        receipt = json.loads(self.receipt.read_text())
        receipt["health"] = {"max_context": 262144}
        self.receipt.write_text(json.dumps(receipt))
        rendered = run_script(*args, bench, cwd=ROOT)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        for cmd, entry in zip(harbor.read_run_commands(out), entries, strict=True):
            self.assertEqual(cmd[2], str(Path.home() / ".local/share/agent-evals/harbor-0.31.0/bin/harbor"))
            self.assertIn("version=3.1.0", cmd)
            native = next(arg.removeprefix("config=") for arg in cmd if arg.startswith("config="))
            self.assertEqual(json.loads(native)["model"]["context_window"], 262144)
            self.assertEqual(cmd[cmd.index("-p") + 1], f"build/deep-swe/tasks/{entry['task_id']}")
            self.assertEqual(cmd[cmd.index("--agent-timeout-multiplier") + 1], "2.0")
        for overrides, reason in [((self.bench_cfg,), "dataset"),
                                  ((bench, "--agent", "codex"), "Codex")]:
            refused = run_script(*args, *overrides, cwd=self.tmp)
            self.assertEqual(refused.returncode, 2, refused.stderr)
            self.assertIn(reason, refused.stderr)

    def test_render_rejects_model_or_sampling_mismatch_before_writing(self):
        self.run_dir.mkdir(parents=True)
        entries = manifest.build_manifest(["task"], 1, self.run_id)
        manifest_path = self.run_dir / "manifest.jsonl"
        manifest.write_manifest(entries, manifest_path)
        out = self.run_dir / "run_commands.sh"
        out.write_text("# reviewed commands\n")
        model = json.loads(self.model_cfg.read_text())
        for overrides, message in (
            ({"sampling": {**model["sampling"], "reasoning_effort": "xhigh"}}, "sampling fingerprint"),
            ({"model": "another-model"}, "differs from receipt model"),
        ):
            with self.subTest(overrides=overrides):
                self.model_cfg.write_text(json.dumps(model | overrides))
                r = run_script("render_commands.py",
                               "--model-config", self.model_cfg, "--bench-config", self.bench_cfg,
                               "--manifest", manifest_path, "--receipt", self.receipt,
                               "--out", out, cwd=self.tmp)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn(message, r.stderr)
                self.assertEqual(out.read_text(), "# reviewed commands\n")

    def test_render_keeps_one_bundle_lock_per_run(self):
        self.run_dir.mkdir(parents=True)
        path = self.run_dir / "manifest.jsonl"
        manifest.write_manifest(manifest.build_manifest(["task"], 1, self.run_id), path)
        out = self.run_dir / "run_commands.sh"
        args = ("render_commands.py", "--model-config", self.model_cfg, "--bench-config",
                self.bench_cfg, "--manifest", path, "--receipt", self.receipt, "--out", out)
        bench = json.loads(self.bench_cfg.read_text())
        bundle = self.tmp / "bundle"
        bench["protocol"].update(mini_swe_bundle=str(bundle), extra_docker_compose="relay.json")
        self.bench_cfg.write_text(json.dumps(bench))
        for libc in ("glibc", "musl"):
            launcher = bundle / libc / "venv/bin/mini-swe-agent"
            launcher.parent.mkdir(parents=True)
            launcher.touch()
        (bundle / "setup.sh").touch()
        lock = bundle / "requirements.txt"
        lock.write_text("mini-swe-agent==2.4.6\n")
        first = run_script(*args, cwd=self.tmp)
        self.assertEqual(first.returncode, 0, first.stderr)
        argv, = harbor.read_run_commands(out)
        self.assertIn("skip_install=true", argv)
        self.assertIn(f"MINI_SWE_LOCK_SHA256={hashlib.sha256(lock.read_bytes()).hexdigest()}", argv)
        self.assertIn("LITELLM_LOCAL_MODEL_COST_MAP=True", argv)
        self.assertFalse(any(arg.startswith("UV_CONSTRAINT=") for arg in argv))
        self.assertIn("relay.json", argv)
        self.assertEqual(json.loads(argv[argv.index("--mounts") + 1]), [
            {"type": "bind", "source": str(bundle), "target": "/opt/mini-swe", "read_only": True},
        ])

        original = out.read_bytes()
        (self.run_dir / "jobs").mkdir()
        lock.write_text("mini-swe-agent==2.4.6\nother==1.0\n")
        changed = run_script(*args, cwd=self.tmp)
        self.assertEqual(changed.returncode, 2)
        self.assertIn("change the agent bundle", changed.stderr)
        self.assertEqual(out.read_bytes(), original)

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
        self.assertIn("ignores temperature", r.stderr)
        argv, = harbor.read_run_commands(out)
        self.assertEqual(argv[0], "env")
        self.assertTrue(argv[1].startswith(f"PYTHONPATH={ROOT / 'src'}:"))
        self.assertTrue(argv[1].endswith("/v2/tooling"))
        self.assertEqual(argv[argv.index("-a") + 1], "agent_evals.codex_agent:ArchiveCodex")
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
