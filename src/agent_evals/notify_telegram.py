"""Report completed Harbor trials in Telegram or print a local preview."""

import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import fcntl
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .aggregate_hard51 import rate, read_json, read_jsonl, time_window
from .harbor import scorecard
from .manifest import read_manifest
from .metrics import read_trials, response_records
from .telemetry import latencies, match_strata_requests, optional_snapshot


def attempt_key(row):
    return f"{row['task_id']}/t{row['trial']}"


def outcome(row):
    reward = row.get("reward")
    if reward is None or row.get("status", "scored") != "scored":
        return "infra"
    return "passed" if reward >= 1 else "failed"


def duration(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes}m {seconds:02d}s"


def task_name(task_id):
    name = task_id.split("__", 1)[-1]
    match = re.match(r"(.+?)-([0-9a-f]{7})[0-9a-f]{33}", name)
    return f"{match[1]} {match[2]}" if match else name


def task_metrics(run, row):
    if not row.get("result_path"):
        return None, None, []
    path = run / row["result_path"]
    result = read_json(path)
    window = time_window(result)
    return window, time_window(result.get("agent_execution")), list(response_records(path))


def queue_waits(run, trial, execution, responses):
    request_path = run / "native-requests.jsonl"
    event_path = run / "native-events.jsonl"
    if not execution or not responses or not (request_path.is_file() and event_path.is_file()):
        return []
    # Restrict the join to this trial's agent lifetime. A native record can
    # describe the other worker's request even when its timestamp overlaps.
    events = defaultdict(dict)
    for row in read_jsonl(event_path):
        if execution[0] <= row["at"] <= execution[1]:
            events[row["request_id"]][row["event"]] = row["at"]
    records = (row for row in read_jsonl(request_path) if row["id"] in events)
    matches = match_strata_requests(
        ((trial, execution, response, observed_at, tool_seconds)
         for response, observed_at, tool_seconds in responses),
        records, events,
    )
    waits = [wait for _, _, wait in matches]
    return waits if len(waits) == len(responses) else []


def message(run, label, total, row, counts, baseline=None):
    status = outcome(row)
    icon = {"passed": "✅", "failed": "❌", "infra": "⚠️"}[status]
    task = task_name(row["task_id"])
    wall = row.get("elapsed_s")
    title = f"{label} · {counts.total()}/{total}"
    details = []
    try:
        window, execution, responses = task_metrics(run, row)
        if wall is None and window:
            wall = window[1] - window[0]
        if responses:
            generated = sum(response["timings"]["predicted_n"] for response, _, _ in responses)
            decode_ms = sum(response["timings"]["predicted_ms"] for response, _, _ in responses)
            speed = rate(generated * 1000, decode_ms)
            tokens = f"{generated / 1000:.1f}k" if generated >= 1000 else str(generated)
            text = f"Output · {tokens} generated"
            details.append(f"{text} · {speed:.0f} tok/s during decode" if speed is not None else text)
            waits = queue_waits(run, attempt_key(row), execution, responses)
            if waits:
                seconds = sum(waits)
                elapsed = f"{seconds:.1f}s" if seconds < 60 else duration(seconds)
                share = f" ({seconds / wall:.0%} of wall)" if wall else ""
                details.append(f"Queue · {elapsed} total{share} · p95 {latencies(waits)['p95']:.1f}s")
    except (OSError, ValueError, KeyError) as error:
        print(f"Optional metrics unavailable for {attempt_key(row)} ({type(error).__name__}).",
              file=sys.stderr, flush=True)

    line = f"{icon} {task}"
    if row["trial"] != 1:
        line += f" t{row['trial']}"
    if wall is not None:
        line += f" · {duration(wall)}"
    if status == "infra":
        line += f" · {row.get('exception') or 'infrastructure error'}"
    if baseline is not None and baseline.reward is not None:
        verdict = "passed" if baseline.reward >= 1 else "failed"
        if verdict != status:
            line += f" · serial {verdict}"

    totals = f"Run total · {counts['passed']} passed · {counts['failed']} failed"
    if counts["infra"]:
        totals += f" · {counts['infra']} infra"
    return "\n".join((title, line, *details, totals))


