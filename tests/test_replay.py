import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import _bootstrap  # noqa: F401

from benchlib import harbor, manifest
from scripts import replay, run_wave


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "original"
        self.target = self.root / "replay"
        self.entries = manifest.build_manifest(["first", "second"], 1, "original")
        for entry in self.entries:
            task = self.root / entry["task_id"]
            (task / "tests").mkdir(parents=True)
            (task / "task.toml").write_text('[environment]\ndocker_image = "local-only"\n')
            (task / "tests/config.json").write_text('{"fail_to_pass":["test"],"pass_to_pass":[]}')
        self.make_source(self.source, self.entries, [b"", None])

    def make_source(self, root, entries, patches):
        root.mkdir()
        manifest.write_manifest(entries, root / "manifest.jsonl")
        rows, commands = [], []
        for entry, data in zip(entries, patches, strict=True):
            task = self.root / entry["task_id"]
            job = root / "jobs" / entry["output_dir"]
            commands.append(harbor.command_string([
                "harbor", "run", "-p", str(task), "-e", "docker", "-m", "private",
                "--override-memory-mb", "8192", "--jobs-dir", str(job),
            ]))
            if data is None:
                rows.append(dict(entry, status="infra_error", reward=None))
            else:
                path = job / "job/trial/result.json"
                (path.parent / "agent").mkdir(parents=True)
                (path.parent / "agent/model.patch").write_bytes(data)
                path.write_text('{"task_name":"task"}')
                rows.append(dict(entry, status="scored", reward=1, result_path=str(path.relative_to(root))))
        (root / "run_commands.sh").write_text("\n".join(commands))
        (root / "results.json").write_text(json.dumps({"trials": rows}))

    def simulate(self, argv, *, reward=0, **kwargs):
        self.assertNotIn("-m", argv)
        self.assertEqual(argv[argv.index("-a") + 1], replay.AGENT)
        self.assertEqual(argv[argv.index("--override-memory-mb") + 1], "8192")
        path = Path(argv[argv.index("--jobs-dir") + 1]) / "job/trial"
        (path / "verifier").mkdir(parents=True)
        (path / "result.json").write_text(json.dumps({
            "task_name": Path(argv[argv.index("-p") + 1]).name,
            "config": {"agent": {"name": replay.AGENT}},
            "verifier_result": {"rewards": {"reward": reward}},
        }))
        (path / "verifier/output.json").write_text('{"tests":[]}')
        return subprocess.CompletedProcess(argv, 0)

    def test_recovery_reuses_only_verified_patches_and_preserves_inconclusive_failure(self):
        self.assertEqual(replay.main(["prepare", str(self.target), "--source-run", str(self.source)]), 0)
        with (
            patch.object(run_wave, "prefetch_task_image"),
            patch.object(run_wave, "check_docker_egress"),
            patch.object(run_wave, "remove_task_image"),
            patch.object(subprocess, "run", side_effect=self.simulate) as launch,
        ):
            self.assertEqual(replay.main(["run", str(self.target), "--no-telegram"]), 2)
            launch.assert_called_once()
            recovery = self.root / "recovery"
            self.make_source(recovery, self.entries[1:], [b"diff"])
            combined = self.root / "combined"
            replay.prepare(self.source, combined, [recovery], self.target)
            self.assertEqual(replay.main(["run", str(combined), "--no-telegram"]), 0)
            self.assertEqual(launch.call_count, 2)
        report = json.loads((combined / "comparison.json").read_text())
        self.assertEqual(report["summary"]["pass_to_fail"], 2)
        self.assertEqual(report["summary"]["audit_inconclusive"], 2)
        first, second = report["trials"]
        self.assertEqual(first["patch_bytes"], 0)
        self.assertIn("reused_result", first)
        self.assertEqual(second["source_run"], "recovery")

    def test_compiler_crash_retries_only_the_same_patch_once(self):
        for retry in ("passed", "crashed", "changed"):
            with self.subTest(retry=retry):
                target = self.root / retry
                replay.prepare(self.source, target)
                patch_path = target / "inputs/first/t1/model.patch"
                job = target / "jobs/first/t1/job/trial"

                def launch(argv, **kwargs):
                    if retry == "passed" and (target / "compiler-crash").exists():
                        result = self.simulate(argv, reward=1)
                        (job / "verifier/output.json").write_text('{"tests":[{"name":"test","status":"PASSED"}]}')
                        return result
                    result = self.simulate(argv)
                    (job / "verifier/run-script-stdout.txt").write_text(
                        "# golang.org/x/crypto/ssh\npanic: runtime error: index out of range\n"
                        "goroutine 684 [running]:\ncmd/compile/internal/ssagen.(*ssafn).AllocFrame()\n"
                    )
                    if retry == "changed":
                        patch_path.write_bytes(b"changed")
                    return result

                with (
                    patch.object(run_wave, "prefetch_task_image"),
                    patch.object(run_wave, "check_docker_egress"),
                    patch.object(run_wave, "remove_task_image"),
                    patch.object(subprocess, "run", side_effect=launch) as process,
                ):
                    run_wave.run(target, telegram=False)
                row = json.loads((target / "results.json").read_text())["trials"][0]
                if retry == "changed":
                    process.assert_called_once()
                    self.assertIn("retry_blocked", row)
                    continue
                self.assertEqual(process.call_count, 2)
                self.assertEqual(process.call_args_list[0].args, process.call_args_list[1].args)
                first = row["previous_attempt"]
                self.assertEqual(first["failure_kind"], "compiler_crash")
                self.assertIsNone(first["reward"])
                self.assertTrue((target / first["result_path"]).is_file())
                replay.compare(target)
                report = json.loads((target / "comparison.json").read_text())["trials"][0]
                if retry == "passed":
                    self.assertEqual(report["required_test_audit"]["verdict"], "passed")
                else:
                    self.assertEqual(row["status"], "infra_error")
                    self.assertIsNone(report["replay_reward"])
                    self.assertEqual(report["problem"], "compiler_crash")

    def test_legacy_zero_with_compiler_crash_is_not_reused(self):
        replay.prepare(self.source, self.target)
        command = harbor.read_run_commands(self.target / "run_commands.sh")[0]
        self.simulate(command)
        result = harbor.find_result(self.target / "jobs")
        (result.parent / "verifier/run-script-stderr.txt").write_text("cc1: internal compiler error: Segmentation fault")
        record = json.loads((self.target / "inputs.json").read_text())["first/t1"]
        prior = dict(record, replay_result=str(result.relative_to(self.target)), replay_reward=0)
        job = self.root / "combined"
        replay.reuse(self.target, prior, record, job)
        self.assertFalse(job.exists())
        self.assertNotIn("reused_result", record)

    def test_replay_uses_source_job_lock_and_rejects_other_verifier_versions(self):
        lock = self.source / "jobs/first/t1/job/lock.json"
        lock.write_text('{"harbor":{"version":"0.27.0"}}')
        replay.prepare(self.source, self.target)
        record = replay.validate_inputs(self.target)["first/t1"]
        command = harbor.read_run_commands(self.target / "run_commands.sh")[0]
        self.assertEqual(harbor.command_executable(command), harbor.versioned_harbor("0.27.0"))
        with patch.object(run_wave, "check_docker_egress", side_effect=ValueError("wrong version")) as check:
            with self.assertRaisesRegex(ValueError, "wrong version"):
                run_wave.run(self.target, telegram=False)
            check.assert_called_once_with(record["harbor_bin"], "0.27.0")
        self.simulate(command)
        result = harbor.find_result(self.target / "jobs")
        prior = dict(record, replay_result=str(result.relative_to(self.target)), replay_reward=0)
        dest = self.root / "combined"
        replay_lock = result.parent.parent / "lock.json"
        replay_lock.write_text('{"harbor":{"version":"0.31.0"}}')
        replay.reuse(self.target, prior, record, dest)
        self.assertFalse(dest.exists())
        replay_lock.write_bytes(lock.read_bytes())
        replay.reuse(self.target, prior, record, dest)
        self.assertEqual(replay.job_version(harbor.find_result(dest).parent), "0.27.0")

    def test_replay_preserves_explicit_source_executable(self):
        path = self.source / "run_commands.sh"
        path.write_text(path.read_text().replace("harbor run", "env PYTHONPATH=/src /custom/bin/harbor run"))
        replay.prepare(self.source, self.target)
        command = harbor.read_run_commands(self.target / "run_commands.sh")[0]
        self.assertEqual(harbor.command_executable(command), "/custom/bin/harbor")

    def test_rejects_changed_patch_and_command_before_launch(self):
        replay.prepare(self.source, self.target)
        path = self.target / "inputs/first/t1/model.patch"
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "patch changed"):
            replay.validate_inputs(self.target)
        path.write_bytes(b"")
        commands = self.target / "run_commands.sh"
        commands.write_text(commands.read_text().replace(replay.AGENT, "other"))
        with self.assertRaisesRegex(ValueError, "command mismatch"):
            replay.validate_inputs(self.target)

    def test_rejects_prior_verdict_for_different_patch_or_task(self):
        previous = self.root / "prior"
        previous.mkdir()
        record = dict(task_id="first", patch_sha256="original", source_result="source.json")
        prior = dict(record, replay_result="result.json", replay_reward=1, patch_sha256="different")
        with self.assertRaisesRegex(ValueError, "different input"):
            replay.reuse(previous, prior, record, self.target)
        prior["patch_sha256"] = record["patch_sha256"]
        (previous / "result.json").write_text(json.dumps({
            "task_name": "second", "config": {"agent": {"name": replay.AGENT}},
            "verifier_result": {"rewards": {"reward": 1}},
        }))
        with self.assertRaisesRegex(ValueError, "verifier evidence mismatch"):
            replay.reuse(previous, prior, record, self.target)
        self.assertFalse(self.target.exists())

    def test_rejects_recovery_with_changed_settings(self):
        recovery = self.root / "retry"
        self.make_source(recovery, self.entries[1:], [b"diff"])
        (self.source / "receipt.json").write_text('{"sampling_fingerprint":"a"}')
        (recovery / "receipt.json").write_text('{"sampling_fingerprint":"b"}')
        with self.assertRaisesRegex(ValueError, "sampling_fingerprint"):
            replay.prepare(self.source, self.target, [recovery])

    def test_recovery_requires_matching_identity_and_an_actual_gap(self):
        for entry, error in [(self.entries[0], "existing evidence"),
                             (dict(self.entries[1], seed="other"), "mismatched recovery")]:
            recovery = self.root / entry["task_id"] / "retry"
            self.make_source(recovery, [entry], [b"diff"])
            with self.assertRaisesRegex(ValueError, error):
                replay.prepare(self.source, self.target, [recovery])
