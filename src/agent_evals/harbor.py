"""Harbor orchestration: command building and result harvesting.

Run pinned Harbor tasks against a local endpoint. The wave score uses the
task's binary verifier reward.
Pure stdlib; nothing here executes anything.
"""

from collections import Counter
import hashlib
import json
import re
import shlex
from pathlib import Path

from .config import DEFAULT_AGENT, harbor_version


PACKAGE_DIR = Path(__file__).resolve().parent
CHECKOUT_SCRIPTS = PACKAGE_DIR.parent.parent / "scripts"
AGENT_PATH = CHECKOUT_SCRIPTS if (CHECKOUT_SCRIPTS / "recovery_agents.py").is_file() else PACKAGE_DIR
EXACT_REPLAY_AGENT = "recovery_agents:ExactReplayAgent"


class BuilderError(Exception):
    pass


class ResultAmbiguousError(Exception):
    pass


_SAFE_ID_CHARS = set(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"
)

# This Element task exhausted its upstream 4096 MiB limit.
DEFAULT_TASK_MEMORY_MB = {
    "instance_element-hq__element-web-66d0b318bc6fee0d17b54c1781d6ab5d5d323135-vnan": 8192,
}

MINI_SWE_ROOT = "/opt/mini-swe"


def versioned_harbor(version):
    if not version:
        return "harbor"
    return str(Path.home() / ".local/share/agent-evals" / f"harbor-{version}" / "bin/harbor")


def harbor_bin(protocol):
    if path := protocol.get("harbor_bin"):
        return str(Path(path).expanduser())
    return versioned_harbor(harbor_version(protocol))


def command_executable(command):
    return command[command.index("run") - 1]


def task_memory_mb(protocol, task_id):
    return protocol.get("task_memory_mb", {}).get(task_id, DEFAULT_TASK_MEMORY_MB.get(task_id))


def _safe_component(value, what):
    if not value or any(c not in _SAFE_ID_CHARS for c in value):
        raise BuilderError(f"unsafe {what} for shell composition: {value!r}")
    return value


def _safe_path(value, what):
    """Path made only of safe components ('/' allowed); rejects shell metachars."""
    parts = [p for p in str(value).split("/") if p]
    if not parts:
        raise BuilderError(f"empty {what} for shell composition: {value!r}")
    for part in parts:
        _safe_component(part, f"{what} component")
    return str(value)


def mini_swe_kwargs(sampling):
    """Pass non-OpenAI parameters through LiteLLM without drop_params filtering them."""
    kwargs = {k: sampling[k] for k in ("temperature", "top_p", "presence_penalty") if k in sampling}
    extra = {k: sampling[k] for k in ("top_k", "min_p", "repetition_penalty") if k in sampling}
    if "preserve_thinking" in sampling:
        extra["chat_template_kwargs"] = {"preserve_thinking": sampling["preserve_thinking"]}
    if extra:
        kwargs["extra_body"] = extra
    return kwargs


def mini_swe_setup(protocol):
    """Choose one read-only mount for the offline runtime or online constraints."""
    if "mini_swe_bundle" in protocol:
        source = protocol["mini_swe_bundle"]
        if not isinstance(source, str) or not Path(source).is_absolute():
            raise BuilderError("protocol.mini_swe_bundle must be an absolute directory")
        bundle = Path(source)
        lock = bundle / "requirements.txt"
        if not all((bundle / name).is_file() for name in (
            "requirements.txt", "setup.sh", "glibc/venv/bin/mini-swe-agent", "musl/venv/bin/mini-swe-agent",
        )):
            raise BuilderError(f"incomplete mini-swe-agent bundle: {source}")
        digest = hashlib.sha256(lock.read_bytes()).hexdigest()
        target = MINI_SWE_ROOT
        args = ["--ak", "skip_install=true", "--ae", f"MINI_SWE_LOCK_SHA256={digest}",
                "--ae", "LITELLM_LOCAL_MODEL_COST_MAP=True"]
    elif constraint := protocol.get("uv_constraint"):
        source = constraint.get("host_path")
        target = constraint.get("container_path")
        if not source or not target:
            raise BuilderError("protocol.uv_constraint requires host_path and container_path")
        source = str(Path(source).absolute())
        args = ["--ae", f"UV_CONSTRAINT={target}"]
    else:
        return []
    mount = {"type": "bind", "source": source, "target": target, "read_only": True}
    return ["--mounts", json.dumps([mount], separators=(",", ":")), *args]