def reviewed_attempts(run):
    reviews = optional_snapshot(run, "reviewed-verdicts.json") or []
    return {attempt_key(row): row for row in reviews}


def apply_review(run, row, reviews):
    review = reviews.get(attempt_key(row))
    if review and row.get("result_path") and (run / row["result_path"]).resolve() == Path(review["result"]).resolve():
        return {**row, "status": "scored", "reward": review["reward"]}
    return row


def reconcile_results(run, results, reviews):
    if not reviews or not results.is_file():
        return
    data = read_json(results)
    trials = [apply_review(run, row, reviews) for row in data["trials"]]
    if trials == data["trials"]:
        return
    data.update(trials=trials, summary=scorecard(trials))
    staging = results.with_suffix(".reviewed.tmp")
    staging.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    staging.chmod(results.stat().st_mode & 0o777)
    staging.replace(results)


def identity(run, label):
    metadata = optional_snapshot(run, "run.json")
    total = len(read_manifest(run / "manifest.jsonl"))
    if label is None:
        name = "HARD-51" if run.name.startswith("hard51") else run.name
        drafting = metadata.get("drafting") or metadata.get("model_slug")
        if drafting == "dflash2":
            drafting = "DFlash2"
        effort = metadata.get("reasoning_effort") or metadata.get("effort")
        model = " ".join(part for part in (drafting, effort) if part)
        label = f"{name} · {model}" if model else name
    wave = optional_snapshot(run, "wave.json")
    workers = wave.get("concurrency", metadata.get("concurrency", 1))
    if workers > 1:
        label += f" · {workers} workers"
    return label, total, metadata.get("unit")


def unit_active(unit, invocation):
    if not unit.endswith(".service"):
        unit += ".service"
    result = subprocess.run(["systemctl", "--user", "show", "-p", "ActiveState", "-p", "InvocationID", "--", unit],
                            check=True, capture_output=True, text=True, timeout=5)
    fields = dict(line.split("=", 1) for line in result.stdout.splitlines())
    return ((not invocation or fields["InvocationID"] == invocation)
            and fields["ActiveState"] in {"active", "activating", "deactivating", "reloading"})


def bot_token(settings_path, settings):
    config = settings.get("telegram_config")
    if config:
        config = settings_path.parent / Path(config).expanduser()
        return read_json(config)["channels"]["telegram"]["botToken"]
    return os.environ["TELEGRAM_BOT_TOKEN"]


def send_message(token, chat_id, text):
    request = Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps({"chat_id": chat_id, "text": text}).encode(),
        headers={"Content-Type": "application/json"},
    )
    delay = 5
    while True:
        try:
            with urlopen(request, timeout=15) as response:
                reply = json.load(response)
            if reply.get("ok") and reply.get("result", {}).get("message_id"):
                return reply["result"]["message_id"]
            print("Telegram acknowledgment missing. Retrying.", flush=True)
        except HTTPError as error:
            if error.code != 429 and not 500 <= error.code < 600:
                raise RuntimeError(f"Telegram rejected the message (HTTP {error.code})") from None
            print(f"Telegram HTTP {error.code}. Retrying.", flush=True)
        except (ValueError, HTTPException, OSError) as error:
            print(f"Telegram delivery failed ({type(error).__name__}). Retrying.", flush=True)
        time.sleep(delay)
        delay = min(delay * 2, 60)


