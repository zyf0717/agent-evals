"""Report completed Harbor trials in Telegram or print a local preview."""

import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import fcntl
from http.client import HTTPException
from itertools import islice, pairwise
import json
from math import isfinite
import os
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from . import harbor, receipts
from .aggregate_hard51 import rate, read_json, read_jsonl, time_window, timestamp
from .manifest import read_manifest
from .metrics import message_responses, read_starts, read_trajectory
from .telemetry import (
    endpoint_counters, engine_completions, latencies, match_strata_requests, matched_completions, optional_snapshot,
)


SEPARATE_PREFILL = {"basalt", "basalt-ada", "strata"}


def attempt_key(row):
    return f"{row['task_id']}/t{row['trial']}"


def in_run_reward(run, reward, result_path):
    """Display a binary verifier result even when the attempt is unscored."""
    if reward is not None or not result_path:
        return reward
    try:
        raw = harbor.parse_trial_result(run / result_path)["reward"]
    except (OSError, ValueError, AttributeError):
        return None
    return raw if type(raw) in (int, float) and raw in (0, 1) else None


def outcome(run, row):
    reward = in_run_reward(run, harbor.recorded_reward(row), row.get("result_path"))
    if reward is None:
        return "infra"
    return "passed" if reward >= 1 else "failed"