def crucible_trial_id(entry):
    """Stable client ID for grouping Crucible journal events by trial."""
    return "trial-" + hashlib.sha256(entry["seed"].encode()).hexdigest()[:24]


def build_run_command(entry, model_cfg, bench_cfg, jobs_root):
    """argv list for one (task, trial). The single harbor command path — the
    render CLI is the only caller that stringifies (join; whitespace-checked).

    jobs_root: directory (repo-relative or absolute) under which this entry's
    per-trial jobs dir lives: {jobs_root}/{entry['output_dir']}.
    """
    protocol = bench_cfg["protocol"]
    effort = (model_cfg.get("sampling") or {}).get("reasoning_effort")
    if not effort:
        raise BuilderError("model config lacks sampling.reasoning_effort")
    model = model_cfg.get("resolved_model") or model_cfg.get("model")
    if not model or model == "auto":
        raise BuilderError(
            "model not resolved; pass the run receipt (--receipt) so the "
            "commands pin the exact served model id, not 'auto'")

    tasks_root = protocol.get("tasks_root")
    allow_host = protocol.get("allow_agent_host")
    env_file = protocol.get("env_file")
    for key, val in (("protocol.tasks_root", tasks_root),
                     ("protocol.allow_agent_host", allow_host),
                     ("protocol.env_file", env_file)):
        if not val:
            raise BuilderError(f"bench config missing {key}")

    agent = protocol.get("agent", DEFAULT_AGENT)
    if agent == "codex":
        if bench_cfg.get("dataset") == "LocalLLaMA/deepswe-mini":
            raise BuilderError("DeepSWE-mini lacks Scale's locked Codex tooling; use mini-swe-agent")
        tooling = Path(tasks_root).resolve().parent / "tooling"
        prefix = ["env", f"PYTHONPATH={PACKAGE_DIR.parent}:{tooling}"]
        agent_class = "agent_evals.codex_agent:ArchiveCodex"
        agent_args = [
            "--ak", f"config={tooling / 'configs' / 'codex_config.toml'}",
            "--api-key-name", "MSWEA_API_KEY",
        ]
    else:
        prefix = ["env", f"PYTHONPATH={AGENT_PATH}"]
        agent_class = "recovery_agents:PatchCapturingMiniSweAgent"
        agent_version = protocol.get("agent_version")
        if not agent_version:
            raise BuilderError("bench config missing protocol.agent_version")
        agent_args = [
            "--ak", f"version={agent_version}",
            "--ak", f"reasoning_effort={effort}",
            "--ak", "cost_limit=0",
        ]
        sampling = model_cfg["sampling"]
        if "max_tokens" in sampling:
            agent_args += ["--ak", f"max_tokens={sampling['max_tokens']}"]
        kwargs = mini_swe_kwargs(sampling)
        if protocol.get("crucible_telemetry"):
            kwargs["extra_headers"] = {"X-Client-Request-Id": crucible_trial_id(entry)}
        native_model = {"model_kwargs": kwargs} if kwargs else {}
        if agent_version.startswith("3."):
            window = model_cfg.get("context_window")
            if type(window) is not int or window <= 0:
                raise BuilderError("mini-swe-agent 3 needs a positive context_window in the model config "
                                   "or context/max_context in receipt health")
            native_model["context_window"] = window
        if native_model:
            # Harbor requires an explicit format to preserve base_url with a native config.
            config = json.dumps({"model": native_model}, separators=(",", ":"))
            agent_args += ["--api-format", "openai_chat_completions", "--ak", f"config={config}"]

    task_id = _safe_component(entry["task_id"], "task_id")
    # task.toml agent clocks (e.g. 3000s) are sized for uncontended runs;
    # scale by measured batch stretch so contention never manufactures kills
    agent_timeout_mult = protocol.get("agent_timeout_multiplier", 1.0)
    jobs_dir = _safe_path(
        f"{str(jobs_root).rstrip('/')}/{entry['output_dir']}", "jobs dir")
    argv = [
        *prefix,
        harbor_bin(protocol), "run",
        "-p", f"{tasks_root}/{task_id}",
        "-e", "docker",
        "-a", agent_class,
        "-m", f"openai/{model}",
        "--env-file", env_file,
        "--ak", f"base_url={model_cfg['base_url']}",
        *agent_args,
        "--effort", effort,
        "--agent-timeout-multiplier", str(agent_timeout_mult),
        "-n", "1",
        "--jobs-dir", jobs_dir,
        "--allow-agent-host", allow_host,
    ]
    memory_mb = task_memory_mb(protocol, task_id)
    if memory_mb is not None:
        argv += ["--override-memory-mb", str(memory_mb)]
    if compose := protocol.get("extra_docker_compose"):
        argv += ["--extra-docker-compose", compose]
    if agent == DEFAULT_AGENT:
        argv += mini_swe_setup(protocol)
    for tok in argv:
        if " " in tok or "\t" in tok:
            raise BuilderError(f"token contains whitespace: {tok!r}")
    return argv


