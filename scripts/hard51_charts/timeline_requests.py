"""Attribute inference timings to individual Harbor attempts, including retries."""

from collections import Counter, defaultdict
import re
from typing import NamedTuple

from agent_evals.aggregate_hard51 import read_json, read_jsonl, time_window
from agent_evals.harbor import AGENT_EXIT, verifier_result
from agent_evals.metrics import read_trajectory, trial_responses
from agent_evals.telemetry import matched_request_ids


class Request(NamedTuple):
    queued: float | None
    admitted: float
    finished: float
    busy: float  # Prefill and decode seconds, excluding server overhead.


def merged_rows(paths, name, key):
    """Concurrent retry recorders can capture the same request several times."""
    rows = {}
    for path in paths:
        for row in read_jsonl(path / name):
            if rows.setdefault(row[key], row) != row:
                raise ValueError(f"{path}: conflicting {name} entry {row[key]}")
    return rows


def interrupted_step(responses, event, record):
    """Match a final step printed before a tool killed the agent during execution."""
    last = {trial: (window, response["timings"]) for trial, window, response, _, _ in responses}
    candidates = []
    for trial, ((start, end), t) in last.items():
        if not start <= event["queued"] <= event["admitted"] <= event["finished"] <= end:
            continue
        # Strata can restore the previous prompt and all but the last sampled token.
        if not record["reused"] or record["reused"] != t["cache_n"] + t["prompt_n"] + t["predicted_n"] - 1:
            continue
        if verifier_result(read_json(trial.result))["exception"] != AGENT_EXIT:
            continue
        trajectory = read_trajectory(trial.result)
        tail = trajectory["messages"][-1]
        tool_end = tail.get("extra", {}).get("timestamp")
        if tail["role"] != "tool" or tool_end is None or tool_end > event["queued"]:
            continue
        log = trial.result.parent / "agent/mini-swe-agent.txt"
        saved = trajectory.get("info", {}).get("model_stats", {}).get("api_calls")
        if saved is None or not log.is_file():
            continue
        steps = re.findall(r"^mini-swe-agent \(step (\d+),", log.read_text(), re.MULTILINE)
        if steps and int(steps[-1]) == saved + 1:
            candidates.append(trial)
    return candidates[0] if len(candidates) == 1 else None


def native_requests(paths, responses, live):
    snapshots = [read_json(p / "telemetry-before.json") for p in paths]
    if not live:
        snapshots.extend(read_json(p / "telemetry-after.json") for p in paths)
    if len({s["instance"]["id"] for s in snapshots}) != 1:
        raise ValueError("expected one Strata instance across all retry captures")
    rows = merged_rows(paths, "native-events.jsonl", "seq")
    first = snapshots[0]["activity"]["last_seq"]
    last = max(rows, default=first) if live else max(s["activity"]["last_seq"] for s in snapshots)
    if set(rows) != set(range(first + 1, last + 1)):
        raise ValueError("incomplete Strata event sequence")
    events = defaultdict(dict)
    for row in rows.values():
        events[row["request_id"]][row["event"]] = row["at"]
    records = merged_rows(paths, "native-requests.jsonl", "id")
    if not live and (records.keys() != events.keys() or
                     any("finished" not in event for event in events.values())):
        raise ValueError("incomplete Strata request capture")

    owners = {key: trial for trial, _, key in matched_request_ids(responses, records.values(), events)}
    missing = records.keys() - owners.keys()
    if not live and missing:
        # Only a single extra request can be recovered, with every saved response matched.
        if len(missing) != 1 or len(owners) != len(responses):
            raise ValueError("could not uniquely attribute every Strata request to a trial")
        key, = missing
        trial = interrupted_step(responses, events[key], records[key])
        if trial is None:
            raise ValueError(f"could not uniquely attribute Strata request {key} to a trial")
        owners[key] = trial

    requests = defaultdict(list)
    for key, trial in owners.items():
        event, record = events[key], records[key]
        busy = (record["prompt_ms"] + record["decode_ms"]) / 1000
        requests[trial].append(Request(event["queued"], event["admitted"], event["finished"], busy))
    return requests


def read_requests(paths, trials, *, live):
    responses = []
    for trial in trials:
        if trial.result and (window := time_window(read_json(trial.result).get("agent_execution"))):
            responses.extend((trial, window, *row) for row in trial_responses(trial))

    if any((p / "native-events.jsonl").exists() for p in paths):
        requests = native_requests(paths, responses, live)
    else:
        requests = defaultdict(list)
        for trial, _, response, end, _ in responses:
            if end is not None:
                t = response["timings"]
                busy = (t["prompt_ms"] + t["predicted_ms"]) / 1000
                requests[trial].append(Request(None, end - busy, end, busy))

    # Require every saved response. An interrupted step can add one native request.
    counts = Counter(row[0] for row in responses)
    return {trial: sorted(rows) for trial, rows in requests.items() if len(rows) >= counts[trial]}
