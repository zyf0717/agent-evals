#!/usr/bin/env python3
"""Run reviewed Harbor commands serially and remove each Docker task image."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
import tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchlib import harbor, manifest


def remove_task_image(image):
    completed = subprocess.run(
        ["docker", "image", "rm", "--", image], capture_output=True, text=True,
    )
    if completed.returncode and "No such image:" not in completed.stderr:
        raise RuntimeError(f"could not remove {image}: {completed.stderr.strip()}")
    if completed.returncode == 0:
        print(f"Removed Docker task image {image}", flush=True)


def run(run_dir):
    entries = manifest.read_manifest(run_dir / "manifest.jsonl")
    commands = [
        shlex.split(line)
        for line in (run_dir / "run_commands.sh").read_text().splitlines()
        if line.startswith("harbor run ")
    ]
    reviewed_path = run_dir / "reviewed-verdicts.json"
    reviewed = {}
    if reviewed_path.is_file():
        reviewed = {
            (row["task_id"], row["trial"]): row["reward"]
            for row in json.loads(reviewed_path.read_text())
        }
    plan = []
    jobs = run_dir / "jobs"
    for entry, command in zip(entries, commands, strict=True):
        task_dir = Path(command[command.index("-p") + 1])
        output = jobs / entry["output_dir"]
        if (task_dir.name != entry["task_id"]
                or Path(command[command.index("--jobs-dir") + 1]) != output
                or command[command.index("-e") + 1] != "docker"):
            raise ValueError(f"expected a matching Docker command for {entry['output_dir']}")
        existing = None
        image = None
        if output.exists():
            result = harbor.find_result(output)
            if result is not None:
                existing = harbor.parse_trial_result(result)
                reward = existing["reward"]
                reviewed_reward = reviewed.get((entry["task_id"], entry["trial"]))
                if reward is None or (existing["exception"] and reviewed_reward != reward):
                    existing = None
            if existing is None:
                raise ValueError(f"{output} already exists without an accepted result")
            existing["result_path"] = str(result.relative_to(run_dir))
        else:
            config = tomllib.loads((ROOT / task_dir / "task.toml").read_text())
            image = config.get("environment", {}).get("docker_image")
            if not image:
                raise ValueError(f"{task_dir} has no prebuilt Docker task image")
        plan.append((entry, command, output, existing, image))

    logs = run_dir / "logs"
    logs.mkdir()
    env = dict(os.environ, PODMAN_COMPOSE_WARNING_LOGS="false")
    outcomes = []
    with (run_dir / "attempts.jsonl").open("x", buffering=1) as journal:
        for index, (entry, command, output, existing, image) in enumerate(plan, 1):
            trial = entry["output_dir"]
            if existing is not None:
                attempt = {**entry, **existing, "status": "scored", "reused": True}
            else:
                log = logs / f"{trial.replace('/', '--')}.log"
                started = datetime.now(timezone.utc).isoformat(timespec="seconds")
                start = time.monotonic()
                print(f"{started} START {index}/{len(plan)} {trial}", flush=True)
                attempt = {**entry, "started_at": started,
                           "log": str(log.relative_to(run_dir)), "reward": None}
                try:
                    output.mkdir(parents=True)
                    with log.open("x") as stream:
                        completed = subprocess.run(
                            ["timeout", "--signal=INT", "--kill-after=90s", "4h", *command],
                            cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                            stdout=stream, stderr=subprocess.STDOUT,
                        )
                    attempt["returncode"] = completed.returncode
                    result = harbor.find_result(output)
                    if result is None:
                        attempt["error"] = "missing trial result"
                    else:
                        parsed = harbor.parse_trial_result(result)
                        attempt["result_path"] = str(result.relative_to(run_dir))
                        attempt["exception"] = parsed["exception"]
                        if completed.returncode == 0 and not parsed["exception"]:
                            attempt["reward"] = parsed["reward"]
                except (OSError, harbor.ResultAmbiguousError, json.JSONDecodeError) as error:
                    attempt["error"] = str(error)
                attempt["status"] = "infra_error" if attempt["reward"] is None else "scored"
                attempt["elapsed_s"] = round(time.monotonic() - start, 1)
            journal.write(json.dumps(attempt) + "\n")
            outcomes.append(attempt)
            if image is not None:
                print(f"END {index}/{len(plan)} {trial} {attempt['status']} "
                      f"reward={attempt['reward']}", flush=True)
                remove_task_image(image)

    summary = harbor.scorecard(outcomes)
    (run_dir / "results.json").write_text(
        json.dumps({"summary": summary, "trials": outcomes}, indent=2) + "\n",
    )
    print(json.dumps(summary, indent=2))
    return 2 if summary["n_infra_errors"] else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    try:
        return run(args.run_dir.resolve())
    except (OSError, ValueError, RuntimeError, harbor.ResultAmbiguousError) as error:
        print(f"run_wave: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