def docker_command(argv):
    """Use Docker when replaying a recorded Harbor command."""
    command = argv.copy()
    command[command.index("-e") + 1] = "docker"
    return command


def command_string(argv):
    """Shell-safe one-line form of a built command. Quoting is mandatory,
    not cosmetic: JSON argv tokens ({...,{...}}) brace-expand into multiple
    words when emitted bare (proven live: --mounts JSON shredded by bash).
    """
    return " ".join(shlex.quote(tok) for tok in argv)


def read_run_commands(path):
    """Read trial commands, including the import environment for custom agents."""
    commands = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.startswith(("harbor run ", "env ", "/")):
            continue
        argv = shlex.split(line)
        offset = 2 if argv[0] == "env" and len(argv) > 1 and argv[1].startswith("PYTHONPATH=") else 0
        if len(argv) >= offset + 2 and Path(argv[offset]).name == "harbor" and argv[offset + 1] == "run":
            commands.append(argv)
    return commands


def parse_trial_result(path):
    """Read the binary grade and any supplementary verifier metrics."""
    path = Path(path)
    return verifier_result(json.loads(path.read_bytes()), path)


def compiler_crashed(result):
    """Require compiler evidence. A test panic or ordinary build error is a valid failure."""
    for stream in ("stdout", "stderr"):
        log = result.parent / "verifier" / f"run-script-{stream}.txt"
        if not log.is_file():
            continue
        with log.open("rb") as lines:
            panic = False
            for line in lines:
                if re.match(rb"(?:\S+:\d+(?::\d+)?|cc1(?:plus)?): internal compiler error:", line):
                    return True
                if line.startswith((b"panic:", b"fatal error:")):
                    panic = True
                if panic and line.startswith((b"cmd/compile/internal/", b"github.com/evanw/esbuild/internal/")):
                    return True
    return False


def verifier_result(data, path=None):
    vr = data.get("verifier_result") or {}
    rewards = vr.get("rewards") or {}
    exc = data.get("exception_info") or {}
    grade = {
        "reward": rewards.get("reward"),
        "exception": exc.get("exception_type"),
    }
    if grade["reward"] == 0 and path is not None and compiler_crashed(path):
        grade.update(reward=None, failure_kind="compiler_crash")
    metrics = {key: value for key, value in rewards.items() if key != "reward"}
    if metrics:
        grade["verifier_metrics"] = metrics
    return grade


AGENT_EXIT = "NonZeroAgentExitCodeError"


