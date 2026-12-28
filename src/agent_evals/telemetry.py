"""Read native inference telemetry and match requests to Harbor trajectories."""

from collections import Counter, defaultdict
import gzip
import json
import re
from statistics import median

from .aggregate_hard51 import read_json, read_jsonl
from .harbor import crucible_trial_id


def endpoint_counters(text):
    """Return generated tokens, cumulative inference seconds and counter epoch."""
    if text.lstrip().startswith("{"):
        snapshot = json.loads(text)
        totals = snapshot["totals"]
        tokens = totals.get("written", totals.get("output_tokens"))
        busy = None
        if "prompt_ms" in totals and "decode_ms" in totals:
            busy = (totals["prompt_ms"] + totals["decode_ms"]) / 1000
        return tokens, busy, (snapshot.get("started"), totals.get("since"))
    match = re.search(r"^(?:llamacpp:tokens_predicted|crucible_completion_tokens)_total\s+(\S+)", text, re.M)
    return (float(match[1]) if match else None), None, None


def optional_snapshot(run, name):
    path = run / name
    return read_json(path) if path.is_file() else {}


def read_cursor(run, sequence):
    """Return the latest sampled time whose events are present on disk."""
    path = run / "native-samples.jsonl.gz"
    if not path.is_file():
        return None
    latest = None
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line in stream:
                if not line.endswith("\n"):
                    break
                row = json.loads(line)
                if row["last_seq"] <= sequence:
                    latest = row["sample_at"]
    except EOFError:
        # A live gzip stream has no footer yet.
        pass
    return latest


