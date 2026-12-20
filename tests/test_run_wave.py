from contextlib import contextmanager, redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock, patch

import _bootstrap  # noqa: F401

from benchlib import harbor, manifest
from scripts import collect, run_wave


def stage_wave(root, images):
    entries = manifest.build_manifest(list(images), 1, "wave")
    manifest.write_manifest(entries, root / "manifest.jsonl")
    commands = []
    for entry in entries:
        task = entry["task_id"]
        task_dir = root / "tasks" / task
        task_dir.mkdir(parents=True)
        (task_dir / "task.toml").write_text(f'[environment]\ndocker_image = "{images[task]}"\n')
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


def recorded_tasks(root):
    return [json.loads(line)["task_id"]
            for line in (root / "attempts.jsonl").read_text().splitlines()]


class DockerWaveTests(unittest.TestCase):
    def test_cli_starts_one_observer_by_default_after_reserving_journal(self):
        for args in ([], ["--no-telegram"]):
            with self.subTest(args=args), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                stage_wave(root, {"old": "registry/suite:old"})
                write_result(root / "jobs/old/t1", "old")

                def start(run):
                    self.assertTrue((run / "attempts.jsonl").is_file())
                    self.assertFalse((run / "results.json").exists())

                with patch.object(run_wave.notify_telegram, "start_observer", side_effect=start) as observer:
                    self.assertEqual(run_wave.main([str(root), *args]), 0)
                if args:
                    observer.assert_not_called()
                else:
                    observer.assert_called_once_with(root.resolve())

    def test_prefetches_next_pending_trial_and_cleans_up_even_on_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage_wave(root, {task: f"registry/suite:{task}" for task in ("first", "reused", "third")})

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
                write_result(Path(argv[argv.index("--jobs-dir") + 1]), task)
                return subprocess.CompletedProcess(argv, 1 if task == "first" else 0)

            def wait_for_pull():
                events.append("wait for pull")
                rows = (root / "attempts.jsonl").read_text().splitlines()
                self.assertTrue(json.loads(rows[-1])["reused"])
                return 1

            def pull(argv, **kwargs):
                self.assertEqual(argv[:3], ["timeout", "--kill-after=10s", "30m"])
                events.append(("pull", argv[-2]))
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
            collected = root / "collected.json"
            self.assertEqual(collect.main(["--manifest", str(root / "manifest.jsonl"),
                                           "--out", str(collected), "--allow-missing"]), 2)
            rebuilt = json.loads(collected.read_text())
            self.assertEqual(rebuilt["summary"], summary)
            self.assertEqual([row["reward"] for row in rebuilt["trials"]], [None, 1, 1])

    def test_parallel_slots_refill_and_keep_shared_image_until_last_trial(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shared = "registry/suite:shared"
            third = "registry/suite:third"
            stage_wave(root, {"first": shared, "second": shared, "third": third})
            first_started, third_started, shared_removed = Event(), Event(), Event()
            prefetched = []

            @contextmanager
            def prefetch(image, image_registry):
                self.assertEqual(image_registry, "localhost:5000")
                prefetched.append(image)
                yield

            def launch(argv, **kwargs):
                task = Path(argv[argv.index("-p") + 1]).name
                if task == "first":
                    first_started.set()
                    self.assertTrue(third_started.wait(5))
                elif task == "second":
                    self.assertTrue(first_started.wait(5))
                else:
                    self.assertEqual(recorded_tasks(root), ["second"])
                    self.assertFalse(shared_removed.is_set())
                    third_started.set()
                    self.assertTrue(shared_removed.wait(5))
                write_result(Path(argv[argv.index("--jobs-dir") + 1]), task)
                return subprocess.CompletedProcess(argv, 0)

            def remove(image):
                if image == shared:
                    self.assertEqual(recorded_tasks(root), ["second", "first"])
                    shared_removed.set()

            with (
                patch("scripts.run_wave.prefetch_task_image", side_effect=prefetch),
                patch("scripts.run_wave.subprocess.run", side_effect=launch),
                patch("scripts.run_wave.remove_task_image", side_effect=remove) as cleanup,
            ):
                self.assertEqual(run_wave.run(root, "localhost:5000", concurrency=2), 0)
            self.assertEqual(prefetched, [shared, third])
            self.assertEqual([call.args[0] for call in cleanup.call_args_list], [shared, third])
            self.assertEqual(recorded_tasks(root), ["second", "first", "third"])
            results = json.loads((root / "results.json").read_text())
            self.assertEqual([row["task_id"] for row in results["trials"]], ["first", "second", "third"])

    def test_container_image_conflict_warns_and_finishes_wave(self):
        images = {task: f"registry/suite:{task}" for task in ("first", "second", "third")}
        for concurrency, conflict in (
            (1, "image is being used by stopped container e291209747bb"),
            (2, "container e291209747bb is using its referenced image 31ebe11c8cb1"),
        ):
            with self.subTest(concurrency=concurrency), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                stage_wave(root, images)
                errors = StringIO()

                def launch(argv, **kwargs):
                    if argv[0] == "docker":
                        self.assertEqual(argv[:-1], ["docker", "image", "rm", "--"])
                        if argv[-1] == images["first"]:
                            error = f"conflict: unable to delete {argv[-1]} (must be forced) - {conflict}"
                            return subprocess.CompletedProcess(argv, 1, "", error)
                    else:
                        task = Path(argv[argv.index("-p") + 1]).name
                        write_result(Path(argv[argv.index("--jobs-dir") + 1]), task)
                    return subprocess.CompletedProcess(argv, 0, "", "")

                with (
                    patch("scripts.run_wave.prefetch_task_image"),
                    patch("scripts.run_wave.subprocess.run", side_effect=launch),
                    redirect_stderr(errors),
                ):
                    self.assertEqual(run_wave.run(root, concurrency=concurrency), 0)
                self.assertIn(images["first"], errors.getvalue())
                self.assertIn("e291209747bb", errors.getvalue())
                self.assertCountEqual(recorded_tasks(root), images)
                results = json.loads((root / "results.json").read_text())
                self.assertEqual(results["summary"]["n_scored"], 3)

    def test_parallel_cleanup_failure_drains_active_trials_without_starting_more(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage_wave(root, {task: f"registry/suite:{task}" for task in ("first", "second", "third")})
            second_started, cleanup_failed = Event(), Event()

            def launch(argv, **kwargs):
                task = Path(argv[argv.index("-p") + 1]).name
                if task == "first":
                    self.assertTrue(second_started.wait(5))
                elif task == "second":
                    second_started.set()
                    self.assertTrue(cleanup_failed.wait(5))
                else:
                    self.fail("started another trial after Docker cleanup failed")
                write_result(Path(argv[argv.index("--jobs-dir") + 1]), task)
                return subprocess.CompletedProcess(argv, 0)

            def remove(image):
                if image.endswith(":first"):
                    cleanup_failed.set()
                    raise RuntimeError("permission denied")

            with (
                patch("scripts.run_wave.prefetch_task_image"),
                patch("scripts.run_wave.subprocess.run", side_effect=launch),
                patch("scripts.run_wave.remove_task_image", side_effect=remove),
                self.assertRaisesRegex(RuntimeError, "permission denied"),
            ):
                run_wave.run(root, concurrency=2)
            self.assertEqual(recorded_tasks(root), ["first", "second"])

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

    def test_image_removal_ignores_missing_image_and_surfaces_other_conflicts(self):
        command = ["docker", "image", "rm", "--", "registry/suite:task"]
        with patch("scripts.run_wave.subprocess.run", side_effect=[
            subprocess.CompletedProcess(command, 1, "", "No such image: registry/suite:task"),
            subprocess.CompletedProcess(command, 1, "", "conflict: image has dependent child images"),
        ]):
            run_wave.remove_task_image(command[-1])
            with self.assertRaisesRegex(RuntimeError, "dependent child images"):
                run_wave.remove_task_image(command[-1])