def accepted_reward(grade, *, reviewed_reward=None):
    """Only a reviewed agent exit can retain an exceptional verifier result."""
    reward = grade.get("reward")
    if type(reward) not in (int, float) or reward not in (0, 1):
        return None
    if grade.get("exception") is None:
        return reward
    if (grade["exception"] == AGENT_EXIT and type(reviewed_reward) in (int, float)
            and reviewed_reward == reward):
        return reward
    return None


def recorded_reward(row):
    """A scored status records prior adjudication. Legacy rows need a clean result."""
    if row.get("status", "scored") != "scored" or row.get("error") or row.get("returncode"):
        return None
    reviewed = row["reward"] if row.get("status") == "scored" else None
    return accepted_reward(row, reviewed_reward=reviewed)


def find_result(jobs_dir):
    """The single trial-level result.json under a per-entry jobs dir (or None).

    Harbor writes a job-level result.json (aggregate stats, no task_name) next
    to per-trial dirs; only trial-level files count.
    """
    hits = []
    if Path(jobs_dir).is_dir():
        for p in sorted(Path(jobs_dir).rglob("result.json")):
            try:
                if "task_name" in json.loads(p.read_text(encoding="utf-8")):
                    hits.append(p)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
    if not hits:
        return None
    if len(hits) > 1:
        raise ResultAmbiguousError(f"{jobs_dir}: {len(hits)} trial result.json files")
    return hits[0]


_MISSING_RESULT = "missing trial result"


def pre_agent_failure(data):
    """Missing phase fields are insufficient evidence for an automatic retry."""
    phases = ("agent_execution", "agent_result", "verifier", "verifier_result")
    return bool(data.get("finished_at") and data.get("exception_info")
                and all(data.get(field, False) is None for field in phases))


def has_trial_output(jobs):
    """Agent or verifier artifacts contradict a reported pre-agent failure."""
    return any(jobs.rglob("agent/*")) or any(jobs.rglob("verifier/*"))


def _failed_policy_check(jobs, log):
    # Harbor 0.27 can fail while constructing the environment, before writing
    # any trial result. Require the job's pending state as well as the traceback.
    if not log or not log.is_file():
        return False
    with log.open("rb") as stream:
        stream.seek(max(0, log.stat().st_size - 4096))
        if b"ValueError: The execution phase network policy differs" not in stream.read():
            return False
    files = list(jobs.glob("*/result.json"))
    if len(files) != 1 or any(jobs.glob("*/*/result.json")) or has_trial_output(jobs):
        return False
    job = json.loads(files[0].read_bytes())
    stats = job.get("stats") or {}
    return (job.get("n_total_trials") == 1 and stats.get("n_pending_trials") == 1
            and stats.get("n_completed_trials") == 0 and stats.get("n_running_trials") == 0
            and stats.get("n_errored_trials") == 0 and stats.get("n_retries") == 0)


def _failure_kind(data):
    info = data.get("exception_info") or {}
    name = info.get("exception_type") or ""
    message = (info.get("exception_message") or "").lower()
    if name == "FileNotFoundError" and "model.patch" in message:
        return "missing_patch"
    if "relay" in message and "is unhealthy" in message:
        return "relay"
    if "openaiexception - connection error" in message or name == "ApiConnectionError":
        return "endpoint"
    if name.startswith(("Verifier", "Reward")):
        return "verifier"
    if name.startswith(("Agent", "Api")) or name == AGENT_EXIT:
        return "agent"
    if data.get("verifier") or data.get("verifier_result"):
        return "verifier"
    if data.get("agent_execution") or data.get("agent_setup"):
        return "agent"
    if pre_agent_failure(data) and data.get("environment_setup"):
        return "docker_startup"
    return "harbor"