def duration(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    prefix = f"{hours}h " if hours else ""
    return f"{prefix}{minutes}m {seconds:02d}s"


def short_duration(seconds):
    return f"{seconds:.1f}s" if seconds < 60 else duration(seconds)


def task_name(task_id):
    name = task_id.split("__", 1)[-1]
    match = re.match(r"(.+?)-([0-9a-f]{7})[0-9a-f]{33}", name)
    return f"{match[1]} {match[2]}" if match else name


def is_replay(run):
    return optional_snapshot(run, "run.json").get("agent") == harbor.EXACT_REPLAY_AGENT


def worker_count(run, metadata):
    return optional_snapshot(run, "wave.json").get("concurrency", metadata.get("concurrency", 1))


def run_config(run, receipt=None):
    if receipt is None:
        receipt = optional_snapshot(run, "receipt.json")
    metadata = optional_snapshot(run, "run.json")
    health = receipt.get("health") or {}
    workers = worker_count(run, metadata)
    slots = metadata.get("serving_slots") or health.get("sessions") or health.get("slots")
    service = "Crucible" if receipt.get("crucible_version") else (health.get("service") or "").capitalize()
    if not service and (receipt.get("resolved_model") or "").startswith("halogen-"):
        service = "Halogen"
    engine = metadata.get("engine") or service
    if service and engine == service and (version := receipts.health_version(receipt)):
        engine = f"{service} {version}"
    # Older Strata runs recorded only the version in run.json.
    if service and engine[0].isdigit():
        engine = f"{service} {engine}"
    return engine, slots, workers


def run_details(engine, slots, workers):
    parts = [engine] if engine else []
    if slots is not None:
        parts.append(f"{slots} slot{'s' if slots != 1 else ''}")
    parts.append(f"{workers} worker{'s' if workers != 1 else ''}")
    return " · ".join(parts)


def replay_message(run, label, total):
    inputs = read_json(run / "inputs.json")
    metadata = optional_snapshot(run, "run.json")
    source = Path(metadata.get("source_run", run))
    reviews = reviewed_attempts(run)
    rows = [apply_review(run, row, reviews) for row in read_jsonl(run / "attempts.jsonl")]
    if (len(rows) != total or len(inputs) != total
            or {attempt_key(row) for row in rows} != inputs.keys()):
        raise ValueError("expected one complete replay set matching inputs.json")

    repeated = len({row["task_id"] for row in rows}) < total
    original, replay = Counter(), Counter()
    lost, gained, unscored = [], [], []
    for row in rows:
        entry = inputs[attempt_key(row)]
        origin = source.parent / entry.get("source_run", source.name)
        before = in_run_reward(origin, entry["source_reward"], entry.get("source_result"))
        after = harbor.recorded_reward(row)
        original[before] += 1
        replay[after] += 1
        name = task_name(row["task_id"])
        if repeated:
            name += f" t{row['trial']}"
        if before is None or after is None:
            unscored.append(name)
        elif before != after:
            changes = lost if before else gained
            changes.append(name)

    workers = worker_count(run, metadata)
    lines = [f"{label} · {workers} workers" if workers > 1 else label]
    for title, counts, missing in (("In-run", original, "infra"), ("Replay", replay, "unscored")):
        line = f"{title} · {counts[1]}/{total} passed · {counts[0]} failed"
        if counts[None]:
            line += f" · {counts[None]} {missing}"
        lines.append(line)
    if not lost and not gained:
        lines.append("No flips")
    details = []
    for direction, tasks in (("Pass → fail", lost), ("Fail → pass", gained), ("Unscored", unscored)):
        if tasks:
            details.append(f"{direction} ({len(tasks)}) · {', '.join(sorted(tasks))}")
    if details:
        lines.extend(["", *details])
    return "\n".join(lines)


def nonnegative(value):
    return type(value) in (int, float) and isfinite(value) and value >= 0


def endpoint_summary(run, receipt, slots, elapsed, live):
    baseline = next((path for path in (
        run / "metrics-before.json", run / "metrics-before.txt", run / "metrics-before.prom",
        run / "telemetry/metrics-before.prom", run / "telemetry/metrics-before.json",
    ) if path.is_file()), None)
    if not baseline:
        return None
    before, start_busy, epoch = endpoint_counters(baseline.read_text())
    if not nonnegative(before):
        return None
    if live:
        url = receipt.get("base_url") or ""
        if not url.startswith(("http://", "https://")):
            return None
        snapshot = receipts.http_get_text(receipts.api_base_to_root(url) + "/metrics", timeout=2)
    else:
        final = baseline.with_name("metrics-after" + baseline.suffix)
        if not final.is_file():
            return None
        snapshot = final.read_text()
    after, end_busy, end_epoch = endpoint_counters(snapshot)
    if not nonnegative(after) or epoch != end_epoch or after < before:
        return None
    line = f"Endpoint · {(after - before) / elapsed:.1f} tok/s"
    # Per-request clocks can overlap on engines with multiple slots.
    if slots == 1 and start_busy is not None and end_busy is not None:
        busy = (end_busy - start_busy) / elapsed
        if 0 <= busy <= 1:
            line += f" · {busy:.0%} busy (est.)"
    return line, after - before


def demand_key(run):
    meta = optional_snapshot(run, "run.json")
    model = meta.get("model_slug")
    effort = meta.get("reasoning_effort") or meta.get("effort")
    if model and effort and meta.get("agent") != harbor.EXACT_REPLAY_AGENT:
        return (meta.get("dataset"), meta.get("dataset_revision"), model.removesuffix("-nvfp4"),
                effort, meta.get("agent"), meta.get("agent_version"))


def trial_output(run, row):
    """Return measured output, zero for reuse, or None for unknown demand."""
    if row.get("reused") or row.get("replayed"):
        return 0
    # Verifier failures follow agent completion. Interrupted agents give only a lower bound.
    failure = row.get("failure_kind") or row.get("exception")
    if row.get("pre_agent") or failure not in (None, "verifier", "compiler_crash"):
        return None
    try:
        tokens = read_json(run / row["result_path"])["agent_result"]["n_output_tokens"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if nonnegative(tokens) and tokens > 0:
        return tokens


def task_demand(run, key):
    """Median output per task across matching sibling runs."""
    history = defaultdict(list)
    for journal in run.parent.glob("*/attempts.jsonl"):
        other = journal.parent
        try:
            if other == run or demand_key(other) != key:
                continue
            for row in read_jsonl(journal):
                if tokens := trial_output(other, row):
                    history[row["task_id"]].append(tokens)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return {task: median(values) for task, values in history.items()}


def estimate_remaining(run, done, active, generated, workers):
    """Return remaining output tokens and aggregate wall-clock tokens per second."""
    key = demand_key(run)
    if not key or not nonnegative(generated) or generated == 0:
        return None
    finished = []
    rates = []
    for row in done.values():
        tokens = trial_output(run, row)
        finished.append(tokens)
        wall = row.get("elapsed_s")
        if tokens and nonnegative(wall) and wall > 0:
            rates.append(tokens / wall)
    if not rates:
        return None

    demand = task_demand(run, key)
    if not demand:
        return None
    fallback = median(demand.values())
    pending = {e["output_dir"]: demand.get(e["task_id"], fallback)
               for e in read_manifest(run / "manifest.jsonl") if e["output_dir"] not in done}
    # Unknown finished output cannot safely be credited to active trials.
    in_flight = 0 if None in finished else max(0, generated - sum(finished))
    running = sum(pending[k] for k in pending.keys() & active)
    queued = sum(pending[k] for k in pending.keys() - active)
    left = round(queued + max(0, running - in_flight))
    if left:
        return left, median(rates) * min(workers, len(pending))


def run_progress(run, receipt, slots, workers, row, completed, total, live):
    starts = read_starts(run)
    if not starts:
        return
    if live:
        end = time.time()
    elif row.get("started_at") and nonnegative(row.get("elapsed_s")):
        end = timestamp(row["started_at"]) + row["elapsed_s"]
    else:
        return
    elapsed = end - min(starts.values())
    if elapsed <= 0:
        return
    line = f"Run · {duration(elapsed)} elapsed"
    remaining = total - completed
    if remaining:
        attempts = islice(read_jsonl(run / "attempts.jsonl"), completed)
        done = {attempt_key(entry): entry for entry in attempts}
        active = {key for key, at in starts.items() if at <= end and key not in done}
        yield f"{line} · {len(active)} active · {remaining} remaining"
        if not live:
            return
    else:
        yield line

    if endpoint := endpoint_summary(run, receipt, slots, elapsed, live):
        summary, generated = endpoint
        if remaining and (estimate := estimate_remaining(run, done, active, generated, workers)):
            left, speed = estimate
            eta = time.strftime("%H:%M %Z", time.localtime(end + left / speed))
            yield f"ETA (est.) · {eta} · {token_count(left)} left at {speed:.1f} tok/s"
        yield summary


def native_timings(run, trial, execution, responses, engine):
    if not execution or not responses:
        return [], None
    records = ((trial, execution, *record) for record in responses)
    directory = run / "telemetry"
    if engine in ("crucible", "gufo") and (directory / f"{engine}.jsonl").is_file():
        candidates = engine_completions(directory, engine, {})
        matched = matched_completions(run, records, engine, candidates)
        waits = [row["queue_s"] for row in matched if row.get("queue_s") is not None]
        prefill = [row["prefill_s"] for row in matched if row.get("prefill_s") is not None]
        return (waits if len(waits) == len(responses) else [],
                sum(prefill) if len(prefill) == len(responses) else None)

    request_path = run / "native-requests.jsonl"
    event_path = run / "native-events.jsonl"
    if not (request_path.is_file() and event_path.is_file()):
        return [], None
    # Restrict the join to this trial's agent lifetime. A native record can
    # describe the other worker's request even when its timestamp overlaps.
    events = defaultdict(dict)
    for row in read_jsonl(event_path):
        if execution[0] <= row["at"] <= execution[1]:
            events[row["request_id"]][row["event"]] = row["at"]
    requests = (row for row in read_jsonl(request_path) if row["id"] in events)
    matches = match_strata_requests(records, requests, events)
    waits = [wait for _, _, wait in matches]
    return (waits if len(waits) == len(responses) else []), None


def estimated_waits(responses):
    """Time from the last tool result to the next reply, less prefill and decode."""
    waits = []
    for (_, previous, _), (response, observed, tool) in pairwise(responses):
        if previous is None or observed is None or tool is None or tool < 0:
            continue
        timing = response["timings"]
        if timing.get("prompt_ms") is None or timing.get("predicted_ms") is None:
            continue
        work = (timing["prompt_ms"] + timing["predicted_ms"]) / 1000
        wait = observed - previous - tool - work
        if wait >= 0:
            waits.append(wait)
    return waits


def queue_summary(waits, wall, *, estimated=False):
    seconds = sum(waits)
    label = "Queue (est.)" if estimated else "Queue"
    share = f"{seconds / wall:.0%} {label.lower()}" if wall else None
    return share, f"{label} · {short_duration(seconds)} · p95 {latencies(waits)['p95']:.1f}s"


def token_count(tokens):
    if tokens >= 1_000_000:
        return f"{tokens / 1_000_000:.2f}M"
    return f"{tokens / 1000:.1f}k" if tokens >= 1000 else str(tokens)


def context_details(timings, context, health):
    if timings and all(t.get("cache_n") is not None and t.get("prompt_n") is not None for t in timings):
        inputs = [t["cache_n"] + t["prompt_n"] for t in timings]
        if peak := max(inputs):
            line = f"Peak input · {token_count(peak)}"
            capacity = health.get("max_context") or health.get("context")
            if capacity:
                line += f" / {token_count(capacity)} · {peak / capacity:.0%}"
            yield line
            cached = sum(t["cache_n"] for t in timings)
            yield f"Cache reuse · {cached / sum(inputs):.2%}"
    if context.get("n_compactions") is not None:
        yield f"Compactions · {context['n_compactions']}"
    drafted = accepted = 0
    for timing in timings:
        head = timing.get("speculation", {}).get("head", {})
        offered = head.get("drafted", timing.get("draft_n"))
        kept = head.get("accepted", timing.get("draft_n_accepted"))
        if offered is not None and kept is not None:
            drafted += offered
            accepted += kept
    if drafted:
        yield f"Draft acceptance · {accepted / drafted:.1%}"


def output_details(timings, wall):
    if not timings or any(t.get("predicted_n") is None for t in timings):
        return None, []
    generated = sum(t["predicted_n"] for t in timings)
    requests = len(timings)
    lines = [f"Output · {token_count(generated)} generated · {requests} request{'s' if requests != 1 else ''}"]
    speed = None
    if all(t.get("predicted_ms") is not None for t in timings):
        decode = sum(t["predicted_ms"] for t in timings) / 1000
        speed = rate(generated, decode)
        if speed is not None:
            lines.append(f"Decode · {speed:.0f} tok/s · {duration(decode)}")
    if wall:
        lines.append(f"Effective · {generated / wall:.1f} tok/s")
    return speed, lines


def prompt_details(engine, timings, prefill):
    if prefill is not None:
        return f"Prefill · {short_duration(prefill)}"
    # Crucible includes queue time in prompt_ms. Only use its native prefill clock.
    if not timings or engine == "crucible" or any(t.get("prompt_ms") is None for t in timings):
        return None
    seconds = sum(t["prompt_ms"] for t in timings) / 1000
    clock = "Prefill" if engine in SEPARATE_PREFILL else "Prompt"
    return f"{clock} · {short_duration(seconds)}"


def message(run, label, total, row, counts, *, live=False):
    status = outcome(run, row)
    icon = {"passed": "✅", "failed": "❌", "infra": "⚠️"}[status]
    task = task_name(row["task_id"])
    wall = row.get("elapsed_s")
    if not nonnegative(wall):
        wall = None
    completed = counts.total()
    receipt = optional_snapshot(run, "receipt.json")
    engine, slots, workers = run_config(run, receipt)
    service = engine.partition(" ")[0]
    metrics = [f"{service} C{workers}" if service else f"C{workers}"]
    details = [run_details(engine, slots, workers)]
    verifier = row.get("verifier_metrics") or {}
    try:
        path = run / row["result_path"] if row.get("result_path") else None
        result = read_json(path) if path else {}
        verifier = verifier or (result.get("verifier_result") or {}).get("rewards") or {}
        if wall is None and (window := time_window(result)):
            wall = window[1] - window[0]
        execution = time_window(result.get("agent_execution"))
        verification = time_window(result.get("verifier"))
        if execution:
            details.append(f"Agent · {duration(execution[1] - execution[0])}")
        if verification:
            details.append(f"Verification · {duration(verification[1] - verification[0])}")
        trajectory = read_trajectory(path) if path else {}
        responses = list(message_responses(trajectory.get("messages", [])))
        context = trajectory.get("info", {}).get("context") or {}
        timings = [response["timings"] for response, _, _ in responses]
        speed, output = output_details(timings, wall)
        details.extend(output)
        if speed is not None:
            metrics.append(f"{speed:.0f} tok/s decode")
        name = service.lower()
        waits, prefill = native_timings(run, attempt_key(row), execution, responses, name)
        if prompt := prompt_details(name, timings, prefill):
            details.append(prompt)
        estimated = not waits and name in SEPARATE_PREFILL and slots is not None and workers > slots
        if estimated:
            waits = estimated_waits(responses)
        if waits:
            share, timing = queue_summary(waits, wall, estimated=estimated)
            if share:
                metrics.append(share)
            details.append(timing)
        details.extend(context_details(timings, context, receipt.get("health") or {}))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"Optional metrics unavailable for {attempt_key(row)} ({type(error).__name__}).",
              file=sys.stderr, flush=True)

    for key, name in (("f2p", "New tests"), ("p2p", "Regression tests")):
        passed, tests = verifier.get(f"{key}_passed"), verifier.get(f"{key}_total")
        if isinstance(passed, (int, float)) and isinstance(tests, (int, float)):
            details.append(f"{name} · {passed:g}/{tests:g} passed")
    try:
        details.extend(run_progress(run, receipt, slots, workers, row, completed, total, live))
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"Optional run metrics unavailable ({type(error).__name__}).", file=sys.stderr, flush=True)
    line = task
    if row["trial"] != 1:
        line += f" t{row['trial']}"
    if wall is not None:
        line += f" · {duration(wall)}"
    if status == "infra":
        line += " · infra"
        if reason := row.get("failure_kind") or row.get("exception"):
            line += f" · {reason}"
    totals = f"{icon} {completed}/{total} · {counts['passed']} passed · {counts['failed']} failed"
    if counts["infra"]:
        totals += f" · {counts['infra']} infra"
    pass_percent = f"{100 * counts['passed'] / completed:.2f}".rstrip("0").rstrip(".")
    return "\n".join((f"{totals} · {pass_percent}%", label, line, " · ".join(metrics), "", *details))


