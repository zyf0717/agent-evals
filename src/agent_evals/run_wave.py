#!/usr/bin/env python3
"""Run reviewed Harbor commands with a configurable number of trial slots."""

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from threading import Lock
import time
import tomllib

from . import harbor, manifest, notify_telegram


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
    try:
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
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            )
    except OSError as error:
        print(f"Could not prefetch Docker task image {image}: {error}",
              file=sys.stderr, flush=True)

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
        output.mkdir(parents=True)
        with log.open("x") as stream:
            completed = subprocess.run(
                ["timeout", "--signal=INT", "--kill-after=90s", "4h", *command],
                cwd=workspace, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
            )
        attempt.update(harbor.trial_outcome(output, relative_to=run_dir,
                                            returncode=completed.returncode))
    except OSError as error:
        attempt.update(error=str(error), reward=None, status="infra_error")
    attempt["elapsed_s"] = time.monotonic() - start
    return attempt


def run_serial(run_dir, plan, images, image_registry, record, *, workspace=None):
    upcoming = iter(images)
    first_image = next(upcoming, None)
    seen = set()
    with ExitStack() as prefetch:
        if image_registry and first_image is not None:
            prefetch.enter_context(prefetch_task_image(first_image, image_registry))

        def prepare(current_image):
            if current_image not in seen:
                seen.add(current_image)
                prefetch.close()
                if next_image := next(upcoming, None):
                    prefetch.enter_context(prefetch_task_image(next_image, image_registry))

        for index, (entry, command, output, existing, image) in enumerate(plan, 1):
            if existing is not None:
                attempt = existing
            else:
                attempt = run_trial(
                    run_dir, index, len(plan), entry, command, output, lambda: prepare(image),
                    workspace=workspace,
                )
            record(index, image, attempt)


def image_preparer(image, image_registry):
    lock = Lock()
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
    prepare = {image: image_preparer(image, image_registry) for image in images}
    remaining = iter(enumerate(plan, 1))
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
            if not active:
                break
            finished, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in finished:
                index, image = active.pop(future)
                attempt = future.result()
                try:
                    record(index, image, attempt)
                except (OSError, RuntimeError) as error:
                    # Preserve outcomes from active jobs before stopping the wave.
                    recording_error = recording_error or error
    if recording_error is not None:
        raise recording_error


def run(run_dir, image_registry=None, *, concurrency=1, workspace=None, telegram=False):
    if concurrency < 1:
        raise ValueError("concurrency must be at least 1")
    workspace = workspace or Path.cwd()
    entries = manifest.read_manifest(run_dir / "manifest.jsonl")
    commands = harbor.read_run_commands(run_dir / "run_commands.sh")
    reviewed = harbor.read_reviewed_verdicts(run_dir)
    plan = []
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
        else:
            config = tomllib.loads((workspace / task_dir / "task.toml").read_text())
            image = config.get("environment", {}).get("docker_image")
            if not image:
                raise ValueError(f"{task_dir} has no prebuilt Docker task image")
        plan.append((entry, harbor.docker_command(command), output, existing, image))

    (run_dir / "logs").mkdir()
    (run_dir / "wave.json").write_text(json.dumps({"concurrency": concurrency}) + "\n")
    outcomes_by_index = {}
    images = Counter(image for *_, image in plan if image is not None)
    with (run_dir / "attempts.jsonl").open("x", buffering=1) as journal:
        if telegram:
            notify_telegram.start_observer(run_dir)

        def record(index, image, attempt):
            journal.write(json.dumps(attempt) + "\n")
            outcomes_by_index[index] = attempt
            if image is not None:
                print(f"END {index}/{len(plan)} {attempt['output_dir']} {attempt['status']} "
                      f"reward={attempt['reward']}", flush=True)
                images[image] -= 1
                if images[image] == 0:
                    remove_task_image(image)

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
    parser.add_argument("--concurrency", type=int, default=1,
                        help="maximum simultaneous Harbor trials (default: 1)")
    parser.add_argument("--image-registry", help="optional registry cache in host:port form")
    parser.add_argument("--no-telegram", action="store_true", help="skip configured Telegram trial alerts")
    args = parser.parse_args(argv)
    try:
        return run(args.run_dir.resolve(), image_registry=args.image_registry,
                   concurrency=args.concurrency, workspace=workspace, telegram=not args.no_telegram)
    except (OSError, ValueError, RuntimeError, harbor.ResultAmbiguousError) as error:
        print(f"run_wave: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