@contextmanager
def lock_checkpoint(path):
    with path.with_suffix(path.suffix + ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("another notifier is using this checkpoint") from None
        yield


def checkpoint(path, offset, *, early_exit=False):
    staging = path.with_suffix(path.suffix + ".tmp")
    payload = {"offset": offset}
    if early_exit:
        payload["early_exit"] = True
    staging.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    staging.replace(path)


def watch(run, state, label, total, baselines, deliver, active=None):
    journal = run / "attempts.jsonl"
    results = run / "results.json"
    saved = read_json(state) if state.is_file() else {"offset": 0}
    offset = saved["offset"]

    def early_exit(count):
        if not saved.get("early_exit") or offset != saved["offset"]:
            deliver(f"{label} · RUN ENDED EARLY\n{count}/{total} attempts recorded.")
            checkpoint(state, offset, early_exit=True)

    while not journal.is_file():
        if offset or results.is_file():
            raise ValueError("the attempt journal is missing")
        if active and not active():
            early_exit(0)
            return
        time.sleep(5)

    reviews = reviewed_attempts(run)
    with journal.open("rb") as stream:
        history = stream.read(offset)
        if len(history) != offset or (history and not history.endswith(b"\n")):
            raise ValueError("attempt journal no longer matches the saved checkpoint")
        counts = Counter(outcome(apply_review(run, json.loads(line), reviews)) for line in history.splitlines())
        print(f"Watching {run.name} after {counts.total()} attempts.", flush=True)
        while True:
            finished = not active() if active else results.is_file()
            while (line := stream.readline()).endswith(b"\n"):
                row = apply_review(run, json.loads(line), reviews)
                counts[outcome(row)] += 1
                if not row.get("reused"):
                    delivery = deliver(message(run, label, total, row, counts, baselines.get(attempt_key(row))))
                    print(f"Attempt {counts.total()}: Telegram acknowledged ({delivery}).", flush=True)
                offset = stream.tell()
                checkpoint(state, offset)
            stream.seek(offset)
            if finished:
                reconcile_results(run, results, reviews)
                if counts.total() < total:
                    early_exit(counts.total())
                return
            time.sleep(5)


def preview(run, label, total, baselines):
    reviews = reviewed_attempts(run)
    counts = Counter()
    latest = None
    for entry in read_jsonl(run / "attempts.jsonl"):
        row = apply_review(run, entry, reviews)
        counts[outcome(row)] += 1
        if not row.get("reused"):
            latest = row, counts.copy()
    if latest is None:
        raise ValueError("no new trial attempts to preview")
    row, counts = latest
    return message(run, label, total, row, counts, baselines.get(attempt_key(row)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--settings", type=Path, help="delivery settings JSON with chat_id")
    parser.add_argument("--state", type=Path, help="checkpoint file (default RUN_DIR/telegram-progress.json)")
    parser.add_argument("--unit", help="watch the runner's user systemd unit (default from run.json)")
    parser.add_argument("--label", help="override the run label in alerts")
    parser.add_argument("--serial-baseline", type=Path, help="optional serial run directory for the same trials")
    parser.add_argument("--preview", action="store_true", help="print the latest trial alert locally")
    args = parser.parse_args(argv)
    if not args.preview and not args.settings:
        parser.error("--settings is required for Telegram delivery")

    run = args.run_dir.resolve()
    try:
        label, total, recorded_unit = identity(run, args.label)
        baselines = {trial.key: trial for trial in read_trials(args.serial_baseline)} if args.serial_baseline else {}
        if args.preview:
            print(preview(run, label, total, baselines))
            return 0
        settings = read_json(args.settings)
        token = bot_token(args.settings, settings)
        chat_id = settings["chat_id"]
        unit = args.unit or recorded_unit
        invocation = settings.get("invocation_id")
        state = args.state or run / "telegram-progress.json"
        with lock_checkpoint(state):
            watch(run, state, label, total, baselines, lambda text: send_message(token, chat_id, text),
                  (lambda: unit_active(unit, invocation)) if unit else None)
    except KeyError as error:
        parser.error(f"missing required field or environment variable {error}")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