def latencies(values):
    values = sorted(values)
    if not values:
        return None
    return {
        "requests": len(values), "p50": median(values),
        "p95": values[(95 * len(values) - 1) // 100], "max": values[-1],
    }


def request_key(reused, fresh, generated, prompt_ms, decode_ms):
    return reused, fresh, generated, round(prompt_ms, 1), round(decode_ms, 1)


def matched_request_ids(responses, records, events):
    """Match each uniquely attributable Strata request to its attempt."""
    candidates = defaultdict(list)
    for row in records:
        key = request_key(row["reused"], row["prompt_read"], row["engine_generated"],
                          row["prompt_ms"], row["decode_ms"])
        candidates[key].append(row["id"])

    matches = defaultdict(list)
    for trial, execution, response, observed_at, tool_seconds in responses:
        if not execution:
            continue
        # Rejected tool calls can have response timings without a trajectory
        # timestamp. Their native request must still finish inside this trial.
        latest_finish = execution[1] if observed_at is None else observed_at
        t = response["timings"]
        key = request_key(t["cache_n"], t["prompt_n"], t["predicted_n"],
                          t["prompt_ms"], t["predicted_ms"])
        ids = [request_id for request_id in candidates.get(key, ())
               if execution[0] <= events[request_id].get("queued", float("-inf"))
               <= events[request_id].get("admitted", float("-inf"))
               <= events[request_id].get("finished", float("inf")) <= latest_finish]
        if len(ids) == 1:
            matches[ids[0]].append((trial, tool_seconds))

    for request_id, claims in matches.items():
        if len(claims) == 1:
            trial, tool_seconds = claims[0]
            yield trial, tool_seconds, request_id


def match_strata_requests(responses, records, events):
    for trial, tool_seconds, request_id in matched_request_ids(responses, records, events):
        event = events[request_id]
        yield trial, tool_seconds, event["admitted"] - event["queued"]


def short_tool_waits(responses, records, events):
    matches = list(match_strata_requests(responses, records, events))
    waits = defaultdict(list)
    for trial, tool_seconds, seconds in matches:
        if tool_seconds is not None and 0 <= tool_seconds < 0.250:
            waits[trial].append(seconds)
    return {
        "matched_trajectory_requests": len(matches),
        "all_trials": latencies([wait for values in waits.values() for wait in values]),
        "by_trial": {trial: latencies(values) for trial, values in sorted(waits.items())},
    }


def strata_metrics(run, bounds, responses):
    start, end = bounds
    before = optional_snapshot(run, "telemetry-before.json")
    after = optional_snapshot(run, "telemetry-after.json")
    events = defaultdict(dict)
    sequence = before.get("activity", {}).get("last_seq")
    missing_events = 0
    last_event = start
    for row in read_jsonl(run / "native-events.jsonl"):
        if sequence is not None:
            missing_events += abs(row["seq"] - sequence - 1)
        sequence = row["seq"]
        if row["at"] <= end:
            events[row["request_id"]][row["event"]] = row["at"]
            last_event = max(last_event, row["at"])

    last_expected = after.get("activity", {}).get("last_seq")
    if last_expected is not None and sequence is not None:
        missing_events += abs(last_expected - sequence)
    capture_start_known = "activity" in before and before.get("captured_at", start) <= start
    complete_capture = capture_start_known and not missing_events and not before.get("work", {}).get("active")
    cursor = after.get("captured_at") or read_cursor(run, sequence or 0)
    if cursor is None and last_expected is not None:
        cursor = optional_snapshot(run, "metrics-after.json").get("time")
    observed_end = min(end, max(last_event, cursor or start))
    path = run / "native-requests.jsonl"
    records = list(read_jsonl(path)) if path.is_file() else []
    records = {row["id"]: row for row in records}

    admission, phases, waits = [], [], []
    missing_requests = 0
    finished_requests = 0
    tokens = Counter()
    phase_end = observed_end
    for request_id, event in events.items():
        queued = event.get("queued")
        admitted = event.get("admitted")
        finished = event.get("finished")
        stopped = finished if finished is not None else event.get("cancelled")
        if admitted is not None:
            admission.append((admitted, stopped if stopped is not None else observed_end))
            if queued is not None and start <= admitted <= end:
                waits.append(admitted - queued)
            if finished is None and (stopped is None or stopped > start):
                phase_end = max(start, min(phase_end, admitted))
        if finished is None or finished <= start:
            continue
        finished_requests += 1
        row = records.get(request_id)
        if row is None:
            missing_requests += 1
            continue
        duration = (row["prompt_ms"] + row["decode_ms"]) / 1000
        phases.append((max(finished - duration, admitted or start), finished))
        tokens.update(fresh=row["prompt_read"], cached=row["reused"], generated=row["engine_generated"])

    # Missing sequence entries can hide entire requests or the end of an open one.
    # Missing request records preserve admission times but leave phase timings unknown.
    return {
        "coverage": {
            "missing_events": missing_events, "capture_start_known": capture_start_known,
            "finished_requests": finished_requests, "missing_request_records": missing_requests,
            "observed_through": observed_end, "observed_wall_seconds": observed_end - start,
            "unobserved_tail_seconds": end - observed_end,
            "phase_observed_through": phase_end,
        },
        "serving_slots": before.get("work", {}).get("slots_effective"),
        "admitted_windows": admission if complete_capture else None,
        "phase_windows": phases if complete_capture and not missing_requests else None,
        "tokens": tokens if complete_capture and not missing_requests else None,
        "queue_wait_seconds": latencies(waits),
        "queue_wait_after_short_tools_seconds": short_tool_waits(responses, records.values(), events),
    }


def engine_completions(directory, engine, requests):
    """Index completions by total prompt, reused prompt and generated tokens."""
    candidates = defaultdict(list)
    if engine == "basalt":
        for row in requests.values():
            if row["path"] == "/v1/chat/completions":
                key = row["prompt_tokens"], row["reused"], row["output_tokens"]
                candidates[key].append((row["time"], {"ttft_s": row["ttft_s"], "prompt_ms": row["prompt_ms"]}))
    else:
        for entry in read_jsonl(directory / f"{engine}.jsonl"):
            text = entry["MESSAGE"]
            if engine == "crucible" and text.startswith("crucible_turn "):
                row = json.loads(text.removeprefix("crucible_turn "))
                key = row["prompt_tokens"], row["cached_tokens"], row["completion_tokens"]
            elif engine == "gufo" and "event=completed " in text and "generated_tokens=" in text:
                fields = dict(field.split("=", 1) for field in text.split() if "=" in field)
                key = tuple(int(fields[name]) for name in ("prompt_tokens", "cached_tokens", "generated_tokens"))
                row = {"ttft_s": float(fields["ttft_ms"]) / 1000, "queue_s": float(fields["queue_ms"]) / 1000,
                       "restore_s": float(fields["cache_restore_ms"]) / 1000}
            else:
                continue
            candidates[key].append((int(entry["__REALTIME_TIMESTAMP"]) / 1e6, row))

    return candidates


def matched_completions(run, responses, engine, candidates):
    """Require unique matches in both directions. Native times are rounded to 0.1 ms."""
    trial_ids = {}
    if engine == "crucible":
        trial_ids = {entry["output_dir"]: crucible_trial_id(entry) for entry in read_jsonl(run / "manifest.jsonl")}
    claims = Counter()
    for trial, execution, response, _, _ in responses:
        if not execution:
            continue
        t = response["timings"]
        key = t["cache_n"] + t["prompt_n"], t["cache_n"], t["predicted_n"]
        matches = []
        for index, (at, row) in enumerate(candidates.get(key, ())):
            if not execution[0] <= at <= execution[1]:
                continue
            if engine == "crucible" and (
                row.get("client_request_id") != trial_ids[trial]
                or abs(row["decode_s"] * 1000 - t["predicted_ms"]) > 0.051
            ):
                continue
            if engine == "basalt" and abs(row["prompt_ms"] - t["prompt_ms"]) > 0.051:
                continue
            matches.append(index)
        if len(matches) == 1:
            claims[key, matches[0]] += 1
    return [candidates[key][index][1] for (key, index), count in claims.items() if count == 1]


def engine_metrics(run, responses):
    """Summarize host samples separately from uniquely matched model requests."""
    directory = run / "telemetry"
    files = list(directory.glob("*-samples.jsonl"))
    if not files:
        return None
    if len(files) != 1:
        raise ValueError(f"{directory}: expected one engine capture")
    samples = files[0]
    engine = samples.name.removesuffix("-samples.jsonl")
    host = defaultdict(list)
    requests = {}
    errors = count = 0
    for row in read_jsonl(samples):
        count += 1
        errors += "metrics_error" in row
        for key in ("gpu_busy_pct", "temp_mc", "power_uw", "clock_hz", "gtt_bytes", "vram_bytes", "MemAvailable_kib"):
            if key in row:
                host[key].append(row[key])
        if engine == "basalt" and "metrics" in row:
            data = row["metrics"]
            for request in data["requests"]:
                requests[data["started"], request["id"]] = request
    report = {"engine": engine, "samples": count, "metrics_errors": errors,
              "host": {key: {"min": min(values), "median": median(values), "max": max(values)}
                       for key, values in host.items()}}
    if engine == "halogen":
        return report  # Completion coverage and occupancy use the existing Halogen matcher.

    candidates = engine_completions(directory, engine, requests)
    matched = matched_completions(run, responses, engine, candidates)
    report["coverage"] = {"matched_requests": len(matched), "trajectory_requests": len(responses)}
    report["seconds"] = {name: latencies(row[name] for row in matched if row.get(name) is not None)
                         for name in ("queue_s", "restore_s", "prefill_s", "ttft_s", "decode_s", "stall_s")}
    return report
