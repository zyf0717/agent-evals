#!/usr/bin/env python3
"""Summarize the final HARD-51 attempts from the retained agent-evals runs.

Run `python3 scripts/aggregate_hard51.py --help` for run and comparison options.
The runs directory is on Evo x2 for Halogen and GTi13 for Qwen4. The script
reads Harbor results and the corresponding mini-swe-agent trajectories.

For combined Halogen decode, export the completion events from Evo x2 with
`journalctl --user -u halogen -t "$HALOGEN_LOG_TAG" -o json --grep '^serve_api: .* tok in '`
and pass the resulting JSON Lines file with `--halogen-journal`. Set the tag to
`halogen-flash` for the November and Dec 6 runs or `sg` for the Dec 9 xhigh runs.
"""

import argparse
import json
import re
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import datetime
from math import ceil
from pathlib import Path
from statistics import median
from typing import NamedTuple

from . import harbor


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
STRATA_COMPLETION = re.compile(
    r"^\[strata\] done: (\d+) tokens in [\d.]+ s \(([\d.]+) tok/s\).*?"
    r"expert cache ([\d.]+)% hit \(\+([\d.]+)% of the routed experts over PCIe\)"
)
DECODE_CONTEXT_LIMITS = (8192, 20480, 32768, 65536, 131072)
FRESH_PREFILL_LIMITS = (128, 512, 2048, 6144, 16384)
STRATA_CONFIG_FIELDS = (
    "expert_slots", "experts", "expert_cache_mib", "kv_resident", "pool_workers", "pcie_frac",
)


class HalogenCompletion(NamedTuple):
    finished_at: float
    decode_seconds: float
    decode_rate: float
    prefill_seconds: float


class StrataCompletion(NamedTuple):
    finished_at: float
    decode_rate: float
    cache_hit_percent: float
    pcie_routed_percent: float


class Attempt(NamedTuple):
    result: Path | None
    reward: float | None
    window: tuple[float, float] | None = None


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def timestamp(value):
    return datetime.fromisoformat(value).timestamp()


def time_window(data):
    if data and data.get("started_at") and data.get("finished_at"):
        return timestamp(data["started_at"]), timestamp(data["finished_at"])
    return None


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.endswith("\n"):
                yield json.loads(line)


def collected_rows(run):
    journal = run / "attempts.jsonl"
    scorecard = run / "results.json"
    attempts = {
        (row["task_id"], row["trial"]): row
        for row in read_jsonl(journal)
    } if journal.is_file() else {}
    if scorecard.is_file():
        collected = read_json(scorecard)
        missing = set(collected.get("missing", ()))
        for row in collected["trials"]:
            key = row["task_id"], row["trial"]
            if f"{key[0]}:t{key[1]}" not in missing:
                attempts[key] = {**attempts.get(key, {}), **row}
    elif not journal.is_file():
        raise FileNotFoundError(f"{run}: expected results.json or attempts.jsonl")
    return attempts.values()


def collected_results(runs, run_names, *, scored_only=False):
    for name in run_names:
        run = runs / name
        for row in collected_rows(run):
            reward = harbor.recorded_reward(row)
            if scored_only and reward is None:
                continue
            result = run / row["result_path"] if row.get("result_path") else None
            window = None
            if row.get("started_at") and row.get("elapsed_s") is not None:
                start = timestamp(row["started_at"])
                window = start, start + row["elapsed_s"]
            yield (row["task_id"], row["trial"]), Attempt(result, reward, window)


def harbor_results(jobs, replay_rewards=None):
    for path in sorted(jobs.glob("instance_*/*/*/*/result.json")):
        result = read_json(path)
        task = result["task_name"].rsplit("/", 1)[-1]
        if replay_rewards is None:
            reward = harbor.accepted_reward(harbor.verifier_result(result, path))
            if reward is None:
                continue
        else:
            reward = replay_rewards[task]
        yield (task, 1), Attempt(path, reward, time_window(result))


def recovery_results(recovery):
    rewards = {"passed": 1, "failed": 0}
    replay_rewards = {
        row["task_id"]: rewards.get(row["verdict"])
        for row in read_json(recovery / "results.json")
    }
    return harbor_results(recovery / "attempts", replay_rewards)