def reviewed_attempts(run):
    reviews = optional_snapshot(run, "reviewed-verdicts.json") or []
    return {attempt_key(row): row for row in reviews}


def apply_review(run, row, reviews):
    review = reviews.get(attempt_key(row))
    if not review or not row.get("result_path") or row.get("returncode") or row.get("error"):
        return row
    path = run / row["result_path"]
    if review.get("result") and path.resolve() != Path(review["result"]).resolve():
        return row
    grade = harbor.parse_trial_result(path)
    reward = harbor.accepted_reward(grade, reviewed_reward=review["reward"])
    if grade["exception"] == harbor.AGENT_EXIT and reward is not None:
        scored = {**row, **grade, "status": "scored"}
        scored.pop("failure_kind", None)
        return scored
    return row


def reconcile_results(run, results, reviews):
    if not reviews or not results.is_file():
        return
    data = read_json(results)
    trials = [apply_review(run, row, reviews) for row in data["trials"]]
    if trials == data["trials"]:
        return
    data.update(trials=trials, summary=harbor.scorecard(trials))
    staging = results.with_suffix(".reviewed.tmp")
    staging.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    staging.chmod(results.stat().st_mode & 0o777)
    staging.replace(results)


def identity(run, label):
    metadata = optional_snapshot(run, "run.json")
    total = len(read_manifest(run / "manifest.jsonl"))
    if label is None:
        label = metadata.get("telegram_label")
    if label is None:
        if metadata.get("dataset") == "LocalLLaMA/deepswe-mini":
            name = "DeepSWE-mini"
        else:
            name = "HARD-51" if run.name.startswith("hard51") else run.name
        drafting = metadata.get("drafting") or metadata.get("model_slug")
        if drafting == "dflash2":
            drafting = "DFlash2"
        effort = metadata.get("reasoning_effort") or metadata.get("effort")
        model = " ".join(part for part in (drafting, effort) if part)
        label = f"{name} · {model}" if model else name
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