def trial_outcome(jobs_dir, *, relative_to=None, returncode=None, reviewed_reward=None, log=None):
    """Apply the wave's verdict rules to one Harbor trial slot."""
    outcome = {"reward": None, "status": "infra_error"}
    if returncode is not None:
        outcome["returncode"] = returncode
    try:
        result = find_result(jobs_dir)
        if result is None:
            if returncode == 1 and _failed_policy_check(Path(jobs_dir), log):
                return {**outcome, "error": _MISSING_RESULT, "failure_kind": "egress_policy",
                        "pre_agent": True}
            kind = "timeout" if returncode == 124 else "missing_result"
            return {**outcome, "error": _MISSING_RESULT, "failure_kind": kind}
        path = result if relative_to is None else result.relative_to(relative_to)
        outcome["result_path"] = str(path)
        data = json.loads(result.read_bytes())
        parsed = verifier_result(data, result)
        if "verifier_metrics" in parsed:
            outcome["verifier_metrics"] = parsed["verifier_metrics"]
        outcome["exception"] = parsed["exception"]
        reward = accepted_reward(parsed, reviewed_reward=reviewed_reward)
        if returncode in (None, 0) and reward is not None:
            outcome.update(reward=reward, status="scored")
        else:
            outcome["failure_kind"] = ("timeout" if returncode == 124
                                       else parsed.get("failure_kind") or _failure_kind(data))
            if pre_agent_failure(data) and not has_trial_output(Path(jobs_dir)):
                outcome["pre_agent"] = True
    except (OSError, ResultAmbiguousError, json.JSONDecodeError, UnicodeDecodeError) as error:
        outcome.update(error=str(error), failure_kind="invalid_result")
    return outcome


def read_reviewed_verdicts(run_dir):
    path = run_dir / "reviewed-verdicts.json"
    if not path.is_file():
        return {}
    return {(row["task_id"], row["trial"]): row["reward"]
            for row in json.loads(path.read_text(encoding="utf-8"))}


def harvest(jobs_root, manifest_entries, *, run_dir=None):
    """Match each manifest entry to its Harbor result and recorded evidence."""
    jobs_root = Path(jobs_root)
    run_dir = jobs_root.parent if run_dir is None else run_dir
    reviewed = read_reviewed_verdicts(run_dir)
    journal = run_dir / "attempts.jsonl"
    attempts = {}
    if journal.is_file():
        with journal.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                attempts[row["task_id"], row["trial"]] = row

    results, missing = [], []
    for entry in manifest_entries:
        key = (entry["task_id"], entry["trial"])
        recorded = attempts.get(key, {})
        outcome = trial_outcome(
            jobs_root / entry["output_dir"],
            returncode=recorded.get("returncode"),
            log=run_dir / recorded["log"] if recorded.get("log") else None,
            reviewed_reward=reviewed.get(key),
        )
        if outcome.get("error") == _MISSING_RESULT:
            missing.append(f"{key[0]}:t{key[1]}")
        for field in ("previous_attempt", "retry_blocked"):
            if field in recorded:
                outcome[field] = recorded[field]
        if error := recorded.get("error"):
            outcome.update(error=error, reward=None, status="infra_error")
            if recorded.get("failure_kind"):
                outcome["failure_kind"] = recorded["failure_kind"]
        results.append({**entry, **outcome})
    return {
        "n_entries": len(manifest_entries),
        "n_found": sum("result_path" in result for result in results),
        "missing": missing,
        "results": results,
    }


def scorecard(trials):
    """Aggregate harvest() results. Strict all-resolved vs pass@k are both
    reported because they answer different questions and the honest headline
    is usually between them."""
    by_task = {}
    scored = resolved = 0
    failures = Counter()
    for trial in trials:
        reward = recorded_reward(trial)
        by_task.setdefault(trial["task_id"], []).append(reward)
        if reward is None:
            failures[trial.get("failure_kind", "unknown")] += 1
        scored += reward is not None
        resolved += reward == 1

    return {
        "n_trials": len(trials),
        "n_scored": scored,
        "n_infra_errors": len(trials) - scored,
        "infra_errors_by_kind": dict(failures),
        "resolved_trials": resolved,
        "resolved_rate_scored": resolved / scored if scored else None,
        "tasks_all_trials_resolved": sorted(task for task, values in by_task.items() if all(values)),
        "tasks_any_trial_resolved": sorted(task for task, values in by_task.items() if any(values)),
    }
