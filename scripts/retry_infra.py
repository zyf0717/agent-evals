#!/usr/bin/env python3
"""Prepare and run serial retries of Harbor failures before agent execution."""

import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchlib import harbor, manifest, model_relay, receipts


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def prepare(source, output, trials, confirmed, *, relay_image=None):
    """Preserve the manifest identity and optionally route the model over a relay."""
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
    if relay_image:
        model_relay.upstream(original.get("base_url", ""))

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
        require_docker(argv, trial)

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
        if relay_image:
            endpoint = f"base_url={original['base_url']}"
            if endpoint not in argv or "--allow-agent-host" not in argv:
                raise ValueError(f"{trial}: model relay requires a direct model route in the source command")
            argv[argv.index(endpoint)] = f"base_url={model_relay.BASE_URL}"
            argv[argv.index("--allow-agent-host") + 1] = model_relay.LOOPBACK
            argv.extend(["--extra-docker-compose", str(output / "model-compose.json")])
        plan.append({"entry": entry, "evidence": str(evidence), "argv": argv})

    output.mkdir(parents=True)
    manifest.write_manifest([row["entry"] for row in plan], output / "manifest.jsonl")
    receipts.write_receipt(original, output / "original-receipt.json")
    settings = {"source_run": str(source), "trials": plan}
    if relay_image:
        settings["relay_image"] = relay_image
    (output / "plan.json").write_text(
        json.dumps(settings, indent=2) + "\n",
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


def require_docker(argv, trial):
    if argv[argv.index("-e") + 1] != "docker":
        raise ValueError(f"{trial}: infrastructure retries require a Docker source trial")


def preflight(output, plan, *, relay_image=None):
    for row in plan:
        require_docker(row["argv"], row["entry"]["output_dir"])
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
    probe = (
        "from harbor.environments.docker.docker import DockerEnvironment; "
        "raise SystemExit(not DockerEnvironment._egress_control_kernel_support())"
    )
    completed = subprocess.run([harbor_python, "-c", probe], timeout=40)
    if completed.returncode:
        raise ValueError("docker: Harbor egress capability probe failed")
    print("docker: Harbor egress capability probe passed")
    if relay_image:
        model_relay.upstream(live["base_url"])
        if not shutil.which("socat"):
            raise ValueError("socat is required for the model relay")
        image = subprocess.run(["docker", "image", "inspect", "--", relay_image],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        if image.returncode:
            raise ValueError(f"Docker relay image is unavailable locally: {relay_image}")
    return live


def run(output, plan, live, *, relay_image=None):
    # Reserve the output once, including after a partial or interrupted run.
    (output / "jobs").mkdir()
    relay = model_relay.listen(live["base_url"]) if relay_image else nullcontext()
    with relay as socket:
        if relay_image:
            model_relay.write_overlay(output / "model-compose.json", relay_image, socket)
        return run_trials(output, plan, live)


def run_trials(output, plan, live):
    (output / "logs").mkdir()
    receipts.write_receipt(live, output / "receipt.json")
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
                        cwd=ROOT, stdin=subprocess.DEVNULL, stdout=stream,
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
    setup.add_argument("--relay-image", help="route model traffic through a local Docker Python relay image")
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
            prepare(args.source_run.resolve(), output, args.trial, confirmed, relay_image=args.relay_image)
            return 0
        settings = read_json(output / "plan.json")
        plan, relay_image = settings["trials"], settings.get("relay_image")
        live = preflight(output, plan, relay_image=relay_image)
        if args.command == "run":
            return run(output, plan, live, relay_image=relay_image)
        print("Endpoint matches the original receipt.")
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired, harbor.ResultAmbiguousError) as error:
        print(f"retry_infra: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
