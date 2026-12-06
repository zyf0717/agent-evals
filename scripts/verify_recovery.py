#!/usr/bin/env python3
"""Run one recovery task at a time and grade its captured patch in a fresh trial."""

import argparse
import ast
from collections import Counter
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchlib import config, harbor, manifest, receipts


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def event(message):
    print(datetime.now().astimezone().isoformat(timespec="seconds"), message, flush=True)


def inspect_receipt(model, original):
    live = receipts.build_receipt(model)
    problems = receipts.check_recovery_receipt(live, original)
    if problems:
        raise RuntimeError("; ".join(problems))
    return live


def write_overlay(output, relay_image, socket):
    def bind(source, target):
        return {"type": "bind", "source": str(source), "target": target, "read_only": True,
                "bind": {"create_host_path": False}}

    constraints = output / "constraints.txt"
    constraints.write_text("litellm==1.108.18\n")
    target = "/etc/harbor-recovery/constraints.txt"
    overlay = output / "model-compose.json"
    save(overlay, {"services": {
        "main": {
            "depends_on": {"halogen-relay": {"condition": "service_healthy"}},
            "environment": {"UV_CONSTRAINT": target},
            "volumes": [bind(constraints, target)],
        },
        "halogen-relay": {
            "image": relay_image,
            "pull_policy": "never",
            "entrypoint": ["/usr/local/bin/python3", "-u", "/opt/halogen-relay.py"],
            "user": f"{os.getuid()}:{os.getgid()}",
            "read_only": True,
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "volumes": [bind(ROOT / "scripts/halogen_relay.py", "/opt/halogen-relay.py"),
                        bind(socket, "/run/halogen.sock")],
            "healthcheck": {
                "test": ["CMD", "python3", "-c",
                         "import urllib.request; "
                         "urllib.request.urlopen('http://127.0.0.1:1234/v1/models', timeout=3)"],
                "interval": "1s",
                "retries": 10,
            },
        },
    }})
    return overlay


def required_tests(task):
    settings = json.loads((task / "tests/config.json").read_text())
    names = set()
    for key in ("fail_to_pass", "pass_to_pass"):
        value = settings[key]
        names.update(ast.literal_eval(value) if isinstance(value, str) else value)
    return names


def replay_verdict(result, required):
    grade = harbor.parse_trial_result(result)
    if grade["exception"] or grade["reward"] not in (0, 1):
        raise RuntimeError(f"verifier produced no clean grade: {grade}")
    report = json.loads((result.parent / "verifier/output.json").read_text())
    status = {test["name"]: test["status"] for test in report["tests"]}
    missing = sorted(name for name in required if status.get(name) not in {"PASSED", "FAILED"})
    if missing:
        raise RuntimeError(f"incomplete required test report ({len(missing)} missing); first: {missing[0]}")
    failed = sorted(name for name in required if status[name] == "FAILED")
    if bool(failed) == bool(grade["reward"]):
        raise RuntimeError("verifier reward disagrees with the required test report")
    return {"verdict": "failed" if failed else "passed", "required_tests": len(required),
            "failed_tests": failed}


def run_trial(args, directory, timeout):
    directory.mkdir(parents=True)
    args = [*args, "--jobs-dir", str(directory)]
    save(directory / "argv.json", args)
    with (directory / "runner.log").open("w") as log:
        completed = subprocess.run(["timeout", "--signal=INT", "--kill-after=60s", str(timeout), *args],
                                   stdout=log, stderr=subprocess.STDOUT)
    result = harbor.find_result(directory)
    if completed.returncode or result is None:
        raise RuntimeError(f"Harbor exit {completed.returncode}, result {result}; see {directory / 'runner.log'}")
    return result