def delivery_settings(path):
    settings = read_json(path)
    chat_id = settings["chat_id"]
    if type(chat_id) not in (int, str) or not chat_id or not str(chat_id).strip():
        raise ValueError("Telegram requires a chat ID")
    token = bot_token(path, settings)
    if not isinstance(token, str) or not token.strip():
        raise ValueError("Telegram requires a bot token")
    return settings, token.strip()


def observer_source():
    """Use the enclosing checkout for harnesses frozen under runs/."""
    source = Path(__file__).resolve().parents[1]
    for parent in source.parents:
        if parent.name == "runs":
            checkout = parent.parent / "src"
            if (checkout / "agent_evals" / "notify_telegram.py").is_file():
                return checkout
    return source


def start_observer(run):
    """Start one independent observer after the runner reserves its journal."""
    override = os.environ.get("TELEGRAM_SETTINGS")
    try:
        path = Path(override or "~/.local/state/agent-evals/telegram/default.json").expanduser()
        if not override and not path.is_file():
            return
        settings, _ = delivery_settings(path)
        unit = optional_snapshot(run, "run.json").get("unit")
    except (OSError, KeyError, TypeError, ValueError, RuntimeError) as error:
        print(f"Warning: check Telegram settings and credentials ({type(error).__name__}). "
              "Continuing without alerts.", file=sys.stderr, flush=True)
        return

    src = str(observer_source())
    command = [sys.executable, "-B", "-P", "-m", "agent_evals", "notify-telegram",
               str(run), "--settings", str(path.absolute())]
    try:
        if unit:
            # Restart on a crash, never on a rejected token or chat.
            name = unit.removesuffix(".service") + "-tg"
            launcher = ["systemd-run", "--user", f"--unit={name}", "--property=Restart=on-abnormal",
                        "--property=RestartSec=30s", f"--setenv=PYTHONPATH={src}"]
            if not settings.get("telegram_config"):
                launcher.append("--setenv=TELEGRAM_BOT_TOKEN")
            subprocess.run([*launcher, *command], check=True, timeout=10)
        else:
            with (run / "telegram.log").open("a") as log:
                subprocess.Popen([*command, "--parent-pid", str(os.getpid())],
                                 env={**os.environ, "PYTHONPATH": src}, start_new_session=True,
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
            print(f"Telegram observer started. See {run / 'telegram.log'}", flush=True)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Warning: could not start Telegram observer ({type(error).__name__}).",
              file=sys.stderr, flush=True)


