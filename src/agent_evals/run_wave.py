#!/usr/bin/env python3
"""Run reviewed Harbor commands with a configurable number of trial slots."""

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import errno
import fcntl
from hashlib import sha256
from heapq import nlargest
from itertools import accumulate
import json
import math
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from threading import Lock
import time
import tomllib
from urllib.parse import urlsplit

from . import harbor, manifest, notify_telegram, receipts
from .config import ConfigError, REPLAY_DEFAULTS, replay_settings
from .telemetry import optional_snapshot


def local_model(run_dir):
    # The Harbor command may use a loopback relay even for a remote endpoint.
    host = urlsplit(optional_snapshot(run_dir, "receipt.json").get("base_url", "")).hostname
    if not host:
        return False
    family, _, _, _, address = socket.getaddrinfo(host, 0, type=socket.SOCK_DGRAM)[0]
    with socket.socket(family, socket.SOCK_DGRAM) as probe:
        try:
            probe.bind(address)
        except OSError as error:
            if error.errno == errno.EADDRNOTAVAIL:
                return False
            raise
    return True


@contextmanager
def wave_gate(run_dir, replay):
    """Wait for active local inference without blocking subsequent model launches."""
    path = run_dir.parent / ".local-inference.lock"
    if replay is None and local_model(run_dir):
        with path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            yield
        return
    if replay is not None and replay["wait_for_local_inference"]:
        with path.open("a") as lock:
            print("Checking for active local inference waves", flush=True)
            fcntl.flock(lock, fcntl.LOCK_EX)
    yield


def check_model_endpoint(receipt):
    """Confirm a model outage before stopping dispatch. Never generate tokens."""
    root = receipts.api_base_to_root(receipt["base_url"])
    model = receipt.get("resolved_model")
    for delay in (0, 1, 2, 4):
        if delay:
            time.sleep(delay)
        response, error = receipts.tolerant_get(f"{root}/v1/models", timeout=5)
        models = response.get("data") if isinstance(response, dict) else None
        if isinstance(models, list) and any(
            isinstance(item, dict) and item.get("id") and (not model or item["id"] == model)
            for item in models
        ):
            return
        reason = error or "expected model unavailable"
        print(f"Endpoint probe failed: {reason}", file=sys.stderr, flush=True)
    raise RuntimeError("model endpoint unavailable after four probes, stopping wave")


def replay_patch(command, workspace):
    if "-a" not in command or command[command.index("-a") + 1] != harbor.EXACT_REPLAY_AGENT:
        return None
    for arg in command:
        if arg.startswith("patch_path="):
            return workspace / arg.removeprefix("patch_path=")
    return None


def available_memory_mib():
    try:
        with Path("/proc/meminfo").open() as info:
            for line in info:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, IndexError, ValueError):
        pass
    return None


def replay_concurrency(memory_limits, available_mib, settings=REPLAY_DEFAULTS):
    """Budget for the largest trials that could overlap, plus the host reserve."""
    if available_mib is None or any(limit is None or limit <= 0 for limit in memory_limits):
        return 1
    budget = available_mib - settings["reserve_mib"]
    peaks = accumulate(nlargest(settings["max_workers"], memory_limits))
    return max(1, sum(peak <= budget for peak in peaks))


DOCKER_LOCK = Path.home() / ".cache/agent-evals/docker-prepare.lock"


@contextmanager
def docker_preparation():
    """Coordinate local waves even when they use different run directories."""
    DOCKER_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with DOCKER_LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield lock


def check_docker_egress(executable="harbor", expected_version=None):
    harbor_path = shutil.which(executable)
    if harbor_path is None:
        raise ValueError(f"Harbor executable unavailable: {executable}")
    harbor_python = Path(harbor_path).resolve().with_name("python")
    probe = """
import sys
from importlib.metadata import version

actual = version("harbor")
if sys.argv[1] and sys.argv[1] != actual:
    sys.exit(f"Expected Harbor {sys.argv[1]}, found {actual} at {sys.executable}")
from harbor.environments.docker.docker import DockerEnvironment
sys.exit(not DockerEnvironment._egress_control_kernel_support())
"""
    with docker_preparation():
        completed = subprocess.run([harbor_python, "-c", probe, expected_version or ""],
                                   stderr=subprocess.PIPE, text=True, timeout=40)
    if completed.returncode:
        raise ValueError(completed.stderr.strip() or "docker: Harbor egress capability probe failed")
    print("docker: Harbor egress capability probe passed")


