"""Rebuild the README comparison from audited scores and runner wall intervals."""

import argparse
import csv
from datetime import datetime, timedelta
import json
from pathlib import Path

from .common import BENCHMARK, QWEN4, ROOT, scored_trials

TIMES = BENCHMARK / "runner_times.csv"
PAIRS = {
    "Suffix lookup, one worker": ("2026-12-09-high-suffix", "2026-12-09-xhigh-suffix"),
    "Suffix lookup and DFlash2, one worker": ("2026-12-09-high-dflash2", "2026-12-10-xhigh-dflash2"),
    "Suffix lookup and DFlash2, two workers": ("2026-12-12-high-dflash2-c2", "2026-12-11-xhigh-dflash2-c2"),
}


def runner_window(attempts, tasks):
    starts, finishes = [], []
    remaining = set(tasks)
    for row in attempts:
        if row.get("reused") or row["trial"] != 1 or row["task_id"] not in remaining:
            raise ValueError("expected one fresh launch per task")
        remaining.remove(row["task_id"])
        start = datetime.fromisoformat(row["started_at"])
        if start.tzinfo is None or row["elapsed_s"] <= 0:
            raise ValueError("invalid runner timing")
        starts.append(start)
        finishes.append(start + timedelta(seconds=row["elapsed_s"]))
    if remaining:
        raise ValueError("incomplete runner journal")
    return min(starts), max(finishes)


def export_windows(manifest, runs, tasks):
    if manifest["metadata"]["id"] != QWEN4.name:
        raise ValueError("expected the pinned Qwen4 study")
    rows = []
    for pair in PAIRS.values():
        for run in pair:
            source = manifest["sources"][run]["primary"]
            with (runs / source["path"] / "attempts.jsonl").open() as journal:
                start, end = runner_window(map(json.loads, journal), tasks)
            rows.append((run, start.isoformat(), end.isoformat(), (end - start).total_seconds()))
    with TIMES.open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("run", "runner_started_at", "runner_finished_at", "runner_wall_seconds"))
        writer.writerows(rows)


def table(tasks):
    scores = {run: {} for pair in PAIRS.values() for run in pair}
    for _, run, task, passed in scored_trials(QWEN4):
        if run in scores:
            scores[run][task] = passed
    seconds = {}
    with TIMES.open(newline="") as stream:
        for row in csv.DictReader(stream):
            run = row["run"]
            start = datetime.fromisoformat(row["runner_started_at"])
            end = datetime.fromisoformat(row["runner_finished_at"])
            wall = float(row["runner_wall_seconds"])
            if (run in seconds or run not in scores or start.tzinfo is None or end.tzinfo is None
                    or wall <= 0 or (end - start).total_seconds() != wall):
                raise ValueError(f"{run}: inconsistent runner timing")
            seconds[run] = wall
    if seconds.keys() != scores.keys() or any(s.keys() != tasks for s in scores.values()):
        raise ValueError("expected complete scores and runner times for each run")

    lines = ["| Configuration | Wall hours | Trials/hour | Passes/hour |",
             "| --- | ---: | ---: | ---: |"]
    for label, pair in PAIRS.items():
        hours = sum(seconds[run] for run in pair) / 3600
        passed = sum(sum(scores[run].values()) for run in pair)
        lines.append(f"| {label} | {hours:.2f} | {2 * len(tasks) / hours:.2f} | {passed / hours:.2f} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="refresh public windows from private runner journals")
    parser.add_argument("--runs", type=Path, default=ROOT / "runs")
    args = parser.parse_args()
    tasks = set(json.loads((ROOT / "tasks/hard51.json").read_bytes()))
    if args.manifest:
        export_windows(json.loads(args.manifest.read_bytes()), args.runs, tasks)
    readme = ROOT / "README.md"
    before, rest = readme.read_text().split("<!-- throughput:start -->")
    _, after = rest.split("<!-- throughput:end -->")
    readme.write_text(f"{before}<!-- throughput:start -->\n{table(tasks)}\n<!-- throughput:end -->{after}")


if __name__ == "__main__":
    main()