def telegram_payload(chat_id, text):
    """Replace the preview's blank line with a single break before the quote."""
    def units(value):
        # Telegram offsets count UTF-16 code units, including both halves of emoji.
        return len(value.encode("utf-16-le")) // 2

    headline = text.partition("\n")[0]
    entities = [{"type": "bold", "offset": 0, "length": units(headline)}]
    summary, _, details = text.partition("\n\n")
    if details:
        text = f"{summary}\n{details}"
        entities.append({"type": "expandable_blockquote", "offset": units(summary) + 1, "length": units(details)})
    return {"chat_id": chat_id, "text": text, "entities": entities}


def send_message(token, chat_id, text):
    request = Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps(telegram_payload(chat_id, text)).encode(),
        headers={"Content-Type": "application/json"},
    )
    delay = 5
    while True:
        try:
            with urlopen(request, timeout=15) as response:
                reply = json.load(response)
            if reply.get("ok") and reply.get("result", {}).get("message_id"):
                return reply["result"]["message_id"]
            reason = reply.get("error_code", "missing acknowledgment")
        except HTTPError as error:
            reason = error.code
        except (ValueError, HTTPException, OSError) as error:
            reason = type(error).__name__
        if isinstance(reason, int):
            if 400 <= reason < 500 and reason not in (408, 429):
                raise RuntimeError(f"Telegram rejected the message (HTTP {reason}). Stopping observer.")
            reason = f"HTTP {reason}"
        print(f"Warning: Telegram delivery failed ({reason}). Retrying in {delay}s.",
              file=sys.stderr, flush=True)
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