PULL_WITH_RETRIES = r"""
if [ -n "${2:-}" ] && docker image pull --quiet -- "$2"; then
    docker image tag -- "$2" "$1"
    tagged=$?
    docker image rm -- "$2" >/dev/null || exit 1
    [ "$tagged" -eq 0 ] && exit 0
fi

for attempt in 1 2 3; do
    docker image pull --quiet -- "$1" && exit 0
    [ "$attempt" -lt 3 ] || break
    printf 'Docker prefetch attempt %s/3 failed for %s; retrying\n' "$attempt" "$1" >&2
    sleep "$attempt"
done
exit 1
"""


@contextmanager
def prefetch_task_image(image, image_registry=None):
    pull = None
    # The asynchronous pull inherits the lock. Closing our descriptor before
    # yield releases it as soon as the pull exits, even during a long trial.
    with docker_preparation() as lock:
        cached = subprocess.run(
            ["docker", "image", "inspect", "--", image],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if cached.returncode:
            print(f"Prefetching Docker task image {image}", flush=True)
            cache_image = f"{image_registry}/{image}" if image_registry else ""
            pull = subprocess.Popen(
                ["timeout", "--kill-after=10s", "30m",
                 "sh", "-c", PULL_WITH_RETRIES, "prefetch", image, cache_image],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, pass_fds=(lock.fileno(),),
            )

    try:
        yield
        if pull is not None and pull.wait():
            print(f"Docker prefetch failed for {image}; Harbor can pull it on demand",
                  file=sys.stderr, flush=True)
    finally:
        if pull is not None and pull.poll() is None:
            pull.terminate()
            pull.wait()


def remove_task_image(image):
    completed = subprocess.run(
        ["docker", "image", "rm", "--", image], capture_output=True, text=True,
    )
    if completed.returncode == 0:
        print(f"Removed Docker task image {image}", flush=True)
        return
    error = completed.stderr.strip()
    if "No such image:" in error:
        return
    if "container " in error and (
        "is using its referenced image" in error or "image is being used by" in error
    ):
        print(f"Warning: retaining Docker task image {image}: {error}", file=sys.stderr, flush=True)
        return
    raise RuntimeError(f"could not remove {image}: {error}")


def trial_timeout(command, workspace):
    """Keep the four-hour floor and reserve an hour for setup and verification."""
    if "--agent-timeout-multiplier" not in command:
        return "4h"
    task = (workspace or Path.cwd()) / command[command.index("-p") + 1] / "task.toml"
    agent_seconds = tomllib.loads(task.read_text())["agent"]["timeout_sec"]
    multiplier = float(command[command.index("--agent-timeout-multiplier") + 1])
    return f"{max(4, math.ceil(agent_seconds * multiplier / 3600) + 1)}h"


def launch_harbor(run_dir, command, output, log, workspace):
    timeout = trial_timeout(command, workspace)
    output.mkdir(parents=True)
    with log.open("x") as stream:
        completed = subprocess.run(
            ["timeout", "--signal=INT", "--kill-after=90s", timeout, *command],
            cwd=workspace, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
        )
    return harbor.trial_outcome(output, relative_to=run_dir, returncode=completed.returncode, log=log)


def retryable_start(outcome):
    if not outcome.get("pre_agent"):
        return False
    return outcome["failure_kind"] == "egress_policy" or (
        outcome["failure_kind"] == "docker_startup"
        and outcome.get("exception") == "EnvironmentStartTimeoutError"
    )


def archive_failure(run_dir, trial, output, log, outcome):
    # Keep the final jobs tree unambiguous for collect and resumed waves.
    archive = run_dir / ("pre-agent" if outcome.get("pre_agent") else "compiler-crash") / trial
    archive.mkdir(parents=True)
    if "result_path" in outcome:
        relative = (run_dir / outcome["result_path"]).relative_to(output)
        outcome["result_path"] = str((archive / "jobs" / relative).relative_to(run_dir))
    outcome["log"] = str((archive / "harbor.log").relative_to(run_dir))
    output.rename(archive / "jobs")
    log.rename(archive / "harbor.log")
    (archive / "outcome.json").write_text(json.dumps(outcome) + "\n")


def run_trial(run_dir, index, total, entry, command, output, prepare, *, workspace=None):
    trial = entry["output_dir"]
    log = run_dir / "logs" / f"{trial.replace('/', '--')}.log"
    started = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    start = time.monotonic()
    with (run_dir / "trial-starts.jsonl").open("a", encoding="utf-8") as starts:
        starts.write(json.dumps({"trial": trial, "started_at": started}) + "\n")
    print(f"{started} START {index}/{total} {trial}", flush=True)
    attempt = {**entry, "started_at": started, "log": str(log.relative_to(run_dir))}
    try:
        prepare()
        patch = replay_patch(command, workspace)
        if patch is not None:
            digest = sha256(patch.read_bytes()).digest()
        outcome = launch_harbor(run_dir, command, output, log, workspace)
        if retryable_start(outcome):
            time.sleep(2)
            try:
                check_docker_egress(harbor.command_executable(command))
            except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                outcome["retry_blocked"] = str(error)
            else:
                print(f"Retrying {trial} once after {outcome['failure_kind']}", flush=True)
                archive_failure(run_dir, trial, output, log, outcome)
                attempt["previous_attempt"] = outcome
                outcome = launch_harbor(run_dir, command, output, log, workspace)
        if patch is not None and outcome.get("failure_kind") == "compiler_crash":
            if sha256(patch.read_bytes()).digest() != digest:
                outcome["retry_blocked"] = "staged patch changed after compiler crash"
            else:
                print(f"Retrying {trial} once after compiler crash", flush=True)
                if "previous_attempt" in attempt:
                    outcome["previous_attempt"] = attempt["previous_attempt"]
                archive_failure(run_dir, trial, output, log, outcome)
                attempt["previous_attempt"] = outcome
                outcome = launch_harbor(run_dir, command, output, log, workspace)
        attempt.update(outcome)
    except OSError as error:
        attempt.update(error=str(error), reward=None, status="infra_error", failure_kind="runner")
    attempt["elapsed_s"] = time.monotonic() - start
    return attempt


def run_serial(run_dir, plan, images, image_registry, record, *, workspace=None):
    upcoming = iter(images)
    first_image = next(upcoming, None)
    seen = set()
    with ExitStack() as prefetch:
        if first_image is not None:
            prefetch.enter_context(prefetch_task_image(first_image, image_registry))

        def prepare(current_image):
            if current_image not in seen:
                seen.add(current_image)
                prefetch.close()
                if next_image := next(upcoming, None):
                    prefetch.enter_context(prefetch_task_image(next_image, image_registry))

        undispatched = images.total()
        for index, (entry, command, output, existing, image) in enumerate(plan, 1):
            if existing is not None:
                attempt = existing
            else:
                undispatched -= 1
                attempt = run_trial(
                    run_dir, index, len(plan), entry, command, output, lambda: prepare(image),
                    workspace=workspace,
                )
            record(index, image, attempt, pending=undispatched > 0)


def image_preparer(image, image_registry, lock):
    prepared = False

    def prepare():
        nonlocal prepared
        with lock:
            if not prepared:
                with prefetch_task_image(image, image_registry):
                    pass
                prepared = True

    return prepare


def run_parallel(run_dir, plan, images, image_registry, concurrency, record, *, workspace=None):
    # Serialize image pulls across this wave, leaving Harbor execution concurrent.
    lock = Lock()
    prepare = {image: image_preparer(image, image_registry, lock) for image in images}
    remaining = iter(enumerate(plan, 1))
    undispatched = images.total()
    active = {}
    recording_error = None
    print(f"Running up to {concurrency} Harbor trials concurrently", flush=True)
    with ThreadPoolExecutor(max_workers=concurrency) as workers:
        while True:
            while recording_error is None and len(active) < concurrency:
                trial = next(remaining, None)
                if trial is None:
                    break
                index, (entry, command, output, existing, image) = trial
                if existing is not None:
                    record(index, image, existing)
                else:
                    future = workers.submit(
                        run_trial, run_dir, index, len(plan), entry, command, output, prepare[image],
                        workspace=workspace,
                    )
                    active[future] = (index, image)
                    undispatched -= 1
            if not active:
                break
            finished, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in finished:
                index, image = active.pop(future)
                attempt = future.result()
                try:
                    pending = recording_error is None and undispatched > 0
                    record(index, image, attempt, pending=pending)
                except (OSError, RuntimeError) as error:
                    # Preserve outcomes from active jobs before stopping the wave.
                    recording_error = recording_error or error
    if recording_error is not None:
        raise recording_error


def run(run_dir, image_registry=None, *, concurrency=None, workspace=None, telegram=True):
    if concurrency is not None and concurrency < 1:
        raise ValueError("concurrency must be at least 1")
    workspace = workspace or Path.cwd()
    entries = manifest.read_manifest(run_dir / "manifest.jsonl")
    commands = harbor.read_run_commands(run_dir / "run_commands.sh")
    replay = replay_settings() if notify_telegram.is_replay(run_dir) else None
    reviewed = harbor.read_reviewed_verdicts(run_dir)
    plan = []
    memory_limits = []
    jobs = run_dir / "jobs"
    for entry, command in zip(entries, commands, strict=True):
        task_dir = Path(command[command.index("-p") + 1])
        output = jobs / entry["output_dir"]
        if (task_dir.name != entry["task_id"]
                or (workspace / command[command.index("--jobs-dir") + 1]).resolve() != output.resolve()):
            raise ValueError(f"expected a matching command for {entry['output_dir']}")
        existing = None
        image = None
        if output.exists():
            verdict = harbor.trial_outcome(
                output, relative_to=run_dir,
                reviewed_reward=reviewed.get((entry["task_id"], entry["trial"])),
            )
            if verdict["reward"] is None:
                detail = verdict.get("error", verdict.get("exception") or "no verifier reward")
                raise ValueError(f"{output} already exists without an accepted result ({detail})")
            existing = {**entry, **verdict, "reused": True}
        elif replay is not None and (patch := replay_patch(command, workspace)) and not patch.is_file():
            existing = {**entry, "status": "infra_error", "reward": None,
                        "error": "missing source patch", "failure_kind": "missing_patch"}
        else:
            config = tomllib.loads((workspace / task_dir / "task.toml").read_text())
            image = config.get("environment", {}).get("docker_image")
            if not image:
                raise ValueError(f"{task_dir} has no prebuilt Docker task image")
            if replay is not None:
                limit = config["environment"].get("memory_mb")
                if "--override-memory-mb" in command:
                    limit = int(command[command.index("--override-memory-mb") + 1])
                memory_limits.append(limit)
        plan.append((entry, harbor.docker_command(command), output, existing, image))

    outcomes_by_index = {}
    images = Counter(image for *_, image in plan if image is not None)
    receipt = optional_snapshot(run_dir, "receipt.json") if replay is None else {}
    with wave_gate(run_dir, replay), ExitStack() as stack:
        if images:
            version = optional_snapshot(run_dir, "run.json").get("harbor_version")
            inputs = optional_snapshot(run_dir, "inputs.json") if replay is not None else {}
            runtimes = {
                (harbor.command_executable(cmd), inputs.get(entry["output_dir"], {}).get("harbor_version", version))
                for entry, cmd, _, existing, _ in plan if existing is None
            }
            for executable, expected in runtimes:
                check_docker_egress(executable, expected)
        journal = stack.enter_context((run_dir / "attempts.jsonl").open("x", buffering=1))
        wave = {}
        if replay is not None:
            available = available_memory_mib()
            capacity = replay_concurrency(memory_limits, available, replay)
            concurrency = min(concurrency, capacity) if concurrency is not None else capacity
            wave.update(replay=replay, available_memory_mib=available)
            print(f"Replay workers={concurrency} available_memory_mib={available}", flush=True)
        else:
            concurrency = concurrency or 1
        (run_dir / "logs").mkdir()
        wave["concurrency"] = concurrency
        (run_dir / "wave.json").write_text(json.dumps(wave) + "\n")
        if telegram:
            notify_telegram.start_observer(run_dir)

        def record(index, image, attempt, *, pending=False):
            journal.write(json.dumps(attempt) + "\n")
            outcomes_by_index[index] = attempt
            if image is not None:
                print(f"END {index}/{len(plan)} {attempt['output_dir']} {attempt['status']} "
                      f"reward={attempt['reward']}", flush=True)
                images[image] -= 1
                if images[image] == 0:
                    remove_task_image(image)
                if pending and attempt.get("retry_blocked"):
                    raise RuntimeError(attempt["retry_blocked"])
                if pending and attempt["status"] == "infra_error" and receipt.get("base_url"):
                    check_model_endpoint(receipt)

        if concurrency == 1:
            run_serial(run_dir, plan, images, image_registry, record, workspace=workspace)
        else:
            run_parallel(run_dir, plan, images, image_registry, concurrency, record, workspace=workspace)

    outcomes = [outcomes_by_index[index] for index in range(1, len(plan) + 1)]
    summary = harbor.scorecard(outcomes)
    pending = run_dir / "results.json.tmp"
    pending.write_text(json.dumps({"summary": summary, "trials": outcomes}, indent=2) + "\n")
    pending.replace(run_dir / "results.json")
    print(json.dumps(summary, indent=2))
    return 2 if summary["n_infra_errors"] else 0


def main(argv=None, *, workspace=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--concurrency", type=int,
                        help="maximum simultaneous Harbor trials (model waves default to 1, "
                             "patch replays also respect available RAM and a limit of 4)")
    parser.add_argument("--image-registry", help="optional registry cache in host:port form")
    parser.add_argument("--no-telegram", action="store_true", help="skip configured Telegram trial alerts")
    args = parser.parse_args(argv)
    try:
        return run(args.run_dir.resolve(), image_registry=args.image_registry,
                   concurrency=args.concurrency, workspace=workspace, telegram=not args.no_telegram)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired,
            ConfigError, harbor.ResultAmbiguousError) as error:
        print(f"run_wave: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