def select_results(runs, group):
    if group not in RUNS:
        return dict(collected_results(runs, (group,)))

    run_names = RUNS[group]
    if group == "halogen-november":
        results = dict(harbor_results(runs / run_names[0] / "jobs"))
        for suffix in ("setup", "runtime", "native-retry", "openlibrary", "teleport-resume"):
            results.update(harbor_results(runs / f"hard51-recovery-20261127-{suffix}" / "jobs"))
        # The patched attempts have timings. Their clean verifier replays have the verdicts.
        results.update(recovery_results(runs / "hard51-recovery-20261127-verified"))
    else:
        results = dict(collected_results(runs, run_names, scored_only=True))
        if group == "halogen-december":
            recovery = runs / "hard51-halogen-element-recovery-20261206" / "recovery"
            results.update(recovery_results(recovery))

    manifest = runs / run_names[0] / "manifest.jsonl"
    tasks = {
        (json.loads(line)["task_id"], 1)
        for line in manifest.read_text(encoding="utf-8").splitlines()
    }
    if len(tasks) != 51 or results.keys() != tasks:
        raise ValueError(f"{group}: expected one result for each of the 51 HARD-51 tasks")
    return results


def trajectory_responses(result):
    trajectory = result.parent / "agent" / "mini-swe-agent.trajectory.json"
    if not trajectory.is_file():
        return []
    return [
        response
        for message in read_json(trajectory)["messages"]
        if isinstance(response := message.get("extra", {}).get("response"), dict)
    ]


def read_halogen_completions(journal):
    completions = defaultdict(list)
    with journal.open(encoding="utf-8") as lines:
        for line in lines:
            entry = json.loads(line)
            if match := HALOGEN_COMPLETION.match(entry["MESSAGE"]):
                output, decode_s, decode_rate, prompt, cached, prefill_s = match.groups()
                finished = int(entry["__REALTIME_TIMESTAMP"]) / 1_000_000
                key = int(output), int(prompt), int(cached or 0)
                completions[key].append(
                    HalogenCompletion(finished, float(decode_s), float(decode_rate), float(prefill_s))
                )
    return completions


def read_strata_completions(journal):
    completions = defaultdict(list)
    for entry in read_jsonl(journal):
        if match := STRATA_COMPLETION.match(entry["MESSAGE"]):
            output, decode_rate, hit, pcie = match.groups()
            finished = int(entry["__REALTIME_TIMESTAMP"]) / 1_000_000
            completions[int(output)].append(StrataCompletion(finished, float(decode_rate), float(hit), float(pcie)))
    return completions


def strata_candidates(execution, response, completions):
    started, stopped = execution
    earliest = max(started, response.get("created", started)) - 1
    timings = response["timings"]
    # The journal rounds throughput to one decimal place.
    return [
        event
        for event in completions.get(timings["predicted_n"], ())
        if earliest <= event.finished_at <= stopped + 1
        and abs(event.decode_rate - timings["predicted_per_second"]) <= 0.11
    ]


def strata_offload_stats(events):
    hit = sorted(event.cache_hit_percent for event in events)
    pcie = sorted(event.pcie_routed_percent for event in events)
    count = len(events)
    return {
        "matched_requests": count,
        "expert_cache_hit_percent": {
            "median": median(hit) if count else None,
            "p10": hit[ceil(0.1 * count) - 1] if count else None,
        },
        "pcie_routed_percent": {
            "median": median(pcie) if count else None,
            "p90": pcie[ceil(0.9 * count) - 1] if count else None,
        },
    }


def strata_configs(runs, group):
    configs = {}
    for name in RUNS.get(group, (group,)):
        path = runs / name / "run.json"
        engine = read_json(path).get("strata_engine") if path.is_file() else None
        if engine:
            configs[name] = {field: engine[field] for field in STRATA_CONFIG_FIELDS if field in engine}
    return configs


def halogen_decode_windows(execution, responses, completions, matched_events):
    for response in responses:
        event = match_halogen_completion(execution, response, completions, matched_events)
        if event is None:
            raise ValueError(f"{response['id']}: expected a unique Halogen journal completion")
        yield event.finished_at - response["timings"]["predicted_ms"] / 1000, event.finished_at


def match_halogen_completion(execution, response, completions, matched_events):
    started, stopped = execution
    timings = response["timings"]
    decode_seconds = timings["predicted_ms"] / 1000
    prefill_seconds = timings["prompt_ms"] / 1000
    cached = timings["cache_n"]
    key = timings["predicted_n"], timings["prompt_n"] + cached, cached
    # Journal timings and rates are rounded to two decimal places.
    matches = [
        event
        for event in completions.get(key, ())
        if started - 5 <= event.finished_at <= stopped + 5
        and abs(event.decode_seconds - decode_seconds) <= 0.006
        and abs(event.decode_rate - timings["predicted_per_second"]) <= 0.011
        and abs(event.prefill_seconds - prefill_seconds) <= 0.006
    ]
    if len(matches) != 1 or (key, matches[0]) in matched_events:
        return None
    event = matches[0]
    matched_events.add((key, event))
    return event


def active_seconds(windows):
    total = 0.0
    previous_end = float("-inf")
    for start, end in sorted(windows):
        total += max(0.0, end - max(start, previous_end))
        previous_end = max(previous_end, end)
    return total