def watch(run, state, label, total, deliver, active=None):
    journal = run / "attempts.jsonl"
    results = run / "results.json"
    replay = is_replay(run)
    saved = read_json(state) if state.is_file() else {"offset": 0}
    offset = saved["offset"]

    def early_exit(count):
        if replay:
            return
        if not saved.get("early_exit") or offset != saved["offset"]:
            config = run_config(run)
            deliver(f"{label} · RUN ENDED EARLY\n{run_details(*config)}\n{count}/{total} attempts recorded.")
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
        counts = Counter(outcome(run, apply_review(run, json.loads(line), reviews)) for line in history.splitlines())
        print(f"Watching {run.name} after {counts.total()} attempts.", flush=True)
        while True:
            finished = not active() if active else results.is_file()
            while (line := stream.readline()).endswith(b"\n"):
                row = apply_review(run, json.loads(line), reviews)
                counts[outcome(run, row)] += 1
                text = None
                if replay and counts.total() == total:
                    text = replay_message(run, label, total)
                elif not replay and not row.get("reused"):
                    live = bool(active and not finished and stream.tell() == journal.stat().st_size)
                    text = message(run, label, total, row, counts, live=live)
                if text:
                    delivery = deliver(text)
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


def preview(run, label, total):
    if is_replay(run):
        return replay_message(run, label, total)
    reviews = reviewed_attempts(run)
    counts = Counter()
    latest = None
    for entry in read_jsonl(run / "attempts.jsonl"):
        row = apply_review(run, entry, reviews)
        counts[outcome(run, row)] += 1
        if not row.get("reused"):
            latest = row, counts.copy()
    if latest is None:
        raise ValueError("no new trial attempts to preview")
    row, counts = latest
    return message(run, label, total, row, counts)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--settings", type=Path, help="delivery settings JSON with chat_id")
    parser.add_argument("--state", type=Path, help="checkpoint file (default RUN_DIR/telegram-progress.json)")
    parser.add_argument("--unit", help="watch the runner's user systemd unit (default from run.json)")
    parser.add_argument("--parent-pid", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--label", help="override the saved telegram_label or generated label in alerts and previews")
    parser.add_argument("--preview", action="store_true", help="print the latest trial alert or replay summary locally")
    args = parser.parse_args(argv)
    if not args.preview and not args.settings:
        parser.error("--settings is required for Telegram delivery")

    run = args.run_dir.resolve()
    try:
        label, total, recorded_unit = identity(run, args.label)
        if args.preview:
            print(preview(run, label, total))
            return 0
        settings, token = delivery_settings(args.settings)
        chat_id = settings["chat_id"]
        unit = args.unit or recorded_unit
        invocation = settings.get("invocation_id")
        state = args.state or run / "telegram-progress.json"
        active = None
        if unit:
            active = lambda: unit_active(unit, invocation)
        elif args.parent_pid:
            active = lambda: os.getppid() == args.parent_pid
        with lock_checkpoint(state):
            watch(run, state, label, total, lambda text: send_message(token, chat_id, text), active)
    except KeyError as error:
        parser.error(f"missing required field or environment variable {error}")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
