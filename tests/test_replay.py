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

    def simulate(self, argv, **kwargs):
        self.assertNotIn("-m", argv)
        self.assertEqual(argv[argv.index("-a") + 1], replay.AGENT)
        self.assertEqual(argv[argv.index("--override-memory-mb") + 1], "8192")
        path = Path(argv[argv.index("--jobs-dir") + 1]) / "job/trial"
        (path / "verifier").mkdir(parents=True)
        (path / "result.json").write_text(json.dumps({
            "task_name": Path(argv[argv.index("-p") + 1]).name,
            "config": {"agent": {"name": replay.AGENT}},
            "verifier_result": {"rewards": {"reward": 0}},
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
