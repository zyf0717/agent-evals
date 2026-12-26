"""Prepare, run and audit independent verifier replays of saved patches."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess

from . import harbor, manifest, run_wave
from .aggregate_hard51 import read_json
from .config import ConfigError, harbor_version
from .telemetry import optional_snapshot
from .verify_recovery import replay_verdict, required_tests, save

AGENT = harbor.EXACT_REPLAY_AGENT
OVERRIDES = ("--override-memory-mb", "--verifier-timeout-multiplier", "--ve")


def checked_rows(run):
    entries = manifest.read_manifest(run / "manifest.jsonl")
    rows = read_json(run / "results.json")["trials"]
    seen = set()
    for entry, row in zip(entries, rows, strict=True):
        key = entry["output_dir"]
        task = entry["task_id"]
        if (type(entry["trial"]) is not int or key in seen
                or key != f"{task}/t{entry['trial']}" or Path(task).name != task
                or task in ("", "..") or any(row[k] != entry[k] for k in manifest.MANIFEST_KEYS)):
            raise ValueError(f"{run}: invalid or mismatched trial identity {key}")
        seen.add(key)
        yield entry, row


def source_patch(run, row):
    job = run / "jobs" / row["output_dir"]
    if row.get("result_path"):
        result = (run / row["result_path"]).resolve()
        if not result.is_relative_to(job):
            raise ValueError(f"result outside source trial: {result}")
        patch = result.parent / "agent/model.patch"
        if not patch.is_file():
            return None
    else:
        patches = list(job.glob("*/*/agent/model.patch"))
        if not patches:
            return None
        if len(patches) > 1:
            raise ValueError(f"ambiguous source patches in {job}")
        patch = patches[0]
    if not patch.resolve().is_relative_to(job):
        raise ValueError(f"patch outside source trial: {patch}")
    return patch


def job_version(trial):
    # Harbor records its own version in the job lock, one level above the trial.
    return optional_snapshot(trial.parent, "lock.json").get("harbor", {}).get("version")


def replay_command(output, key, task, overrides, executable="harbor"):
    if len(overrides) % 2 or any(arg not in OVERRIDES for arg in overrides[::2]):
        raise ValueError(f"invalid replay overrides for {key}")
    return ["env", f"PYTHONPATH={harbor.AGENT_PATH}", executable, "run", "-p", str(task),
            "-e", "docker", "-a", AGENT, "--ak", f"patch_path={output / 'inputs' / key / 'model.patch'}",
            "-n", "1", "--jobs-dir", str(output / "jobs" / key), *overrides]


def previous_results(previous):
    results = {}
    if previous:
        for row in read_json(previous / "comparison.json")["trials"]:
            if row.get("replay_reward") is None:
                continue
            key = row["source_run"], row["task_id"], row["source_trial"]
            if key in results:
                raise ValueError(f"duplicate prior replay for {key}")
            results[key] = row
    return results


def check_verdict(result, task_id, reward):
    evidence = read_json(result)
    config = evidence.get("config", {})
    if (Path(evidence["task_name"]).name != task_id
            or config.get("agent", {}).get("name") != AGENT
            or harbor.accepted_reward(harbor.verifier_result(evidence)) != reward):
        raise ValueError(f"verifier evidence mismatch: {result}")
    # Older scorecards counted a crashed compiler as a clean zero.
    return None if reward == 0 and harbor.compiler_crashed(result) else reward


def reuse(previous, prior, record, job):
    # A prior verifier trial may use t4 for the original model's t1.
    if prior["patch_sha256"] != record["patch_sha256"] or prior["source_result"] != record["source_result"]:
        raise ValueError(f"previous replay used a different input for {record['task_id']}")
    result = (previous / prior["replay_result"]).resolve()
    if record.get("harbor_version") and job_version(result.parent) != record["harbor_version"]:
        return
    if prior.get("overrides") != record.get("overrides"):
        return
    if check_verdict(result, record["task_id"], prior["replay_reward"]) is None:
        return
    dest = job / "reused" / "trial"
    dest.mkdir(parents=True)
    shutil.copyfile(result, dest / "result.json")
    lock = result.parent.parent / "lock.json"
    if lock.is_file():
        shutil.copyfile(lock, dest.parent / "lock.json")
    verifier = result.parent / "verifier"
    if verifier.is_dir():
        shutil.copytree(verifier, dest / "verifier", symlinks=True)
    record["reused_result"] = str(result)


def prepare(source, output, recoveries=(), previous=None, tasks_root=None):
    rows = list(checked_rows(source))
    version = optional_snapshot(source, "run.json").get("harbor_version")
    if not version:
        version = harbor_version(optional_snapshot(source, "bench.json").get("protocol", {}))
    originals = {e["output_dir"]: (e, row) for e, row in rows}
    recovered = {}
    for recovery in recoveries:
        if (source / "receipt.json").is_file():
            original_receipt = read_json(source / "receipt.json")
            retry_receipt = read_json(recovery / "receipt.json")
            for field in ("resolved_model", "sampling_fingerprint"):
                if original_receipt.get(field) != retry_receipt.get(field):
                    raise ValueError(f"{recovery}: {field} differs from source")
        plan = optional_snapshot(recovery, "plan.json")
        retries = plan.get("trials", []) if isinstance(plan, dict) else []
        retry_commands = {r["entry"]["output_dir"]: r["argv"] for r in retries}
        for entry, row in checked_rows(recovery):
            key = entry["output_dir"]
            if key in recovered or key not in originals or entry != originals[key][0]:
                raise ValueError(f"duplicate or mismatched recovery: {key}")
            original = originals[key][1]
            if harbor.recorded_reward(original) is not None or source_patch(source, original):
                raise ValueError(f"recovery would replace existing evidence: {key}")
            recovered[key] = recovery, row, retry_commands.get(key)

    prior = previous_results(previous)
    commands = harbor.read_run_commands(source / "run_commands.sh")
    output.mkdir(mode=0o700, parents=True)
    inputs = {}
    lines = ["#!/usr/bin/env bash", "set -euo pipefail"]
    for (entry, original), command in zip(rows, commands, strict=True):
        key, task_id = entry["output_dir"], entry["task_id"]
        run, row, retry = recovered.get(key, (source, original, None))
        command = retry or command
        task = Path(command[command.index("-p") + 1])
        slot = Path(command[command.index("--jobs-dir") + 1])
        if task.name != task_id or slot.parts[-2:] != Path(key).parts:
            raise ValueError(f"source command mismatch for {key}")
        task = (tasks_root / task_id if tasks_root else task).resolve()
        if not (task / "task.toml").is_file():
            raise ValueError(f"missing task definition: {task}")
        overrides = []
        for i, arg in enumerate(command):
            if arg in OVERRIDES:
                overrides.extend([arg, command[i + 1]])
        patch = source_patch(run, row)
        locked = job_version(patch.parent.parent) if patch else None
        executable = harbor.command_executable(command)
        if executable == "harbor":
            executable = harbor.versioned_harbor(locked or version)
        record = dict(source_run=run.name, source_trial=row["trial"], task_id=task_id,
                      source_reward=harbor.recorded_reward(row), source_result=row.get("result_path"),
                      harbor_bin=executable, harbor_version=locked or version,
                      task_dir=str(task), overrides=overrides)
        inputs[key] = record
        if patch is None:
            record["problem"] = "missing source patch"
        else:
            data = patch.read_bytes()
            dest = output / "inputs" / key / "model.patch"
            dest.parent.mkdir(parents=True)
            dest.write_bytes(data)
            record.update(patch=str(patch), patch_bytes=len(data), patch_sha256=sha256(data).hexdigest())
            match = prior.get((run.name, task_id, row["trial"]))
            if match:
                reuse(previous, match, record, output / "jobs" / key)
        lines.append(harbor.command_string(replay_command(output, key, task, overrides, executable)))
    manifest.write_manifest([entry for entry, _ in rows], output / "manifest.jsonl")
    save(output / "inputs.json", inputs)
    save(output / "run.json", dict(run_id=output.name, agent=AGENT, entries=len(rows),
                                   source_run=str(source), jobs_root=str(output / "jobs")))
    (output / "run_commands.sh").write_text("\n".join(lines) + "\n")
    reused = sum("reused_result" in rec for rec in inputs.values())
    missing = sum("problem" in rec for rec in inputs.values())
    print(f"{len(rows)} trials: {reused} reused, {missing} missing, {len(rows) - reused - missing} to replay")


def validate_inputs(run):
    if read_json(run / "run.json")["agent"] != AGENT:
        raise ValueError("expected an exact patch replay")
    inputs = read_json(run / "inputs.json")
    commands = harbor.read_run_commands(run / "run_commands.sh")
    for entry, cmd in zip(manifest.read_manifest(run / "manifest.jsonl"), commands, strict=True):
        key = entry["output_dir"]
        record = inputs[key]
        if (record["task_id"] != entry["task_id"] or record["source_trial"] != entry["trial"]
                or cmd != replay_command(run, key, record["task_dir"], record["overrides"],
                                         record.get("harbor_bin", "harbor"))):
            raise ValueError(f"replay command mismatch for {key}")
        patch = run / "inputs" / key / "model.patch"
        digest = sha256(patch.read_bytes()).hexdigest() if patch.is_file() else None
        if digest != record.get("patch_sha256"):
            raise ValueError(f"staged patch changed for {key}")
    return inputs


def compare(run):
    inputs = validate_inputs(run)
    counts = Counter()
    reports = []
    for entry, row in checked_rows(run):
        src = inputs[entry["output_dir"]]
        old = src["source_reward"]
        new = harbor.recorded_reward(row)
        problem = src.get("problem") or row.get("failure_kind")
        if new is not None:
            result = run / row["result_path"]
            if src.get("harbor_version") and job_version(result.parent) != src["harbor_version"]:
                raise ValueError(f"replay Harbor version differs from source: {result}")
            if "problem" in src:
                raise ValueError(f"scored replay without a source patch: {result}")
            new = check_verdict(result, src["task_id"], new)
            if new is None:
                problem = "compiler_crash"
        counts["tasks"] += 1
        counts["original_passes"] += int(old == 1)
        counts["original_scored"] += int(old is not None)
        counts["replay_passes"] += int(new == 1)
        counts["replay_scored"] += int(new is not None)
        if old is None or new is None:
            change = "unscored"
        elif old == new:
            change = "same"
        else:
            change = "pass_to_fail" if old else "fail_to_pass"
        counts[change] += 1
        report = dict(src, replay_result=row.get("result_path"), replay_reward=new, comparison=change)
        if new is None:
            report["problem"] = problem or "unscored replay"
        else:
            task = Path(src["task_dir"])
            if (task / "tests/config.json").is_file():
                try:
                    audit = replay_verdict(result, required_tests(task))
                except (OSError, RuntimeError, ValueError, KeyError) as error:
                    audit = dict(verdict="inconclusive", reason=str(error))
                report["required_test_audit"] = audit
                counts["audit_" + audit["verdict"]] += 1
        reports.append(report)
    save(run / "comparison.json", dict(summary=counts, trials=reports))
    print(json.dumps(counts, indent=2))
    return 2 if counts["replay_scored"] < counts["tasks"] else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    setup = actions.add_parser("prepare")
    setup.add_argument("--source-run", type=Path, required=True)
    setup.add_argument("--recovery-run", type=Path, action="append", default=[])
    setup.add_argument("--previous-replay", type=Path)
    setup.add_argument("--tasks-root", type=Path)
    launch = actions.add_parser("run")
    launch.add_argument("--concurrency", type=int)
    launch.add_argument("--image-registry")
    launch.add_argument("--no-telegram", action="store_true")
    for action in (setup, launch, actions.add_parser("compare")):
        action.add_argument("run_dir", type=Path)
    args = parser.parse_args(argv)
    run = args.run_dir.resolve()
    try:
        if args.action == "prepare":
            prepare(args.source_run.resolve(), run, [d.resolve() for d in args.recovery_run],
                    args.previous_replay, args.tasks_root)
            return 0
        if args.action == "run":
            validate_inputs(run)
            run_wave.run(run, args.image_registry, concurrency=args.concurrency,
                         telegram=not args.no_telegram)
        return compare(run)
    except (OSError, ValueError, RuntimeError, KeyError, ConfigError, subprocess.TimeoutExpired) as error:
        parser.error(str(error))
