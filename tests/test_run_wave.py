from contextlib import contextmanager, redirect_stderr
import fcntl
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Barrier, Event
import time
import unittest
from unittest.mock import Mock, call, patch

import _bootstrap  # noqa: F401

from benchlib import config, harbor, manifest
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


def write_start_timeout(path):
    path.write_text(json.dumps({
        "task_name": "task", "finished_at": "done", "environment_setup": {"started_at": "t"},
        "exception_info": {"exception_type": "EnvironmentStartTimeoutError"},
        "agent_execution": None, "agent_result": None, "verifier": None, "verifier_result": None,
    }))


def recorded_tasks(root):
    return [json.loads(line)["task_id"]
            for line in (root / "attempts.jsonl").read_text().splitlines()]


class DockerWaveTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(run_wave, "DOCKER_LOCK", Path(temp) / "docker.lock"))
        self.egress = self.enterContext(patch.object(run_wave, "check_docker_egress"))
        self.observer = self.enterContext(patch.object(run_wave.notify_telegram, "start_observer"))

    def test_trial_timeout_reserves_time_for_verification(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "task").mkdir()
            for seconds, multiplier, expected in [(3000, "2.5", "4h"), (10800, "2.0", "7h")]:
                (root / "task/task.toml").write_text(f"[agent]\ntimeout_sec = {seconds}\n")
                command = ["harbor", "run", "-p", "task", "--agent-timeout-multiplier", multiplier]
                self.assertEqual(run_wave.trial_timeout(command, root), expected)

    def test_failed_egress_check_leaves_wave_unstarted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage_wave(root, {"task": "image"})
            self.egress.side_effect = ValueError("egress probe failed")
            with self.assertRaisesRegex(ValueError, "egress probe failed"):
                run_wave.run(root)
            self.assertFalse((root / "attempts.jsonl").exists())
            self.assertFalse((root / "jobs").exists())

    def test_policy_failure_retries_once_only_for_a_confirmed_pending_job(self):
        def fail_policy(argv, stdout, **kwargs):
            job = Path(argv[argv.index("--jobs-dir") + 1]) / "job"
            job.mkdir()
            (job / "result.json").write_text(json.dumps({
                "n_total_trials": 1, "stats": {"n_pending_trials": pending, "n_retries": 0,
                    "n_completed_trials": 0, "n_running_trials": 0, "n_errored_trials": 0},
            }))
            stdout.write("ValueError: The execution phase network policy differs from a broader setup")
            return subprocess.CompletedProcess(argv, 1)

        for pending in (0, 1):
            with self.subTest(pending=pending), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                stage_wave(root, {"task": "image"})
                with (
                    patch.object(run_wave, "prefetch_task_image"),
                    patch.object(run_wave, "remove_task_image"),
                    patch.object(run_wave.time, "sleep"),
                    patch.object(subprocess, "run", side_effect=fail_policy) as launch,
                ):
                    self.assertEqual(run_wave.run(root), 2)
                self.assertEqual(launch.call_count, 1 + pending)
                self.assertEqual(recorded_tasks(root), ["task"])
                row, = json.loads((root / "results.json").read_text())["trials"]
                self.assertEqual(row["failure_kind"], "egress_policy" if pending else "missing_result")
                self.assertEqual("previous_attempt" in row, bool(pending))

    def test_start_timeout_with_verifier_output_cannot_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            job = Path(directory)
            (job / "verifier").mkdir()
            (job / "verifier/output.json").write_text("{}")
            write_start_timeout(job / "result.json")
            self.assertFalse(run_wave.retryable_start(harbor.trial_outcome(job)))

    def test_failed_retry_probe_stops_dispatch_and_records_original_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage_wave(root, {"first": "image", "second": "image"})
            self.egress.side_effect = [None, ValueError("egress probe failed")]
            failure = dict(status="infra_error", reward=None, failure_kind="egress_policy", pre_agent=True)
            with (
                patch.object(run_wave, "prefetch_task_image"),
                patch.object(run_wave, "launch_harbor", return_value=failure) as launch,
                patch.object(run_wave.time, "sleep"),
                self.assertRaisesRegex(RuntimeError, "egress probe failed"),
            ):
                run_wave.run(root)
            launch.assert_called_once()
            row = json.loads((root / "attempts.jsonl").read_text())
            self.assertEqual(row["retry_blocked"], "egress probe failed")
            self.assertFalse((root / "results.json").exists())

    def test_start_timeout_preserves_evidence_and_collects_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage_wave(root, {"task": "image"})

            def launch(argv, **kwargs):
                path = root / "jobs/task/t1/result.json"
                if not (root / "pre-agent").exists():
                    write_start_timeout(path)
                else:
                    write_result(path.parent, "task")
                return subprocess.CompletedProcess(argv, 0)

            with (
                patch.object(run_wave, "prefetch_task_image"),
                patch.object(run_wave, "remove_task_image"),
                patch.object(run_wave.time, "sleep"),
                patch.object(subprocess, "run", side_effect=launch) as process,
            ):
                self.assertEqual(run_wave.run(root), 0)
            self.assertEqual(process.call_args_list[0].args, process.call_args_list[1].args)
            self.assertEqual(self.egress.call_count, 2)
            entries = manifest.read_manifest(root / "manifest.jsonl")
            row, = harbor.harvest(root / "jobs", entries)["results"]
            self.assertEqual(row["reward"], 1)
            first = row["previous_attempt"]
            self.assertTrue((root / first["log"]).is_file())
            self.assertEqual(harbor.parse_trial_result(root / first["result_path"])["exception"],
                             "EnvironmentStartTimeoutError")

    def test_replay_skips_only_missing_patch_before_docker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage_wave(root, {"empty": "image", "missing": "unused"})
            (root / "run.json").write_text('{"agent":"recovery_agents:ExactReplayAgent"}')
            (root / "empty.patch").touch()
            commands = root / "run_commands.sh"
            lines = [f"{line} -a recovery_agents:ExactReplayAgent --ak patch_path={name}.patch"
                     for name, line in zip(("empty", "missing"), commands.read_text().splitlines())]
            commands.write_text("\n".join(lines))

            def simulate(argv, **kwargs):
                write_result(Path(argv[argv.index("--jobs-dir") + 1]), "empty")
                return subprocess.CompletedProcess(argv, 0)

            with (
                patch.object(run_wave, "remove_task_image") as cleanup,
                patch.object(run_wave, "prefetch_task_image"),
                patch.object(subprocess, "run", side_effect=simulate) as launch,
            ):
                self.assertEqual(run_wave.run(root, workspace=root), 2)
            launch.assert_called_once()
            cleanup.assert_called_once_with("image")
            self.assertFalse((root / "jobs/missing").exists())
            self.assertEqual(recorded_tasks(root), ["empty", "missing"])
            results = json.loads((root / "results.json").read_text())
            self.assertEqual(results["summary"]["n_scored"], 1)
            self.assertEqual(results["trials"][1]["error"], "missing source patch")
            self.assertIsNone(results["trials"][1]["reward"])

    def test_model_outage_drains_active_trials_and_leaves_rest_pending(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage_wave(root, {task: task for task in ("first", "second", "third")})
            (root / "receipt.json").write_text('{"base_url":"http://127.0.0.1:1234/v1"}')
            started, checked = Event(), Event()

            def launch(run, index, total, entry, *args, **kwargs):
                if index == 1:
                    self.assertTrue(started.wait(5))
                    return {**entry, "status": "infra_error", "reward": None, "exception": "RuntimeError"}
                self.assertEqual(index, 2)
                started.set()
                self.assertTrue(checked.wait(5))
                return {**entry, "status": "scored", "reward": 1}

            def unavailable(url, timeout):
                checked.set()
                raise TimeoutError("unreachable")

            with (
                patch.object(run_wave, "run_trial", side_effect=launch),
                patch.object(run_wave, "remove_task_image"),
                patch.object(run_wave.receipts, "http_get_json", side_effect=unavailable) as probe,
                patch.object(run_wave.time, "sleep") as backoff,
                self.assertRaisesRegex(RuntimeError, "model endpoint unavailable"),
            ):
                run_wave.run(root, concurrency=2)
            self.assertEqual(probe.call_args_list, [call("http://127.0.0.1:1234/v1/models", timeout=5)] * 4)
            self.assertEqual(backoff.call_args_list, [call(1), call(2), call(4)])
            self.assertEqual(recorded_tasks(root), ["first", "second"])
            self.assertFalse((root / "results.json").exists())

    def test_serial_wave_continues_when_original_model_returns(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage_wave(root, {"first": "a", "last": "b"})
            (root / "receipt.json").write_text(
                '{"base_url":"http://127.0.0.1:1234", "resolved_model":"original"}'
            )

            def failed(run, index, total, entry, *args, **kwargs):
                return {**entry, "status": "infra_error", "reward": None}

            with (
                patch.object(run_wave, "run_trial", side_effect=failed),
                patch.object(run_wave, "prefetch_task_image"),
                patch.object(run_wave, "remove_task_image"),
                patch.object(run_wave.receipts, "http_get_json", side_effect=[
                    {"data": [{"id": "other"}]}, {"data": [{"id": "original"}]},
                ]) as probe,
                patch.object(run_wave.time, "sleep"),
            ):
                self.assertEqual(run_wave.run(root), 2)
            self.assertEqual(probe.call_count, 2)
            self.assertTrue((root / "results.json").exists())

    def test_replay_memory_budget(self):
        limits = [4096] * 5 + [8192]
        for available, expected in ((None, 1), (0, 1), (16383, 1), (16384, 2),
                                    (20480, 3), (24576, 4), (65536, 4)):
            with self.subTest(available=available):
                self.assertEqual(run_wave.replay_concurrency(limits, available), expected)
        self.assertEqual(run_wave.replay_concurrency([4096, 4096], 65536), 2)
        self.assertEqual(run_wave.replay_concurrency([4096, None], 65536), 1)

    def test_only_local_inference_delays_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / "model"
            model.mkdir()
            receipt = model / "receipt.json"
            receipt.write_text('{"base_url":"http://127.0.0.1:1234/v1"}')
            replay = Path(directory) / "replay"
            # Exercise the real lock without blocking the test process.
            lock = fcntl.flock
            with patch.object(fcntl, "flock", lambda f, op: lock(f, op | fcntl.LOCK_NB)):
                with run_wave.wave_gate(model, replay=None):
                    with self.assertRaises(BlockingIOError), run_wave.wave_gate(replay, config.REPLAY_DEFAULTS):
                        self.fail("replay started during local inference")
                    with run_wave.wave_gate(replay, {"wait_for_local_inference": False}):
                        pass
                receipt.write_text('{"base_url":"http://192.0.2.1:1234/v1"}')
                with run_wave.wave_gate(model, replay=None), run_wave.wave_gate(replay, config.REPLAY_DEFAULTS):
                    pass

    def test_replay_cli_sizes_pending_trials_with_overrides(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "replay"
            root.mkdir()
            stage_wave(root, {name: f"registry/suite:{name}" for name in ("a", "b", "c", "old")})
            (root / "run.json").write_text('{"agent":"recovery_agents:ExactReplayAgent"}')
            write_result(root / "jobs/old/t1", "old")
            for task in ("a", "b", "c"):
                with (root / "tasks" / task / "task.toml").open("a") as spec:
                    spec.write("memory_mb = 4096\n")
            commands = root / "run_commands.sh"
            commands.write_text(commands.read_text().replace("\n", " --override-memory-mb 8192\n", 1))

            def launch(run, index, total, entry, *args, **kwargs):
                return {**entry, "status": "scored", "reward": 1}

            system = root / "system.json"
            system.write_text('{"max_workers":3,"reserve_mib":4096}')
            (root / "agent-evals").mkdir()
            (root / "agent-evals/replay.json").write_text('{"reserve_mib":8192}')
            with (
                patch.object(config, "SYSTEM_REPLAY_CONFIG", system),
                patch.dict(os.environ, XDG_CONFIG_HOME=str(root)),
                patch.object(run_wave, "available_memory_mib", return_value=20480),
                patch.object(run_wave, "remove_task_image"),
                patch.object(run_wave, "run_trial", side_effect=launch),
            ):
                self.assertEqual(run_wave.main([str(root), "--no-telegram"]), 0)
            wave = json.loads((root / "wave.json").read_text())
            self.assertEqual(wave["concurrency"], 2)
            self.assertEqual(wave["replay"]["max_workers"], 3)
            self.assertEqual(wave["available_memory_mib"], 20480)
            self.assertEqual(run_wave.replay_concurrency([4096] * 5, 65536, wave["replay"]), 3)

    def test_invalid_replay_config(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "system.json"
            for values in ({"max_workers": 5}, {"reserve_mib": -1}, {"max_workers": True},
                           {"wait_for_local_inference": "false"}, {"workers": 2}):
                path.write_text(json.dumps(values))
                with self.subTest(values=values), patch.object(config, "SYSTEM_REPLAY_CONFIG", path):
                    with self.assertRaises(config.ConfigError):
                        config.replay_settings()

    def test_launchers_start_one_observer_by_default_after_reserving_journal(self):
        def start(run):
            self.assertTrue((run / "attempts.jsonl").is_file())
            self.assertFalse((run / "results.json").exists())

        self.observer.side_effect = start
        for launcher, muted in (("cli", False), ("cli", True), ("python", False), ("python", True)):
            with self.subTest(launcher=launcher, muted=muted), tempfile.TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                stage_wave(root, {"old": "registry/suite:old"})
                write_result(root / "jobs/old/t1", "old")
                self.observer.reset_mock()
                if launcher == "cli":
                    args = ["--no-telegram"] if muted else []
                    self.assertEqual(run_wave.main([str(root), *args]), 0)
                else:
                    kwargs = {"telegram": False} if muted else {}
                    self.assertEqual(run_wave.run(root, **kwargs), 0)
                if muted:
                    self.observer.assert_not_called()
                else:
                    self.observer.assert_called_once_with(root)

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
                        return subprocess.CompletedProcess(argv, int(image.endswith(":third")))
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
                ("inspect", "registry/suite:first"),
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

    def test_parallel_workers_serialize_distinct_image_pulls(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage_wave(root, {"first": "a", "second": "b"})
            workers = Barrier(2, timeout=5)
            pulling = Event()

            @contextmanager
            def prefetch(image, registry):
                self.assertFalse(pulling.is_set())
                pulling.set()
                yield
                # Give the other worker a chance to enter before this pull finishes.
                time.sleep(0.02)
                pulling.clear()

            def launch(run, index, total, entry, command, output, prepare, **kwargs):
                workers.wait()
                prepare()
                workers.wait()
                return {**entry, "status": "scored", "reward": 1}

            with (
                patch.object(run_wave, "run_trial", side_effect=launch),
                patch.object(run_wave, "prefetch_task_image", side_effect=prefetch) as pulls,
                patch.object(run_wave, "remove_task_image"),
            ):
                self.assertEqual(run_wave.run(root, concurrency=2), 0)
            self.assertEqual(pulls.call_count, 2)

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

    def test_prefetch_child_holds_shared_lock_only_until_pull_exits(self):
        root = run_wave.DOCKER_LOCK.parent
        gate = root / "gate"
        os.mkfifo(gate)
        writer = os.open(gate, os.O_RDWR)
        self.addCleanup(os.close, writer)
        docker = root / "docker"
        docker.write_text('#!/bin/sh\n[ "$2" = pull ] || exit 1\nread ok < "$GATE"\n')
        docker.chmod(0o755)
        with patch.dict(os.environ, PATH=f"{root}:{os.environ['PATH']}", GATE=str(gate)):
            with run_wave.prefetch_task_image("image"):
                with run_wave.DOCKER_LOCK.open() as other:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                os.write(writer, b"done\n")
            with run_wave.DOCKER_LOCK.open() as other:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)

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
