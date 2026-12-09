import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import _bootstrap  # noqa: F401

from benchlib import harbor, manifest
from scripts import run_wave


class DockerWaveTests(unittest.TestCase):
    def test_prefetches_next_pending_trial_and_cleans_up_even_on_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entries = manifest.build_manifest(["first", "reused", "third"], 1, "wave")
            manifest.write_manifest(entries, root / "manifest.jsonl")
            commands = []
            for entry in entries:
                task = entry["task_id"]
                task_dir = root / "tasks" / task
                task_dir.mkdir(parents=True)
                (task_dir / "task.toml").write_text(
                    f'[environment]\ndocker_image = "registry/suite:{task}"\n'
                )
                commands.append(harbor.command_string([
                    "harbor", "run", "-p", str(task_dir), "-e", "podman",
                    "--jobs-dir", str(root / "jobs" / entry["output_dir"]),
                ]))
            (root / "run_commands.sh").write_text("\n".join(commands))

            def write_result(job, task, exception=None):
                job.mkdir(parents=True, exist_ok=True)
                (job / "result.json").write_text(json.dumps({
                    "task_name": task, "verifier_result": {"rewards": {"reward": 1}},
                    "exception_info": {"exception_type": exception},
                }))

            write_result(root / "jobs/reused/t1", "reused", "NonZeroAgentExitCodeError")
            (root / "reviewed-verdicts.json").write_text(json.dumps([
                {"task_id": "reused", "trial": 1, "reward": 1},
            ]))
            events = []

            def launch(argv, **kwargs):
                if argv[0] == "docker":
                    action, image = argv[2], argv[-1]
                    events.append((action, image))
                    if action == "inspect":
                        return subprocess.CompletedProcess(argv, 1)
                    rows = (root / "attempts.jsonl").read_text().splitlines()
                    self.assertEqual(json.loads(rows[-1])["task_id"], image.split(":")[1])
                    return subprocess.CompletedProcess(argv, 0, "", "")
                task = Path(argv[argv.index("-p") + 1]).name
                self.assertEqual(argv[argv.index("-e") + 1], "docker")
                events.append(task)
                if task == "first":
                    return subprocess.CompletedProcess(argv, 1)
                write_result(Path(argv[argv.index("--jobs-dir") + 1]), task)
                return subprocess.CompletedProcess(argv, 0)

            def wait_for_pull():
                events.append("wait for pull")
                rows = (root / "attempts.jsonl").read_text().splitlines()
                self.assertTrue(json.loads(rows[-1])["reused"])
                return 1

            def pull(argv, **kwargs):
                self.assertEqual(argv[:3], ["timeout", "--kill-after=10s", "30m"])
                events.append(("pull", argv[-1]))
                return Mock(wait=Mock(side_effect=wait_for_pull), poll=Mock(return_value=1))

            with (
                patch("scripts.run_wave.subprocess.run", side_effect=launch),
                patch("scripts.run_wave.subprocess.Popen", side_effect=pull),
            ):
                self.assertEqual(run_wave.run(root), 2)
            self.assertEqual(events, [
                ("inspect", "registry/suite:third"), ("pull", "registry/suite:third"),
                "first", ("rm", "registry/suite:first"), "wait for pull",
                "third", ("rm", "registry/suite:third"),
            ])
            summary = json.loads((root / "results.json").read_text())["summary"]
            self.assertEqual(summary["n_scored"], 2)
            self.assertEqual(summary["n_infra_errors"], 1)

    def test_pull_retries_until_success_or_three_attempts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            docker = root / "docker"
            docker.write_text(
                '#!/bin/sh\nprintf "%s\\n" "$*" >> "$PULL_ATTEMPTS"\n'
                'test "$(wc -l < "$PULL_ATTEMPTS")" -eq "$SUCCEED_ON"\n'
            )
            sleep = root / "sleep"
            sleep.write_text("#!/bin/sh\nexit 0\n")
            for command in (docker, sleep):
                command.chmod(0o755)

            for succeed_on, expected_attempts, expected_exit in ((2, 2, 0), (0, 3, 1)):
                with self.subTest(succeed_on=succeed_on):
                    attempts = root / f"attempts-{succeed_on}"
                    result = subprocess.run(
                        ["sh", "-c", run_wave.PULL_WITH_RETRIES, "prefetch", "registry/suite:next"],
                        env={**os.environ, "PATH": f"{root}{os.pathsep}{os.environ['PATH']}",
                             "PULL_ATTEMPTS": str(attempts), "SUCCEED_ON": str(succeed_on)},
                        capture_output=True, text=True, timeout=5,
                    )
                    self.assertEqual(result.returncode, expected_exit, result.stderr)
                    self.assertEqual(attempts.read_text().splitlines(), [
                        "image pull --quiet -- registry/suite:next",
                    ] * expected_attempts)

    def test_interrupted_trial_stops_pending_prefetch(self):
        pull = Mock(poll=Mock(return_value=None))
        with (
            patch("scripts.run_wave.subprocess.run", return_value=Mock(returncode=1)),
            patch("scripts.run_wave.subprocess.Popen", return_value=pull),
            self.assertRaises(KeyboardInterrupt),
            run_wave.prefetch_task_image("registry/suite:next"),
        ):
            raise KeyboardInterrupt
        pull.terminate.assert_called_once_with()
        pull.wait.assert_called_once_with()

    def test_image_removal_ignores_missing_image_and_surfaces_conflicts(self):
        command = ["docker", "image", "rm", "--", "registry/suite:task"]
        with patch("scripts.run_wave.subprocess.run", side_effect=[
            subprocess.CompletedProcess(command, 1, "", "No such image: registry/suite:task"),
            subprocess.CompletedProcess(command, 1, "", "image is in use"),
        ]):
            run_wave.remove_task_image(command[-1])
            with self.assertRaisesRegex(RuntimeError, "image is in use"):
                run_wave.remove_task_image(command[-1])