def run_task(row, entry, output, model, bench, overlay):
    task_id = entry["task_id"]
    protocol = bench["protocol"]
    task = Path(protocol["tasks_root"]) / task_id
    spec = tomllib.loads((task / "task.toml").read_text())
    required = required_tests(task)
    if not required:
        raise RuntimeError("task has no declared required tests")
    memory = row["memory_mb"]
    budget = int(spec["agent"]["timeout_sec"] * protocol["agent_timeout_multiplier"])
    verifier_multiplier = row.get("verifier_timeout_multiplier", 1)
    verify_timeout = int(spec["verifier"]["timeout_sec"] * verifier_multiplier) + 1800
    resources = ["--override-memory-mb", str(memory)] if memory is not None else []
    verify = [*resources, "--verifier-timeout-multiplier", str(verifier_multiplier)]
    if row.get("serial_go"):
        flags = spec["verifier"].get("env", {}).get("GOFLAGS", "")
        verify += ["--ve", "GOFLAGS=" + f"{flags} -p=1".strip()]
    common = ["harbor", "run", "-p", str(task), "-e", "docker", "-n", "1"]
    trial = entry["output_dir"]

    event(f"ORACLE_START {task_id}")
    oracle = run_trial([*common, "-a", "oracle", *verify], output / "oracle" / trial, verify_timeout)
    if replay_verdict(oracle, required)["verdict"] != "passed":
        raise RuntimeError("the reference solution failed its control")
    event(f"NOP_START {task_id}")
    nop = run_trial([*common, "-a", "nop", *verify], output / "nop" / trial, verify_timeout)
    if harbor.parse_trial_result(nop) != {"reward": 0, "exception": None}:
        raise RuntimeError("the empty-patch control did not produce reward 0")

    attempt_dir = output / "attempts" / trial
    attempt_protocol = {**protocol, "allow_agent_host": "127.0.0.1",
                        "task_memory_mb": {task_id: memory},
                        "agent_timeout_multiplier": (budget + 90) / spec["agent"]["timeout_sec"]}
    args = harbor.build_run_command(entry, {**model, "base_url": "http://127.0.0.1:1234/v1"},
                                    {**bench, "protocol": attempt_protocol}, output / "attempts")
    args[args.index("-a") + 1] = "recovery_agents:CaptureMiniSweAgent"
    jobs_index = args.index("--jobs-dir")
    del args[jobs_index:jobs_index + 2]
    args += ["--disable-verification", "--extra-docker-compose", str(overlay),
             "--ak", f"agent_budget={budget}", "--artifact",
             "/root/.local/share/uv/tools/mini-swe-agent/uv-receipt.toml"]
    if row.get("serial_go"):
        flags = spec["agent"].get("env", {}).get("GOFLAGS", "")
        args += ["--ae", "GOFLAGS=" + f"{flags} -p=1".strip()]
    event(f"AGENT_START {task_id}")
    attempt = run_trial(args, attempt_dir, budget + 1800)
    agent = harbor.parse_trial_result(attempt)
    patch = attempt.parent / "agent/model.patch"
    if not patch.is_file() or (agent["exception"] and patch.stat().st_size == 0):
        raise RuntimeError(f"no usable patch captured: {agent['exception']}")
    event(f"REPLAY_START {task_id}")
    replay = run_trial([*common, "-a", "recovery_agents:ExactReplayAgent",
                        "--ak", f"patch_path={patch}", *verify],
                       output / "replays" / trial, verify_timeout)
    verdict = replay_verdict(replay, required)
    verdict["replay_result"] = str(replay)
    verdict["agent_exception"] = agent["exception"]
    if verdict["verdict"] == "failed" and agent["exception"]:
        verdict["verdict"] = "inconclusive"
    return verdict


def run_serial(tasks, entries, output, model, bench, overlay):
    results = []
    for row, entry in zip(tasks, entries, strict=True):
        task_id = entry["task_id"]
        memory = row.get("memory_mb", harbor.task_memory_mb(bench["protocol"], task_id))
        event(f"TASK_START {task_id}")
        try:
            result = run_task({**row, "memory_mb": memory}, entry, output, model, bench, overlay)
        except (OSError, RuntimeError, ValueError, KeyError, harbor.ResultAmbiguousError) as error:
            result = {"verdict": "inconclusive", "reason": str(error)}
        result.update(task_id=task_id, memory_override_mb=memory,
                      verifier_timeout_multiplier=row.get("verifier_timeout_multiplier", 1),
                      serial_go=row.get("serial_go", False))
        results.append(result)
        save(output / "results.json", results)
        event(f"TASK_END {task_id} {result['verdict']} {result.get('reason', '')}")
    event(f"QUEUE_DONE {dict(Counter(row['verdict'] for row in results))}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--original-receipt", type=Path, required=True)
    parser.add_argument("--relay-image", required=True)
    args = parser.parse_args()
    tasks = json.loads(args.plan.read_text())
    model = config.validate_model_config(config.load(ROOT / "configs/halogen-flash-next.json"))
    bench = config.validate_bench_config(config.load(ROOT / "configs/swe-bench-pro-v2.json"))
    receipt = inspect_receipt(model, json.loads(args.original_receipt.read_text()))
    model["resolved_model"] = receipt["resolved_model"]
    output = args.run_dir.resolve()
    entries = [manifest.build_manifest([row["task_id"]], 1, output.name)[0] for row in tasks]
    if not entries or len({entry["task_id"] for entry in entries}) != len(entries):
        parser.error("plan requires distinct task IDs")
    output.mkdir(parents=True)
    manifest.write_manifest(entries, output / "manifest.jsonl")
    save(output / "plan.json", tasks)
    save(output / "receipt.json", receipt)
    os.environ["PYTHONPATH"] = str(ROOT / "scripts")
    socket = Path(f"/run/user/{os.getuid()}/halogen-recovery-{os.getpid()}.sock")
    overlay = write_overlay(output, args.relay_image, socket)
    with subprocess.Popen(["socat", f"UNIX-LISTEN:{socket},fork,mode=0600", "TCP:127.0.0.1:1234"]) as relay:
        try:
            for _ in range(20):
                if socket.is_socket() or relay.poll() is not None:
                    break
                time.sleep(0.25)
            if not socket.is_socket():
                raise RuntimeError("Halogen Unix-socket relay failed to start")
            run_serial(tasks, entries, output, model, bench, overlay)
        finally:
            relay.terminate()


if __name__ == "__main__":
    main()
