from contextlib import nullcontext
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import _bootstrap  # noqa: F401

from benchlib import harbor, manifest, model_relay, receipts
from scripts import retry_infra


class InfraRetryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.source = root / "source"
        self.source.mkdir()
        self.output = root / "recovery"
        self.entries = manifest.build_manifest(["first", "second"], 1, "source")
        manifest.write_manifest(self.entries, self.source / "manifest.jsonl")
        self.receipt = {"resolved_model": "local", "sampling_fingerprint": "original"}
        receipts.write_receipt(self.receipt, self.source / "receipt.json")
        self.commands = [
            ["harbor", "run", "-p", f"/tasks/{e['task_id']}", "-e", "docker",
             "--jobs-dir", str(self.source / "jobs" / e["output_dir"]),
             "--allow-agent-host", "127.0.0.1", "--mounts", '[{"type":"bind"}]']
            for e in self.entries
        ]
        (self.source / "run_commands.sh").write_text(
            "\n".join(map(harbor.command_string, self.commands))
        )

    def write_result(self, run, trial, **overrides):
        path = run / "jobs" / trial / "job" / "trial" / "result.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        result = {
            "task_name": trial.split("/")[0], "finished_at": "2026-12-06T09:02:00Z",
            "exception_info": {"exception_type": "RuntimeError"}, "agent_execution": None,
            "agent_result": None, "verifier": None, "verifier_result": None,
        }
        path.write_text(json.dumps(result | overrides))

    def test_prepare_preserves_identity_and_changes_only_output(self):
        self.write_result(self.source, "first/t1")
        log = self.source / "second.log"
        log.write_text("Harbor exited during its egress capability probe")
        retry_infra.prepare(self.source, self.output, ["first/t1"], {"second/t1": log})
        plan = json.loads((self.output / "plan.json").read_text())
        self.assertEqual(manifest.read_manifest(self.output / "manifest.jsonl"), self.entries)
        self.assertEqual(plan["trials"][1]["evidence"], str(log))
        for entry, original, row in zip(self.entries, self.commands, plan["trials"], strict=True):
            expected = original.copy()
            expected[expected.index("--jobs-dir") + 1] = str(
                self.output / "jobs" / entry["output_dir"]
            )
            self.assertEqual(row["argv"], expected)
        self.assertFalse((self.output / "jobs").exists())

    def test_prepare_and_run_with_model_relay(self):
        self.write_result(self.source, "first/t1")
        base_url = "http://model.example:1234/v1"
        original = self.receipt | {"base_url": base_url}
        receipts.write_receipt(original, self.source / "receipt.json")
        command = ["env", "PYTHONPATH=/tasks/v2/tooling", *self.commands[0],
                   "-a", "locked_codex:LockedCodex", "--ak", f"base_url={base_url}",
                   "--extra-docker-compose", "base.json"]
        command[command.index("--allow-agent-host") + 1] = "model.example"
        (self.source / "run_commands.sh").write_text(harbor.command_string(command) + "\n")

        retry_infra.prepare(self.source, self.output, ["first/t1"], {}, relay_image="python:local")
        settings = json.loads((self.output / "plan.json").read_text())
        self.assertEqual(settings["relay_image"], "python:local")
        self.assertEqual(json.loads((self.output / "original-receipt.json").read_text()), original)
        overlay = self.output / "model-compose.json"
        command[command.index("--jobs-dir") + 1] = str(self.output / "jobs/first/t1")
        command[command.index(f"base_url={base_url}")] = f"base_url={model_relay.BASE_URL}"
        command[command.index("--allow-agent-host") + 1] = model_relay.LOOPBACK
        self.assertEqual(settings["trials"][0]["argv"], command + ["--extra-docker-compose", str(overlay)])
        socket = self.output / "relay.sock"
        with patch.object(model_relay, "listen", return_value=nullcontext(socket)) as listen, \
             patch.object(retry_infra, "run_trials", return_value=0):
            self.assertEqual(retry_infra.run(self.output, settings["trials"], original,
                                            relay_image=settings["relay_image"]), 0)
        listen.assert_called_once_with(base_url)
        services = json.loads(overlay.read_text())["services"]
        self.assertEqual(services["main"], {"depends_on": {"halogen-relay": {"condition": "service_healthy"}}})
        self.assertEqual(services["halogen-relay"]["volumes"][-1]["source"], str(socket))

    def test_rejects_unconfirmed_missing_started_and_graded_results(self):
        log = self.source / "first.log"
        log.touch()
        with self.assertRaisesRegex(ValueError, "review the failure log"):
            retry_infra.prepare(self.source, self.output, ["first/t1"], {})
        patch_path = self.source / "jobs/second/t1/job/trial/agent/model.patch"
        patch_path.parent.mkdir(parents=True)
        patch_path.touch()
        with self.assertRaisesRegex(ValueError, "output already exists"):
            retry_infra.prepare(self.source, self.output, [], {"second/t1": log})
        for phase in ({"agent_execution": {"started_at": "recorded"}},
                      {"verifier_result": {"rewards": {"reward": 0}}}):
            with self.subTest(phase=phase):
                self.write_result(self.source, "first/t1", **phase)
                with self.assertRaisesRegex(ValueError, "does not establish a pre-agent failure"):
                    retry_infra.prepare(self.source, self.output, [], {"first/t1": log})
        self.assertFalse(self.output.exists())

    def test_prepares_a_docker_command_from_a_legacy_source(self):
        self.write_result(self.source, "first/t1")
        argv = self.commands[0]
        argv[argv.index("-e") + 1] = "podman"
        (self.source / "run_commands.sh").write_text(
            "\n".join(map(harbor.command_string, self.commands))
        )
        retry_infra.prepare(self.source, self.output, ["first/t1"], {})
        command = json.loads((self.output / "plan.json").read_text())["trials"][0]["argv"]
        self.assertEqual(command[command.index("-e") + 1], "docker")

    def test_failed_retry_does_not_stop_next_trial(self):
        self.output.mkdir()
        plan = [{"entry": e, "argv": argv.copy()} for e, argv in zip(self.entries, self.commands)]
        legacy = plan[0]["argv"]
        legacy[legacy.index("-e") + 1] = "podman"

        def launch(argv, **kwargs):
            self.assertEqual(argv[argv.index("-e") + 1], "docker")
            if argv[-len(self.commands[0]):] == self.commands[0]:
                return subprocess.CompletedProcess(argv, 1)
            self.write_result(self.output, "second/t1", exception_info=None,
                              verifier_result={"rewards": {"reward": 1}})
            return subprocess.CompletedProcess(argv, 0)

        with (
            patch("scripts.retry_infra.subprocess.run", side_effect=launch) as process,
            patch.object(retry_infra.notify_telegram, "start_observer") as observer,
        ):
            self.assertEqual(retry_infra.run(self.output, plan, self.receipt), 2)
            self.assertEqual(process.call_count, 2)
            observer.assert_called_once_with(self.output)
        results = json.loads((self.output / "results.json").read_text())
        self.assertEqual([r["reward"] for r in results["trials"]], [None, 1])
        self.assertEqual(results["summary"]["n_infra_errors"], 1)
        self.assertEqual(results["summary"]["resolved_trials"], 1)
        self.assertEqual(len((self.output / "attempts.jsonl").read_text().splitlines()), 2)
        with self.assertRaises(FileExistsError):
            retry_infra.run(self.output, plan, self.receipt)

    def test_python_retry_can_disable_telegram(self):
        self.output.mkdir()
        with patch.object(retry_infra.notify_telegram, "start_observer") as observer:
            self.assertEqual(retry_infra.run(self.output, [], self.receipt, telegram=False), 0)
        observer.assert_not_called()

    def test_cli_observer_launch_failure_only_warns(self):
        self.output.mkdir()
        (self.output / "plan.json").write_text('{"trials": []}')
        settings = self.output / "settings.json"
        settings.write_text('{"chat_id": 123}')
        with (
            patch.dict(os.environ, TELEGRAM_SETTINGS=str(settings), TELEGRAM_BOT_TOKEN="private-token"),
            patch.object(retry_infra, "preflight", return_value=self.receipt),
            patch.object(subprocess, "Popen", side_effect=OSError("private-token")),
            patch("sys.stderr", new_callable=StringIO) as warnings,
        ):
            self.assertEqual(retry_infra.main(["run", "--run-dir", str(self.output)]), 0)
        self.assertIn("Warning: could not start Telegram observer", warnings.getvalue())
        self.assertNotIn("private-token", warnings.getvalue())

    def test_preflight_refuses_original_model_when_it_is_no_longer_served(self):
        self.output.mkdir()
        original = self.receipt | {"base_url": "http://example/v1", "sampling": {}}
        receipts.write_receipt(original, self.output / "original-receipt.json")
        with patch("benchlib.receipts.build_receipt",
                   return_value=original | {"served_models": ["different"]}):
            with self.assertRaisesRegex(ValueError, "configured model is not served"):
                retry_infra.preflight(self.output)
