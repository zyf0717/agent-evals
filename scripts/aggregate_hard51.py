#!/usr/bin/env python3
"""Summarize the final HARD-51 attempts from the retained agent-evals runs.

Run `python3 scripts/aggregate_hard51.py --help` for the four run selections.
The runs directory is on Evo x2 for Halogen and GTi13 for Qwen4. The script
reads Harbor results and the corresponding mini-swe-agent trajectories.
"""

import argparse
import json
from collections import Counter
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


def summarize(results):
    totals = Counter()
    fresh_prefills = []
    for result in results.values():
        trajectory = result.parent / "agent" / "mini-swe-agent.trajectory.json"
        calls = 0
        for message in read_json(trajectory)["messages"]:
            response = message.get("extra", {}).get("response")
            if not isinstance(response, dict):
                continue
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
            calls += 1
        if not calls:
            raise ValueError(f"{trajectory}: no recorded requests")
        totals["requests"] += calls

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
    args = parser.parse_args()
    print(json.dumps(summarize(select_results(args.runs, args.group)), indent=2))


if __name__ == "__main__":
    main()
