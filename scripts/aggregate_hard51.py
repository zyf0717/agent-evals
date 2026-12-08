#!/usr/bin/env python3
"""Summarize the final HARD-51 attempts from the retained agent-evals runs.

Run `python3 scripts/aggregate_hard51.py --help` for the four run selections.
The runs directory is on Evo x2 for Halogen and GTi13 for Qwen4. The script
reads Harbor results and the corresponding mini-swe-agent trajectories.

For combined Halogen decode, export the completion events from Evo x2 with
`journalctl --user -u halogen -t halogen-flash -o json --grep '^serve_api: .* tok in '`
and pass the resulting JSON Lines file with `--halogen-journal`.
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


RUNS = {
    "halogen-november": ("hard51-w1",),
    "halogen-december": (
        "hard51-halogen-c3-20261206T062452Z",
        "hard51-halogen-openlibrary-docker-relay-20261207",
        "hard51-halogen-openlibrary-docker-concurrent-20261207",
    ),
    "qwen4-high": (
        "hard51-qwen4-high-gti13-x1-20261206T061139Z-continuation",
        "hard51-qwen4-gti13-relay-retry-20261206",
    ),
    "qwen4-xhigh": (
        "hard51-qwen4-xhigh-gti13-x1-20261206T175020Z",
        "hard51-qwen4-xhigh-gti13-retry-20261207T012858Z",
    ),
}

HALOGEN_COMPLETION = re.compile(
    r"^serve_api: .*? (\d+) tok in ([\d.]+)s = ([\d.]+) t/s"
    r".*?\| prompt (\d+)(?: \((\d+) cached, [^)]+\))?, prefill ([\d.]+)s"
)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def collected_results(runs, run_names):
    for name in run_names:
        run = runs / name
        for trial in read_json(run / "results.json")["trials"]:
            if trial.get("status") == "scored" or (
                "status" not in trial and trial["reward"] is not None
            ):
                yield trial["task_id"], run / trial["result_path"]


def harbor_results(jobs, *, replayed=False):
    for path in sorted(jobs.glob("instance_*/*/*/*/result.json")):
        result = read_json(path)
        verifier = result["verifier_result"] or {}
        reward = (verifier.get("rewards") or {}).get("reward")
        if replayed or reward == 1 or (reward == 0 and not result["exception_info"]):
            yield result["task_name"].rsplit("/", 1)[-1], path


def select_results(runs, group):
    run_names = RUNS[group]
    if group == "halogen-november":
        results = dict(harbor_results(runs / run_names[0] / "jobs"))
        for suffix in ("setup", "runtime", "native-retry", "openlibrary", "teleport-resume"):
            results.update(harbor_results(runs / f"hard51-recovery-20261127-{suffix}" / "jobs"))
        # The patched attempts have timings. Their clean verifier replays have the verdicts.
        recovery = runs / "hard51-recovery-20261127-verified" / "attempts"
        results.update(harbor_results(recovery, replayed=True))
    else:
        results = dict(collected_results(runs, run_names))
        if group == "halogen-december":
            recovery = runs / "hard51-halogen-element-recovery-20261206" / "recovery"
            results.update(harbor_results(recovery / "attempts", replayed=True))

    manifest = runs / run_names[0] / "manifest.jsonl"
    tasks = {
        json.loads(line)["task_id"]
        for line in manifest.read_text(encoding="utf-8").splitlines()
    }
    if len(tasks) != 51 or results.keys() != tasks:
        raise ValueError(f"{group}: expected one result for each of the 51 HARD-51 tasks")
    return results


def trajectory_responses(result):
    trajectory = result.parent / "agent" / "mini-swe-agent.trajectory.json"
    responses = [
        response
        for message in read_json(trajectory)["messages"]
        if isinstance(response := message.get("extra", {}).get("response"), dict)
    ]
    if not responses:
        raise ValueError(f"{trajectory}: no recorded requests")
    return responses


def combined_decode_rate(results, journal, output_tokens):
    completions = defaultdict(list)
    with journal.open(encoding="utf-8") as lines:
        for line in lines:
            entry = json.loads(line)
            if match := HALOGEN_COMPLETION.match(entry["MESSAGE"]):
                output, decode_s, decode_rate, prompt, cached, prefill_s = match.groups()
                finished = int(entry["__REALTIME_TIMESTAMP"]) / 1_000_000
                key = int(output), int(prompt), int(cached or 0)
                completions[key].append((finished, float(decode_s), float(decode_rate), float(prefill_s)))

    windows = []
    matched_events = set()
    for result in results.values():
        execution = read_json(result)["agent_execution"]
        started = datetime.fromisoformat(execution["started_at"]).timestamp()
        stopped = datetime.fromisoformat(execution["finished_at"]).timestamp()
        for response in trajectory_responses(result):
            t = response["timings"]
            decode_s = t["predicted_ms"] / 1000
            prefill_s = t["prompt_ms"] / 1000
            key = t["predicted_n"], t["prompt_n"] + t["cache_n"], t["cache_n"]
            # Journal timings and rates are rounded to two decimal places.
            matches = [
                event
                for event in completions[key]
                if started - 5 <= event[0] <= stopped + 5
                and abs(event[1] - decode_s) <= 0.006
                and abs(event[2] - t["predicted_per_second"]) <= 0.011
                and abs(event[3] - prefill_s) <= 0.006
            ]
            if len(matches) != 1 or (key, matches[0]) in matched_events:
                raise ValueError(f"{response['id']}: expected a unique Halogen journal completion")
            event = matches[0]
            matched_events.add((key, event))
            windows.append((event[0] - decode_s, event[0]))

    active_seconds = 0.0
    previous_end = float("-inf")
    for start, end in sorted(windows):
        active_seconds += max(0.0, end - max(start, previous_end))
        previous_end = max(previous_end, end)
    return output_tokens / active_seconds


def summarize(results):
    totals = Counter()
    fresh_prefills = []
    for result in results.values():
        responses = trajectory_responses(result)
        for response in responses:
            timings = response["timings"]
            for field in ("prompt_n", "prompt_ms", "predicted_n", "predicted_ms", "cache_n"):
                totals[field] += timings[field]
            if timings["prompt_n"]:
                fresh_prefills.append((timings["prompt_n"], timings["prompt_per_second"]))
            if "speculation" in timings:
                head = timings["speculation"]["head"]
                totals["drafted"] += head["drafted"]
                totals["accepted"] += head["accepted"]
            else:
                totals["drafted"] += timings["draft_n"]
                totals["accepted"] += timings["draft_n_accepted"]
        totals["requests"] += len(responses)

    fresh_tokens, prefill_rates = zip(*fresh_prefills)
    return {
        "trials": len(results),
        "requests": totals["requests"],
        "output_tokens": totals["predicted_n"],
        "prefill_tokens_per_second": 1000 * totals["prompt_n"] / totals["prompt_ms"],
        "fresh_tokens_per_prefill_range": [min(fresh_tokens), max(fresh_tokens)],
        "fresh_prefill_tokens_per_second_range": [min(prefill_rates), max(prefill_rates)],
        "fully_cached_requests": totals["requests"] - len(fresh_prefills),
        "decode_tokens_per_second": 1000 * totals["predicted_n"] / totals["predicted_ms"],
        "prompt_cache_percent": 100 * totals["cache_n"] / (totals["cache_n"] + totals["prompt_n"]),
        "drafted_tokens": totals["drafted"],
        "accepted_draft_tokens": totals["accepted"],
        "draft_acceptance_percent": 100 * totals["accepted"] / totals["drafted"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("group", choices=RUNS)
    parser.add_argument("runs", type=Path, help="path to the agent-evals runs directory")
    parser.add_argument("--halogen-journal", type=Path, help="JSON Lines export for combined decode")
    args = parser.parse_args()
    if args.halogen_journal and not args.group.startswith("halogen-"):
        parser.error("--halogen-journal requires a Halogen run")
    results = select_results(args.runs, args.group)
    metrics = summarize(results)
    if args.halogen_journal:
        metrics["estimated_combined_decode_tokens_per_second"] = combined_decode_rate(
            results, args.halogen_journal, metrics["output_tokens"]
        )
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
