"""Attribute inference timings to individual Harbor attempts, including retries."""

from collections import Counter, defaultdict
from typing import NamedTuple

from agent_evals.aggregate_hard51 import read_json, read_jsonl, time_window
from agent_evals.metrics import trial_responses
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

    requests = defaultdict(list)
    for trial, _, key in matched_request_ids(responses, records.values(), events):
        event, record = events[key], records[key]
        busy = (record["prompt_ms"] + record["decode_ms"]) / 1000
        requests[trial].append(Request(event["queued"], event["admitted"], event["finished"], busy))
    if not live and sum(map(len, requests.values())) != len(records):
        raise ValueError("could not uniquely attribute every Strata request to a trial")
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

    # Do not classify an unmatched response as time spent on tools.
    counts = Counter(row[0] for row in responses)
    return {trial: sorted(rows) for trial, rows in requests.items() if len(rows) == counts[trial]}
