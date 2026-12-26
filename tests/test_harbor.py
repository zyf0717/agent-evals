import json
import shlex
import tempfile
import unittest
from pathlib import Path

import _bootstrap
from benchlib import harbor


def model_cfg(**over):
    cfg = {
        "base_url": "http://192.0.2.1:1234/v1",
        "resolved_model": "halogen-qwen3.8-flash-next",
        "sampling": {"reasoning_effort": "xhigh", "temperature": 1.0},
    }
    cfg.update(over)
    return cfg


def bench_cfg(**over):
    cfg = {
        "protocol": {
            "trials": 3,
            "agent_version": "2.4.6",
            "tasks_root": "/workspace/SWE-bench_Pro-os/v2/tasks",
            "allow_agent_host": "192.0.2.1",
            "agent_timeout_multiplier": 2.5,
            "env_file": "/workspace/repos/agent-evals/runs/R1/mini-swe.env",
        }
    }
    cfg.update(over)
    return cfg


ENTRY = {
    "task_id": "instance_NodeBB__X-1",
    "trial": 1,
    "seed": "R1:instance_NodeBB__X-1:t1",
    "output_dir": "instance_NodeBB__X-1/t1",
}
JOBS_ROOT = "runs/R1/jobs"


class TestBuildRunCommand(unittest.TestCase):
    def setUp(self):
        self.argv = harbor.build_run_command(ENTRY, model_cfg(), bench_cfg(), JOBS_ROOT)

    def test_core_flags(self):
        a = self.argv
        scripts = _bootstrap.ROOT / "scripts"
        self.assertEqual(a[:4], ["env", f"PYTHONPATH={scripts}", "harbor", "run"])
        self.assertEqual(a[a.index("-p") + 1],
                         "/workspace/SWE-bench_Pro-os/v2/tasks/instance_NodeBB__X-1")
        self.assertEqual(a[a.index("-e") + 1], "docker")
        self.assertEqual(a[a.index("-a") + 1], "recovery_agents:PatchCapturingMiniSweAgent")
        self.assertEqual(a[a.index("-m") + 1], "openai/halogen-qwen3.8-flash-next")
        self.assertEqual(a[a.index("--effort") + 1], "xhigh")
        self.assertEqual(a[a.index("--agent-timeout-multiplier") + 1], "2.5")
        self.assertEqual(a[a.index("--jobs-dir") + 1], f"{JOBS_ROOT}/instance_NodeBB__X-1/t1")
        self.assertEqual(a[a.index("--env-file") + 1],
                         "/workspace/repos/agent-evals/runs/R1/mini-swe.env")
        self.assertEqual(a[a.index("--allow-agent-host") + 1], "192.0.2.1")

    def test_agent_kwargs(self):
        aws = [self.argv[i + 1] for i, v in enumerate(self.argv) if v == "--ak"]
        self.assertIn("base_url=http://192.0.2.1:1234/v1", aws)
        self.assertIn("version=2.4.6", aws)
        self.assertIn("reasoning_effort=xhigh", aws)
        self.assertIn("cost_limit=0", aws)

    def test_docker_with_compose_overlay_keeps_agent_allowlist(self):
        cfg = bench_cfg()
        cfg["protocol"]["extra_docker_compose"] = "runs/relay.json"
        argv = harbor.build_run_command(ENTRY, model_cfg(), cfg, JOBS_ROOT)
        self.assertEqual(argv[argv.index("-e") + 1], "docker")
        self.assertEqual(argv[argv.index("--extra-docker-compose") + 1], "runs/relay.json")
        self.assertEqual(argv[argv.index("--allow-agent-host") + 1], "192.0.2.1")

    def test_invalid_bundle_never_falls_back_to_an_online_install(self):
        cfg = bench_cfg()
        protocol = cfg["protocol"]
        protocol["uv_constraint"] = {"host_path": "/pin", "container_path": "/etc/pin"}
        online = harbor.build_run_command(ENTRY, model_cfg(), cfg, JOBS_ROOT)
        self.assertIn("UV_CONSTRAINT=/etc/pin", online)
        self.assertNotIn("skip_install=true", online)
        with tempfile.TemporaryDirectory() as directory:
            protocol["mini_swe_bundle"] = directory
            with self.assertRaisesRegex(harbor.BuilderError, "incomplete"):
                harbor.build_run_command(ENTRY, model_cfg(), cfg, JOBS_ROOT)
            protocol["agent"] = "codex"
            codex = harbor.build_run_command(ENTRY, model_cfg(), cfg, JOBS_ROOT)
            self.assertNotIn("--mounts", codex)
            self.assertNotIn("skip_install=true", codex)

    def test_memory_override_applies_to_the_configured_task_only(self):
        cfg = bench_cfg()
        cfg["protocol"]["task_memory_mb"] = {ENTRY["task_id"]: 8192}
        argv = harbor.build_run_command(ENTRY, model_cfg(), cfg, JOBS_ROOT)
        self.assertEqual(argv[argv.index("--override-memory-mb") + 1], "8192")

        other = dict(ENTRY, task_id="instance_NodeBB__X-2", output_dir="instance_NodeBB__X-2/t1")
        argv = harbor.build_run_command(other, model_cfg(), cfg, JOBS_ROOT)
        self.assertNotIn("--override-memory-mb", argv)

    def test_element_defaults_to_eight_gib_and_accepts_an_explicit_override(self):
        task = "instance_element-hq__element-web-66d0b318bc6fee0d17b54c1781d6ab5d5d323135-vnan"
        entry = dict(ENTRY, task_id=task, output_dir=f"{task}/t1")
        cfg = bench_cfg()
        default = harbor.build_run_command(entry, model_cfg(), cfg, JOBS_ROOT)
        self.assertEqual(default[default.index("--override-memory-mb") + 1], "8192")

        cfg["protocol"]["task_memory_mb"] = {task: 12288}
        explicit = harbor.build_run_command(entry, model_cfg(), cfg, JOBS_ROOT)
        self.assertEqual(explicit.count("--override-memory-mb"), 1)
        self.assertEqual(explicit[explicit.index("--override-memory-mb") + 1], "12288")

    def test_effort_from_model_config(self):
        argv = harbor.build_run_command(
            ENTRY, model_cfg(sampling={"reasoning_effort": "low"}), bench_cfg(), JOBS_ROOT)
        self.assertEqual(argv[argv.index("--effort") + 1], "low")

    def test_mini_swe_sampling_survives_shell_and_litellm_config(self):
        sampling = dict(reasoning_effort="high", temperature=0.7, top_p=0.9, presence_penalty=0,
                        max_tokens=4096, top_k=20, min_p=0, repetition_penalty=1.1, preserve_thinking=False)
        argv = harbor.build_run_command(ENTRY, model_cfg(sampling=sampling), bench_cfg(), JOBS_ROOT)
        parsed = shlex.split(harbor.command_string(argv))
        self.assertEqual(parsed[parsed.index("--api-format") + 1], "openai_chat_completions")
        self.assertIn("max_tokens=4096", parsed)
        config, = [json.loads(arg.removeprefix("config=")) for arg in parsed if arg.startswith("config=")]
        self.assertEqual(config["model"]["model_kwargs"], {
            "temperature": 0.7, "top_p": 0.9, "presence_penalty": 0,
            "extra_body": {"top_k": 20, "min_p": 0, "repetition_penalty": 1.1,
                           "chat_template_kwargs": {"preserve_thinking": False}},
        })

    def test_crucible_telemetry_groups_by_trial(self):
        bench = bench_cfg()
        bench["protocol"]["crucible_telemetry"] = True
        argv = harbor.build_run_command(ENTRY, model_cfg(), bench, JOBS_ROOT)
        config, = [json.loads(arg[7:]) for arg in shlex.split(harbor.command_string(argv)) if arg.startswith("config=")]
        header = config["model"]["model_kwargs"]["extra_headers"]["X-Client-Request-Id"]
        self.assertEqual(header, harbor.crucible_trial_id(ENTRY))
        self.assertNotEqual(header, harbor.crucible_trial_id(ENTRY | {"seed": "other"}))

    def test_missing_effort_refused(self):
        with self.assertRaises(harbor.BuilderError):
            harbor.build_run_command(ENTRY, model_cfg(sampling={}), bench_cfg(), JOBS_ROOT)

    def test_unresolved_model_refused(self):
        with self.assertRaises(harbor.BuilderError):
            harbor.build_run_command(
                ENTRY, model_cfg(resolved_model="auto"), bench_cfg(), JOBS_ROOT)

    def test_missing_env_file_refused(self):
        cfg = bench_cfg()
        del cfg["protocol"]["env_file"]
        with self.assertRaises(harbor.BuilderError):
            harbor.build_run_command(ENTRY, model_cfg(), cfg, JOBS_ROOT)

    def test_unsafe_jobs_root_refused(self):
        with self.assertRaises(harbor.BuilderError):
            harbor.build_run_command(ENTRY, model_cfg(), bench_cfg(), "runs/R 1/jobs")

    def test_no_whitespace_tokens(self):
        for tok in self.argv:
            self.assertNotIn(" ", tok, f"shell-unsafe token: {tok!r}")

    def test_shell_unsafe_task_id_refused(self):
        bad = dict(ENTRY, task_id="instance/x;rm -rf")
        with self.assertRaises(harbor.BuilderError):
            harbor.build_run_command(bad, model_cfg(), bench_cfg(), JOBS_ROOT)