def rate(numerator, denominator):
    return numerator / denominator if denominator else None


def passes(attempt):
    return attempt.reward is not None and attempt.reward >= 1


def summarize(results, journal=None, *, strata_completions=None, strict_halogen=True):
    completions = read_halogen_completions(journal) if journal is not None else None
    matched_events = set()
    decode_windows = []
    totals = Counter()
    fresh_prefills = []
    decode_buckets = defaultdict(Counter)
    prefill_buckets = defaultdict(Counter)
    strata_matches = {}
    trial_windows = []
    phase_seconds = defaultdict(list)
    for attempt in results.values():
        result = read_json(attempt.result) if attempt.result else {}
        if window := attempt.window or time_window(result):
            trial_windows.append(window)
        for phase in ("environment_setup", "agent_setup", "verifier"):
            if window := time_window(result.get(phase)):
                phase_seconds[phase].append(window[1] - window[0])

        responses = trajectory_responses(attempt.result) if attempt.result else []
        if not responses:
            continue
        execution = time_window(result.get("agent_execution"))
        if completions is not None and execution:
            for response in responses:
                event = match_halogen_completion(execution, response, completions, matched_events)
                if event is not None:
                    seconds = response["timings"]["predicted_ms"] / 1000
                    decode_windows.append((event.finished_at - seconds, event.finished_at))
                elif strict_halogen:
                    raise ValueError(f"{response['id']}: expected a unique Halogen journal completion")
        prompt_ms = predicted_ms = 0
        for response in responses:
            timings = response["timings"]
            for field in ("prompt_n", "prompt_ms", "predicted_n", "predicted_ms", "cache_n"):
                totals[field] += timings[field]
            prompt_ms += timings["prompt_ms"]
            predicted_ms += timings["predicted_ms"]
            fresh = timings["prompt_n"]
            if fresh:
                fresh_prefills.append((fresh, timings["prompt_per_second"]))
                prefill = prefill_buckets[bisect_left(FRESH_PREFILL_LIMITS, fresh)]
                prefill["requests"] += 1
                prefill["tokens"] += fresh
                prefill["ms"] += timings["prompt_ms"]
            if "speculation" in timings:
                head = timings["speculation"]["head"]
                drafted, accepted = head["drafted"], head["accepted"]
            elif "draft_n" in timings or "draft_n_accepted" in timings:
                drafted, accepted = timings["draft_n"], timings["draft_n_accepted"]
            else:
                # Crucible omits the pair on turns without a speculative round.
                drafted = accepted = 0
            totals["drafted"] += drafted
            totals["accepted"] += accepted
            index = bisect_left(DECODE_CONTEXT_LIMITS, fresh + timings["cache_n"])
            decode = decode_buckets[index]
            decode["requests"] += 1
            decode["tokens"] += timings["predicted_n"]
            decode["ms"] += timings["predicted_ms"]
            decode["drafted"] += drafted
            decode["accepted"] += accepted
            if strata_completions is not None and execution:
                candidates = strata_candidates(execution, response, strata_completions)
                for event in candidates:
                    # Exclude ambiguous requests and events claimed by more than one request.
                    strata_matches[event] = index if len(candidates) == 1 and event not in strata_matches else None
        totals["requests"] += len(responses)
        phase_seconds["prefill"].append(prompt_ms / 1000)
        phase_seconds["decode"].append(predicted_ms / 1000)
        if execution:
            model_seconds = (prompt_ms + predicted_ms) / 1000
            phase_seconds["agent_other"].append(max(0, execution[1] - execution[0] - model_seconds))

    offload_buckets = defaultdict(list)
    for event, index in strata_matches.items():
        if index is not None:
            offload_buckets[index].append(event)
    decode_by_context = []
    for index, bucket in sorted(decode_buckets.items()):
        row = {
            "max_context_tokens": (*DECODE_CONTEXT_LIMITS, None)[index],
            "requests": bucket["requests"],
            "tokens_per_second": rate(1000 * bucket["tokens"], bucket["ms"]),
            "draft_acceptance_percent": rate(100 * bucket["accepted"], bucket["drafted"]),
        }
        if strata_completions is not None:
            row["strata_offload"] = strata_offload_stats(offload_buckets[index])
        decode_by_context.append(row)

    fresh_tokens, prefill_rates = zip(*fresh_prefills) if fresh_prefills else ((), ())
    passed = sum(map(passes, results.values()))
    scored = sum(attempt.reward is not None for attempt in results.values())
    durations = sorted(end - start for start, end in trial_windows)
    active = active_seconds(trial_windows)
    metrics = {
        "trials": len(results),
        "passed": passed,
        "failed": scored - passed,
        "unscored": len(results) - scored,
        "requests": totals["requests"],
        "trials_with_recorded_requests": len(phase_seconds.get("decode", ())),
        "output_tokens": totals["predicted_n"],
        "prefill_tokens_per_second": rate(1000 * totals["prompt_n"], totals["prompt_ms"]),
        "fresh_tokens_per_prefill_range": [min(fresh_tokens), max(fresh_tokens)] if fresh_tokens else None,
        "fresh_prefill_tokens_per_second_range": (
            [min(prefill_rates), max(prefill_rates)] if prefill_rates else None
        ),
        "fully_cached_requests": totals["requests"] - len(fresh_prefills),
        "decode_tokens_per_second": rate(1000 * totals["predicted_n"], totals["predicted_ms"]),
        "prompt_cache_percent": rate(100 * totals["cache_n"], totals["cache_n"] + totals["prompt_n"]),
        "drafted_tokens": totals["drafted"],
        "accepted_draft_tokens": totals["accepted"],
        "draft_acceptance_percent": rate(100 * totals["accepted"], totals["drafted"]),
        "decode_by_context": decode_by_context,
        "prefill_by_fresh_tokens": [
            {
                "max_fresh_tokens": (*FRESH_PREFILL_LIMITS, None)[index],
                "requests": bucket["requests"],
                "tokens_per_second": rate(1000 * bucket["tokens"], bucket["ms"]),
            }
            for index, bucket in sorted(prefill_buckets.items())
        ],
        "output_tokens_per_pass": rate(totals["predicted_n"], passed) if totals["requests"] else None,
        "passes_per_active_hour": rate(3600 * passed, active) if len(durations) == len(results) else None,
        "wall_time_seconds": {
            "trials": len(durations),
            "active": active,
            "median": median(durations) if durations else None,
            "p90": durations[ceil(0.9 * len(durations)) - 1] if durations else None,
        },
        "phase_seconds": {
            phase: {"mean": sum(seconds) / len(seconds), "trials": len(seconds)}
            for phase, seconds in phase_seconds.items()
        },
    }
    if completions is not None:
        metrics["estimated_combined_decode_tokens_per_second"] = rate(
            totals["predicted_n"], active_seconds(decode_windows)
        ) if len(decode_windows) == totals["requests"] else None
    if strata_completions is not None:
        metrics["strata_offload"] = strata_offload_stats(
            [event for event, index in strata_matches.items() if index is not None]
        )
    return metrics


