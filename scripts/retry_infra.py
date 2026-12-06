#!/usr/bin/env python3
"""Prepare and run serial retries of Harbor failures before agent execution."""

import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchlib import harbor, manifest, receipts

ENVIRONMENTS = {
    "docker": "from harbor.environments.docker.docker import DockerEnvironment as Environment",
    "podman": "from harbor.environments.podman import PodmanEnvironment as Environment",
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def prepare(source, output, trials, confirmed):
    """Preserve the manifest identity and change only Harbor's output path."""
    entries = manifest.read_manifest(source / "manifest.jsonl")
    by_trial = {entry["output_dir"]: entry for entry in entries}
    selected = set(trials) | confirmed.keys()
    if not selected:
        raise ValueError("select trials from the source manifest")
    if unknown := selected - by_trial.keys():
        raise ValueError(f"trials absent from the source manifest: {sorted(unknown)}")
    if set(trials) & confirmed.keys():
        raise ValueError("select each trial with either --trial or --confirm-pre-agent")
    original = read_json(source / "receipt.json")
    if not original.get("resolved_model") or not original.get("sampling_fingerprint"):
        raise ValueError("source receipt must pin the model and sampling fingerprint")

    commands = {}
    for line in (source / "run_commands.sh").read_text(encoding="utf-8").splitlines():
        if line.startswith("harbor run "):
            argv = shlex.split(line)
            jobs = Path(argv[argv.index("--jobs-dir") + 1]).resolve()
            if jobs in commands:
                raise ValueError(f"multiple commands for {jobs}")
            commands[jobs] = argv

    plan = []
    for trial, entry in by_trial.items():
        if trial not in selected:
            continue
        jobs = source / "jobs" / trial
        argv = commands.get(jobs)
        if argv is None or Path(argv[argv.index("-p") + 1]).name != entry["task_id"]:
            raise ValueError(f"{trial}: no matching rendered command")
        engine = argv[argv.index("-e") + 1]
        if engine not in ENVIRONMENTS:
            raise ValueError(f"{trial}: unsupported Harbor environment {engine}")

        result = harbor.find_result(jobs)
        if result is None:
            evidence = confirmed.get(trial)
            if evidence is None or not evidence.is_file():
                raise ValueError(f"{trial}: review the failure log and use --confirm-pre-agent")
        else:
            data = read_json(result)
            later_phases = ("agent_execution", "agent_result", "verifier", "verifier_result")
            if (not data.get("finished_at") or not data.get("exception_info")
                    or any(data.get(field, False) is not None for field in later_phases)):
                raise ValueError(f"{trial}: result does not establish a pre-agent failure")
            evidence = result
        argv[argv.index("--jobs-dir") + 1] = str(output / "jobs" / trial)
        plan.append({"entry": entry, "evidence": str(evidence), "argv": argv})

    output.mkdir(parents=True)
    manifest.write_manifest([row["entry"] for row in plan], output / "manifest.jsonl")
    receipts.write_receipt(original, output / "original-receipt.json")
    (output / "plan.json").write_text(
        json.dumps({"source_run": str(source), "trials": plan}, indent=2) + "\n",
        encoding="utf-8",
    )
    launch = [sys.executable, str(Path(__file__).resolve()), "run", "--run-dir", str(output)]
    (output / "launch.sh").write_text(
        "#!/usr/bin/env bash\n"
        f"cd {shlex.quote(str(ROOT))} || exit\n"
        f"exec {harbor.command_string(launch)}\n",
        encoding="utf-8",
    )
    print(f"Prepared {len(plan)} retries. Review {output / 'plan.json'}")


def preflight(output, plan):
    original = read_json(output / "original-receipt.json")
    live = receipts.build_receipt({
        "base_url": original["base_url"],
        "model": original["resolved_model"],
        "sampling": original["sampling"],
    })
    if problems := receipts.check_recovery_receipt(live, original):
        raise ValueError(", ".join(problems))

    harbor_path = shutil.which("harbor")
    if harbor_path is None:
        raise ValueError("Harbor 0.27 is required on PATH")
    harbor_python = Path(harbor_path).resolve().with_name("python")
    commands = [row["argv"] for row in plan]
    engines = {argv[argv.index("-e") + 1] for argv in commands}
    for engine in sorted(engines):
        probe = (ENVIRONMENTS[engine]
                 + "; raise SystemExit(not Environment._egress_control_kernel_support())")
        completed = subprocess.run([harbor_python, "-c", probe], timeout=40)
        if completed.returncode:
            raise ValueError(f"{engine}: Harbor egress capability probe failed")
        print(f"{engine}: Harbor egress capability probe passed")
    return live


def run(output, plan, live):
    # Reserve the output once, including after a partial or interrupted run.
    (output / "jobs").mkdir()
    (output / "logs").mkdir()
    receipts.write_receipt(live, output / "receipt.json")
    env = dict(os.environ, PODMAN_COMPOSE_WARNING_LOGS="false")
    outcomes = []
    with (output / "attempts.jsonl").open("x", encoding="utf-8", buffering=1) as journal:
        for row in plan:
            entry, argv = row["entry"], row["argv"]
            trial = entry["output_dir"]
            log = output / "logs" / f"{trial.replace('/', '--')}.log"
            attempt = {**entry, "log": str(log.relative_to(output)), "reward": None}
            print(f"Retrying {trial}", flush=True)
            try:
                with log.open("x", encoding="utf-8") as stream:
                    completed = subprocess.run(
                        ["timeout", "--signal=INT", "--kill-after=90s", "4h", *argv],
                        cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=stream,
                        stderr=subprocess.STDOUT,
                    )
                attempt["returncode"] = completed.returncode
                result = harbor.find_result(output / "jobs" / trial)
                if result is None:
                    attempt["error"] = "missing trial result"
                else:
                    attempt["result_path"] = str(result.relative_to(output))
                    parsed = harbor.parse_trial_result(result)
                    attempt["exception"] = parsed["exception"]
                    if completed.returncode == 0 and not parsed["exception"]:
                        attempt["reward"] = parsed["reward"]
            except (OSError, harbor.ResultAmbiguousError, json.JSONDecodeError) as error:
                attempt["error"] = str(error)
            journal.write(json.dumps(attempt) + "\n")
            outcomes.append(attempt)
    summary = harbor.scorecard(outcomes)
    (output / "results.json").write_text(
        json.dumps({"summary": summary, "trials": outcomes}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2))
    return 2 if summary["n_infra_errors"] else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    setup = sub.add_parser("prepare", help="stage a fresh, reviewable retry plan")
    setup.add_argument("--source-run", type=Path, required=True)
    setup.add_argument("--trial", action="append", default=[], metavar="TASK/tN",
                       help="retry a trial with a recorded pre-agent failure")
    setup.add_argument("--confirm-pre-agent", action="append", default=[],
                       metavar="TASK/tN=LOG", help="log evidence for a trial without a result")
    check = sub.add_parser("check", help="check the endpoint and Harbor egress capability")
    launch = sub.add_parser("run", help="execute the reviewed plan serially")
    for command in (setup, check, launch):
        command.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    output = args.run_dir.resolve()
    try:
        if args.command == "prepare":
            confirmed = {key: Path(log).resolve() for key, log in
                         (arg.split("=", 1) for arg in args.confirm_pre_agent)}
            prepare(args.source_run.resolve(), output, args.trial, confirmed)
            return 0
        plan = read_json(output / "plan.json")["trials"]
        live = preflight(output, plan)
        if args.command == "run":
            return run(output, plan, live)
        print("Endpoint matches the original receipt.")
        return 0
    except (OSError, ValueError, subprocess.TimeoutExpired, harbor.ResultAmbiguousError) as error:
        print(f"retry_infra: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
