"""Report concurrency and throughput for a single Harbor launch."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from heapq import heappop, heappush
import json
from pathlib import Path
import re
from statistics import median
import time
from typing import NamedTuple

from .aggregate_hard51 import (
    collected_rows, match_halogen_completion, rate, read_halogen_completions,
    read_json, read_jsonl, time_window, timestamp,
)
from .harbor import recorded_reward
from .occupancy import occupancy, distribution
from .telemetry import engine_metrics, optional_snapshot, strata_metrics


class Trial(NamedTuple):
    key: str
    window: tuple[float, float]
    result: Path | None
    reward: float | None
    completed: bool


def read_trials(run, *, as_of=None, clock="runner"):
    status = run / "trial-status.jsonl"
    legacy = {row["trial"]: time_window(row) for row in read_jsonl(status)} if status.is_file() else {}
    trials = []
    recorded = set()
    for row in collected_rows(run):
        key = f"{row['task_id']}/t{row['trial']}"
        recorded.add(key)
        if row.get("reused"):
            continue
        result_path = run / row["result_path"] if row.get("result_path") else None
        window = legacy.get(key)
        if row.get("started_at") and row.get("elapsed_s") is not None:
            start = timestamp(row["started_at"])
            window = start, start + row["elapsed_s"]
        if result_path and (clock == "harbor" or not window):
            window = time_window(read_json(result_path)) or window
        if window:
            trials.append(Trial(key, window, result_path, recorded_reward(row), True))

    # The historical dispatcher recorded infrastructure exits even without a result.
    trials.extend(Trial(key, window, None, None, True)
                  for key, window in legacy.items() if key not in recorded and window)
    if as_of is not None:
        starts = read_starts(run)
        trials.extend(Trial(key, (start, as_of), None, None, False)
                      for key, start in starts.items()
                      if key not in recorded and start < as_of)
    return trials


def read_starts(run):
    starts = run / "trial-starts.jsonl"
    if starts.is_file():
        return {row["trial"]: timestamp(row["started_at"]) for row in read_jsonl(starts)}
    log = run / "runner.log"
    if not log.is_file():
        return {}
    with log.open(encoding="utf-8") as stream:
        return {match[2]: timestamp(match[1]) for line in stream
                if (match := re.fullmatch(r"(\S+) START \d+/\d+ (\S+)\n", line))}


def trial_responses(trial):
    return response_records(trial.result)


def response_records(result_path):
    return message_responses(read_trajectory(result_path).get("messages", []))


def read_trajectory(result_path):
    path = result_path.parent / "agent" / "mini-swe-agent.trajectory.json"
    return read_json(path) if path.is_file() else {}


def client_sampling(trajectory, requested):
    """Return the requested fields that appear in the recorded client configuration."""
    model = trajectory.get("info", {}).get("config", {}).get("model", {})
    kwargs = model.get("model_kwargs", {})
    params = {**kwargs, **kwargs.get("extra_body", {})}
    if "max_completion_tokens" in params:
        params["max_tokens"] = params["max_completion_tokens"]
    if "preserve_thinking" in params.get("chat_template_kwargs", {}):
        params["preserve_thinking"] = params["chat_template_kwargs"]["preserve_thinking"]
    return {key: params[key] for key in requested if key in params}


def message_responses(messages):
    """Yield responses and the duration of the preceding tool block."""
    previous_assistant = previous_tool = None
    for message in messages:
        extra = message.get("extra", {})
        if message["role"] == "tool":
            previous_tool = extra.get("timestamp")
        if isinstance(response := extra.get("response"), dict) and "timings" in response:
            tool_seconds = (previous_tool - previous_assistant
                            if previous_tool is not None and previous_assistant is not None else None)
            yield response, extra.get("timestamp"), tool_seconds
            previous_assistant = extra.get("timestamp")
            previous_tool = None


def halogen_metrics(journal, responses, missing_trajectories):
    completions = read_halogen_completions(journal)
    matched = set()
    windows = []
    for _, execution, response, _, _ in responses:
        if execution and (event := match_halogen_completion(execution, response, completions, matched)):
            timings = response["timings"]
            duration = (timings["predicted_ms"] + timings["prompt_ms"]) / 1000
            windows.append((event.finished_at - duration, event.finished_at))
    coverage = {"matched_requests": len(matched), "trajectory_requests": len(responses),
                "missing_trajectories": missing_trajectories}
    complete = len(matched) == len(responses) and not missing_trajectories
    return windows if complete else None, coverage


def runner_windows(trials, workers):
    """Remove sub-second overlaps caused by legacy whole-second START stamps."""
    finishes = []
    for start, end in sorted(trial.window for trial in trials):
        while finishes and finishes[0] <= start:
            heappop(finishes)
        if workers and len(finishes) == workers and start.is_integer() and finishes[0] - start < 1:
            start = heappop(finishes)
        heappush(finishes, end)
        yield start, end


def summarize_wave(run, *, halogen_journal=None, workers=None, as_of=None, clock="runner"):
    trials = read_trials(run, as_of=as_of, clock=clock)
    if not trials:
        raise ValueError(f"{run}: no timed trials")
    start = min(trial.window[0] for trial in trials)
    end = as_of if as_of is not None else max(trial.window[1] for trial in trials)
    bounds = start, end
    wall = end - start
    settings = optional_snapshot(run, "wave.json")
    metadata = optional_snapshot(run, "run.json")
    workers = workers if workers is not None else settings.get("concurrency", metadata.get("concurrency"))
    worker_windows = (list(runner_windows(trials, workers)) if clock == "runner"
                      else [trial.window for trial in trials])
    outcomes = [trial for trial in trials if trial.completed and trial.window[1] <= end]

    totals = Counter()
    responses = []
    missing_trajectories = 0
    receipt = optional_snapshot(run, "receipt.json")
    sampling = {key: {"requested": value, "matched": 0, "mismatched": 0, "unobserved": len(outcomes)}
                for key, value in receipt.get("sampling", {}).items()}
    for trial in outcomes:
        if not trial.result:
            continue
        execution = time_window(read_json(trial.result).get("agent_execution"))
        trajectory = read_trajectory(trial.result)
        for key, value in client_sampling(trajectory, sampling).items():
            counts = sampling[key]
            counts["matched" if counts["requested"] == value else "mismatched"] += 1
            counts["unobserved"] -= 1
        rows = list(message_responses(trajectory.get("messages", [])))
        if execution and not rows:
            missing_trajectories += 1
        for response, observed_at, tool_seconds in rows:
            timings = response["timings"]
            responses.append((trial.key, execution, response, observed_at, tool_seconds))
            totals.update(fresh=timings["prompt_n"], generated=timings["predicted_n"],
                          cached=timings["cache_n"])

    worker_time, _, _ = occupancy(bounds, worker_windows, (), workers)
    report = {
        "clock": clock,
        "started_at": datetime.fromtimestamp(start, timezone.utc).isoformat(),
        "ended_at": datetime.fromtimestamp(end, timezone.utc).isoformat(),
        "live": as_of is not None,
        "wall_seconds": wall,
        "configured_workers": workers,
        "serving_slots": metadata.get("serving_slots") or (receipt.get("health") or {}).get("sessions"),
        "workers": distribution(worker_time),
        "completed_trials": len(outcomes),
        "trajectory_sampling": sampling,
        "passes": sum(trial.reward is not None and trial.reward >= 1 for trial in outcomes),
    }
    report["completed_trials_per_wall_hour"] = rate(3600 * report["completed_trials"], wall)
    report["passes_per_wall_hour"] = rate(3600 * report["passes"], wall)
    durations = sorted(trial.window[1] - trial.window[0] for trial in outcomes)
    report["trial_duration_seconds"] = {
        "p50": median(durations), "p95": durations[(95 * len(durations) - 1) // 100],
    } if durations else None
    report["throughput"] = throughput(totals, wall, "completed_trial_trajectories")
    report["trajectory_requests"] = len(responses)
    report["missing_trajectories"] = missing_trajectories

    if capture := engine_metrics(run, responses):
        report["telemetry"] = capture
        if capture["engine"] == "halogen" and not halogen_journal:
            halogen_journal = run / "telemetry" / "halogen.jsonl"

    if (run / "native-events.jsonl").is_file():
        native = strata_metrics(run, bounds, responses)
        phases, admitted = native.pop("phase_windows"), native.pop("admitted_windows")
        native_totals = native.pop("tokens")
        native_seconds = native["coverage"]["observed_wall_seconds"]
        report["serving_slots"] = native.pop("serving_slots") or report["serving_slots"]
        report["strata"] = native
        report["strata"]["throughput"] = (
            throughput(native_totals, native_seconds, "server_wide") if native_totals is not None else None
        )
        admission_bounds = start, native["coverage"]["observed_through"]
        phase_bounds = start, native["coverage"]["phase_observed_through"]
        report["strata"]["admitted_slots"] = slot_distribution(admission_bounds, worker_windows, admitted, workers)
        report["inference"] = {
            "source": "strata_native_request_durations",
            "occupancy": slot_distribution(phase_bounds, worker_windows, phases, workers),
        }
    elif halogen_journal:
        report["serving_slots"] = (receipt.get("health") or {}).get("slots") or report["serving_slots"]
        windows, coverage = halogen_metrics(halogen_journal, responses, missing_trajectories)
        report["inference"] = {
            "source": "halogen_estimated_from_completions",
            "coverage": coverage,
            "occupancy": slot_distribution(bounds, worker_windows,
                                           windows if as_of is None else None, workers),
        }
    return report


def throughput(tokens, seconds, source):
    return {
        "source": source,
        "generated_tokens": tokens["generated"],
        "fresh_prefill_tokens": tokens["fresh"],
        "generated_tokens_per_wall_second": rate(tokens["generated"], seconds),
        "fresh_prefill_tokens_per_wall_second": rate(tokens["fresh"], seconds),
        "kv_reuse_percent": rate(100 * tokens["cached"], tokens["fresh"] + tokens["cached"]),
    }


def slot_distribution(bounds, workers, windows, configured):
    if windows is None or bounds[1] <= bounds[0]:
        return None
    _, slots, full_workers = occupancy(bounds, workers, windows, configured)
    return {"all_wall": distribution(slots), "while_all_workers_active": distribution(full_workers)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--halogen-journal", type=Path, help="filtered JSONL completion export")
    parser.add_argument("--workers", type=int, help="override the configured Harbor worker count")
    parser.add_argument("--clock", choices=("runner", "harbor"), default="runner",
                        help="use runner timings or the Harbor trial clock for historical comparisons")
    parser.add_argument("--live", action="store_true", help="include running trials as of this query")
    args = parser.parse_args(argv)
    if args.workers is not None and args.workers < 1:
        parser.error("--workers must be positive")
    if args.live and args.clock == "harbor":
        parser.error("--live uses the runner clock")
    try:
        live = args.live and not any((args.run_dir / name).is_file()
                                     for name in ("results.json", "telemetry-after.json"))
        report = summarize_wave(args.run_dir, halogen_journal=args.halogen_journal,
                                workers=args.workers, clock=args.clock, as_of=time.time() if live else None)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