def paired_outcomes(target, baseline):
    outcomes = Counter(
        (passes(attempt), passes(baseline[key]))
        for key, attempt in target.items()
        if attempt.reward is not None and baseline[key].reward is not None
    )
    return {
        "paired_scored_trials": outcomes.total(),
        "wins": outcomes[True, False],
        "losses": outcomes[False, True],
        "both_passed": outcomes[True, True],
        "both_failed": outcomes[False, False],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("group", metavar="GROUP_OR_RUN",
                        help=f"run directory name or one of {', '.join(RUNS)}")
    parser.add_argument("runs", type=Path, help="path to the agent-evals runs directory")
    parser.add_argument("--baseline", action="append", default=[], metavar="GROUP_OR_RUN",
                        help="restrict all reports to shared completed trials and compare verdicts")
    parser.add_argument("--halogen-journal", type=Path, help="JSON Lines export for target combined decode")
    parser.add_argument("--strata-journal", type=Path, help="Strata JSON Lines journal covering the selected runs")
    parser.add_argument("--wave-metrics", action="store_true",
                        help="include concurrency for each concrete run, independent of paired score selection")
    args = parser.parse_args(argv)
    try:
        target = select_results(args.runs, args.group)
        baselines = {name: select_results(args.runs, name) for name in args.baseline}
        shared = set(target)
        for rows in baselines.values():
            shared.intersection_update(rows)
        if baselines:
            if not shared:
                parser.error("the target and baselines share no completed trials")
            target = {key: attempt for key, attempt in target.items() if key in shared}
        strata = read_strata_completions(args.strata_journal) if args.strata_journal else None
        metrics = summarize(target, args.halogen_journal, strata_completions=strata,
                            strict_halogen=not args.wave_metrics)
        if baselines:
            metrics["baselines"] = {}
            for name, rows in baselines.items():
                baseline = {key: attempt for key, attempt in rows.items() if key in shared}
                metrics["baselines"][name] = {
                    **summarize(baseline, strata_completions=strata),
                    **paired_outcomes(target, baseline),
                }
        for name, report in [(args.group, metrics), *metrics.get("baselines", {}).items()]:
            if args.wave_metrics and name not in RUNS:
                from .metrics import summarize_wave

                report["wave_metrics"] = summarize_wave(
                    args.runs / name,
                    halogen_journal=args.halogen_journal if name == args.group else None,
                )
            if configs := strata_configs(args.runs, name):
                report["strata_config"] = configs
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