class TestParseTrialResult(unittest.TestCase):
    def _res(self, obj):
        d = tempfile.mkdtemp()
        p = Path(d) / "result.json"
        p.write_text(json.dumps(obj))
        return p

    def test_resolved(self):
        r = harbor.parse_trial_result(
            self._res({"verifier_result": {"rewards": {"reward": 1.0}}})
        )
        self.assertEqual(r["reward"], 1.0)
        self.assertIsNone(r["exception"])

    def test_unresolved(self):
        r = harbor.parse_trial_result(
            self._res({"verifier_result": {"rewards": {"reward": 0.0}}})
        )
        self.assertEqual(r["reward"], 0.0)

    def test_infra_exception(self):
        r = harbor.parse_trial_result(
            self._res({"verifier_result": None,
                       "exception_info": {"exception_type": "EnvironmentStartTimeoutError"}})
        )
        self.assertIsNone(r["reward"])
        self.assertEqual(r["exception"], "EnvironmentStartTimeoutError")

    def test_missing_rewards_key(self):
        r = harbor.parse_trial_result(self._res({"verifier_result": {"rewards": {}}}))
        self.assertIsNone(r["reward"])


class TestFindAndHarvest(unittest.TestCase):
    def test_failure_kind_preserves_harbor_exception_and_reward_rules(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "result.json"
            for name, message, expected in [
                ("AgentAuthenticationError", "OpenAIException - Connection error.", "endpoint"),
                ("RuntimeError", "container qwen-relay-1 is unhealthy", "relay"),
                ("FileNotFoundError", "no such file: model.patch", "missing_patch"),
                ("VerifierTimeoutError", "", "verifier"),
                ("NonZeroAgentExitCodeError", "", "agent"),
            ]:
                with self.subTest(name=name):
                    path.write_text(json.dumps({
                        "task_name": "task", "verifier_result": {"rewards": {"reward": 1}},
                        "exception_info": {"exception_type": name, "exception_message": message},
                    }))
                    row = harbor.trial_outcome(path.parent)
                    self.assertEqual((row["exception"], row["failure_kind"]), (name, expected))
                    self.assertIsNone(harbor.recorded_reward(row))
                    self.assertNotIn("pre_agent", row)

    def test_compiler_crash_requires_toolchain_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "result.json").write_text('{"task_name":"task","verifier_result":{"rewards":{"reward":0}}}')
            (root / "verifier").mkdir()
            log = root / "verifier/run-script-stderr.txt"
            for text, crash in [
                ("fatal error: unexpected signal\ngithub.com/evanw/esbuild/internal/js_printer.print()", True),
                ("main.go:34: internal compiler error: unexpected fault", True),
                ("main.go:34: undefined: Foo\nFAIL pkg [build failed]", False),
                ("panic: runtime error: index out of range\npkg.TestScanner()", False),
            ]:
                with self.subTest(text=text):
                    log.write_text(text)
                    row = harbor.trial_outcome(root, returncode=0)
                    self.assertEqual(row.get("failure_kind"), "compiler_crash" if crash else None)
                    self.assertEqual(harbor.recorded_reward(row), None if crash else 0)

    def test_deepswe_metrics_do_not_override_binary_reward(self):
        task = "aiomonitor-task-snapshots-diff"
        metrics = {"f2p_passed": 0, "f2p_total": 53, "p2p_passed": 8, "p2p_total": 8,
                   "f2p": 0.0, "p2p": 1.0, "partial": 8 / 61}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "result.json"
            for reward, expected in [(0, 0), (-1, None)]:
                path.write_text(json.dumps({
                    "task_name": f"datacurve/{task}",
                    "verifier_result": {"rewards": {"reward": reward, **metrics}},
                }))
                row = harbor.trial_outcome(path.parent)
                self.assertEqual(row["verifier_metrics"], metrics)
                self.assertEqual(harbor.recorded_reward(row), expected)

    def _mk(self, jobs_root, entry, reward=1.0, sub=("job-x", "trial-y")):
        p = Path(jobs_root) / entry["output_dir"] / sub[0] / sub[1]
        p.mkdir(parents=True, exist_ok=True)
        (p / "result.json").write_text(json.dumps({
            "task_name": f"swebench-pro/{entry['task_id']}",
            "verifier_result": {"rewards": {"reward": reward}},
        }))

    def test_find_single(self):
        root = tempfile.mkdtemp()
        self._mk(root, ENTRY, 1.0)
        found = harbor.find_result(Path(root) / ENTRY["output_dir"])
        self.assertIsNotNone(found)

    def test_find_zero_and_multiple(self):
        root = tempfile.mkdtemp()
        d = Path(root) / ENTRY["output_dir"]
        d.mkdir(parents=True)
        self.assertIsNone(harbor.find_result(d))
        self._mk(root, ENTRY)
        self._mk(root, ENTRY, sub=("job-x", "trial-dup"))
        with self.assertRaises(harbor.ResultAmbiguousError):
            harbor.find_result(d)

    def test_ignores_job_level_result(self):
        # harbor writes a job-level result.json (no task_name) beside trial dirs
        root = tempfile.mkdtemp()
        job = Path(root) / ENTRY["output_dir"] / "job-x"
        job.mkdir(parents=True)
        (job / "result.json").write_text(json.dumps({"id": "job", "stats": {}}))
        self.assertIsNone(harbor.find_result(Path(root) / ENTRY["output_dir"]))
        self._mk(root, ENTRY, 1.0)
        found = harbor.find_result(Path(root) / ENTRY["output_dir"])
        self.assertIsNotNone(found)  # exactly the trial-level one

    def test_harvest_coverage(self):
        root = tempfile.mkdtemp()
        e1, e2 = dict(ENTRY), dict(ENTRY, trial=2,
                                   output_dir="instance_NodeBB__X-1/t2")
        self._mk(root, e1, 1.0)
        out = harbor.harvest(root, [e1, e2])
        self.assertEqual(out["n_entries"], 2)
        self.assertEqual(out["n_found"], 1)
        self.assertEqual(out["missing"], ["instance_NodeBB__X-1:t2"])
        self.assertEqual(out["results"][0]["reward"], 1.0)

    def test_harvest_requires_a_matching_review_for_an_exception_reward(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            jobs = root / "jobs"
            self._mk(jobs, ENTRY, 0)
            path = harbor.find_result(jobs / ENTRY["output_dir"])
            data = json.loads(path.read_text())
            data["exception_info"] = {"exception_type": "NonZeroAgentExitCodeError"}
            path.write_text(json.dumps(data))
            reviews = root / "reviewed-verdicts.json"
            for reviewed, expected in ((1, None), (0, 0)):
                with self.subTest(reviewed=reviewed):
                    reviews.write_text(json.dumps([{**ENTRY, "reward": reviewed}]))
                    result, = harbor.harvest(jobs, [ENTRY])["results"]
                    self.assertEqual(result["reward"], expected)
                    self.assertEqual(result["exception"], "NonZeroAgentExitCodeError")

    def test_review_cannot_rescue_other_exceptions_or_invalid_rewards(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for exception, reward in (("VerifierTimeoutError", 1), (None, True), (None, 0.5)):
                with self.subTest(exception=exception, reward=reward):
                    (root / "result.json").write_text(json.dumps({
                        "task_name": "task", "exception_info": {"exception_type": exception},
                        "verifier_result": {"rewards": {"reward": reward}},
                    }))
                    row = harbor.trial_outcome(root, reviewed_reward=reward)
                    self.assertEqual((row["status"], row["reward"]), ("infra_error", None))


class TestScorecard(unittest.TestCase):
    def test_counts(self):
        trials = [
            {"task_id": "a", "trial": 1, "reward": 1.0, "exception": None},
            {"task_id": "a", "trial": 2, "reward": 0.0, "exception": None},
            {"task_id": "a", "trial": 3, "reward": None, "exception": "Boom"},
            {"task_id": "b", "trial": 1, "reward": 1.0, "exception": None},
        ]
        sc = harbor.scorecard(trials)
        self.assertEqual(sc["n_trials"], 4)
        self.assertEqual(sc["n_scored"], 3)
        self.assertEqual(sc["n_infra_errors"], 1)
        self.assertEqual(sc["resolved_trials"], 2)
        self.assertAlmostEqual(sc["resolved_rate_scored"], 2 / 3)
        # strict: all trials scored AND all resolved -> only b (a has trial 2=0 and an infra error)
        self.assertEqual(sc["tasks_all_trials_resolved"], ["b"])

    def test_task_level_all_resolved(self):
        trials = [
            {"task_id": "a", "trial": 1, "reward": 1.0, "exception": None},
            {"task_id": "a", "trial": 2, "reward": 1.0, "exception": None},
            {"task_id": "b", "trial": 1, "reward": 0.0, "exception": None},
            {"task_id": "c", "trial": 1, "reward": 1.0, "exception": None},
            {"task_id": "c", "trial": 2, "reward": None, "exception": "X"},
        ]
        sc = harbor.scorecard(trials)
        self.assertEqual(sc["tasks_all_trials_resolved"], ["a"])
        self.assertEqual(sc["tasks_any_trial_resolved"], ["a", "c"])  # pass@k per task


class TestUVConstraint(unittest.TestCase):
    UC = {"host_path": "/workspace/pins/litellm.txt",
          "container_path": "/etc/uv-constraints.txt"}

    def _cfg(self, uc):
        proto = dict(bench_cfg()["protocol"])
        proto["uv_constraint"] = uc
        return bench_cfg(protocol=proto)

    def test_mount_and_env_flags(self):
        argv = harbor.build_run_command(ENTRY, model_cfg(), self._cfg(self.UC),
                                        JOBS_ROOT)
        mount = json.loads(argv[argv.index("--mounts") + 1])
        self.assertEqual(mount[0]["type"], "bind")
        self.assertEqual(mount[0]["source"], self.UC["host_path"])
        self.assertEqual(mount[0]["target"], self.UC["container_path"])
        self.assertIs(mount[0]["read_only"], True)
        self.assertIn(f"UV_CONSTRAINT={self.UC['container_path']}", argv)

    def test_absent_by_default(self):
        self.assertNotIn("--mounts",
                         harbor.build_run_command(ENTRY, model_cfg(),
                                                  bench_cfg(), JOBS_ROOT))

    def test_partial_constraint_refused(self):
        with self.assertRaises(harbor.BuilderError):
            harbor.build_run_command(ENTRY, model_cfg(),
                                     self._cfg({"host_path": "/x"}), JOBS_ROOT)

    def test_command_string_shell_roundtrip(self):
        # The rendered line must survive bash word/brace splitting unchanged.
        argv = harbor.build_run_command(ENTRY, model_cfg(), self._cfg(self.UC),
                                        JOBS_ROOT)
        self.assertEqual(shlex.split(harbor.command_string(argv)), argv)

    def test_plain_command_string_unchanged(self):
        # Tokens safe for bash stay verbatim (byte-stable rendered scripts).
        model = model_cfg(sampling={"reasoning_effort": "high"})
        argv = harbor.build_run_command(ENTRY, model, bench_cfg(), JOBS_ROOT)
        self.assertEqual(harbor.command_string(argv), " ".join(argv))


if __name__ == "__main__":
    unittest.main()
