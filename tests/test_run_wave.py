import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import _bootstrap  # noqa: F401

from benchlib import harbor, manifest
from scripts import run_wave


class DockerWaveTests(unittest.TestCase):
    def test_reuses_result_and_cleans_up_between_trials_even_on_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entries = manifest.build_manifest(["first", "second", "third"], 1, "wave")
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

            write_result(root / "jobs/first/t1", "first", "NonZeroAgentExitCodeError")
            (root / "reviewed-verdicts.json").write_text(json.dumps([
                {"task_id": "first", "trial": 1, "reward": 1},
            ]))
            events = []

            def launch(argv, **kwargs):
                if argv[0] == "docker":
                    events.append(argv)
                    rows = (root / "attempts.jsonl").read_text().splitlines()
                    self.assertEqual(json.loads(rows[-1])["task_id"], argv[-1].split(":")[1])
                    return subprocess.CompletedProcess(argv, 0, "", "")
                task = Path(argv[argv.index("-p") + 1]).name
                self.assertEqual(argv[argv.index("-e") + 1], "docker")
                events.append(task)
                if task == "second":
                    return subprocess.CompletedProcess(argv, 1)
                write_result(Path(argv[argv.index("--jobs-dir") + 1]), task)
                return subprocess.CompletedProcess(argv, 0)

            with patch("scripts.run_wave.subprocess.run", side_effect=launch):
                self.assertEqual(run_wave.run(root), 2)
            self.assertEqual(events, [
                "second", ["docker", "image", "rm", "--", "registry/suite:second"],
                "third", ["docker", "image", "rm", "--", "registry/suite:third"],
            ])
            summary = json.loads((root / "results.json").read_text())["summary"]
            self.assertEqual(summary["n_scored"], 2)
            self.assertEqual(summary["n_infra_errors"], 1)

    def test_image_removal_ignores_missing_image_and_surfaces_conflicts(self):
        command = ["docker", "image", "rm", "--", "registry/suite:task"]
        with patch("scripts.run_wave.subprocess.run", side_effect=[
            subprocess.CompletedProcess(command, 1, "", "No such image: registry/suite:task"),
            subprocess.CompletedProcess(command, 1, "", "image is in use"),
        ]):
            run_wave.remove_task_image(command[-1])
            with self.assertRaisesRegex(RuntimeError, "image is in use"):
                run_wave.remove_task_image(command[-1])
