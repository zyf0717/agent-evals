#!/usr/bin/env python3
"""Compare inference slot occupancy and saturation across completed multi-worker runs."""

import argparse
from bisect import bisect_left, bisect_right
import csv
from io import StringIO
from itertools import pairwise
from math import ceil
from pathlib import Path
import sys
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from agent_evals.aggregate_hard51 import read_json, read_jsonl
from agent_evals.metrics import read_trials
from agent_evals.occupancy import occupancy
from agent_evals.telemetry import strata_metrics
from scripts.hard51_charts.llm_timeline import color
from scripts.hard51_charts.timeline_output import Canvas, output_path
from scripts.hard51_charts.worker_timeline import duration

LEFT = 256
MODEL_NAMES = {
    "qwen4-35b-a3b": "Qwen4-35B-A3B",
    "qwen3.8-flash-next": "Qwen3.8-Flash-Next",
}


class Run(NamedTuple):
    label: str
    workers: int
    slots: int
    tasks: set[str]
    marks: list[float]
    windows: list[tuple[float, float]]
    model_label: str = ""


def halogen_windows(path):
    """Pair Halogen admissions with releases by request key."""
    metrics = read_json(path / "metrics.json")
    events = {}
    for row in read_jsonl(path / "halogen-slot-events.jsonl"):
        key, event = row["key"], row["event"]
        pair = events.setdefault(key, {})
        if event in pair or event not in ("admit", "release") or row.get("adopted"):
            raise ValueError(f"{path}: ambiguous Halogen slot event for {key}")
        pair[event] = row["at"]
    if (metrics["missing_trajectories"] or len(events) != metrics["trajectory_requests"]
            or any(len(pair) != 2 for pair in events.values())):
        raise ValueError(f"{path}: incomplete Halogen slot events")
    return [(pair["admit"], pair["release"]) for pair in events.values()]


def read_run(label, path):
    meta = read_json(path / "run.json")
    trials = read_trials(path)
    tasks = {trial.key for trial in trials}
    if not trials or len(tasks) != meta["entries"] or any(t.reward is None for t in trials):
        raise ValueError(f"{path}: expected a complete scored run")
    marks = [min(t.window[0] for t in trials), *sorted(t.window[1] for t in trials)]
    if (path / "native-events.jsonl").is_file():
        native = strata_metrics(path, (marks[0], marks[-1]), ())
        windows = native["admitted_windows"]
        coverage = native["coverage"]
        if (windows is None or coverage["unobserved_tail_seconds"]
                or len(windows) != coverage["finished_requests"]):
            raise ValueError(f"{path}: incomplete Strata admission capture")
    else:
        windows = halogen_windows(path)
    if not windows or any(not marks[0] <= a < b <= marks[-1] for a, b in windows):
        raise ValueError(f"{path}: expected admission intervals within the run")
    slug = meta.get("model_slug", "")
    model = MODEL_NAMES.get(slug, slug)
    effort = meta.get("reasoning_effort") or meta.get("effort")
    if model and effort:
        model = f"{model} · {effort}"
    return Run(label, meta["concurrency"], meta["serving_slots"], tasks, marks, windows, model)


def shares(run, start, end, requests):
    """Measure time at full concurrency separately from occupied slot-seconds."""
    _, times, _ = occupancy((start, end), (), requests, run.workers)
    if max(times) > run.slots:
        raise ValueError(f"{run.label}: more simultaneous requests than serving slots")
    occupied = sum(n * seconds for n, seconds in times.items())
    return {"saturation": times[run.slots] / (end - start),
            "occupancy": occupied / ((end - start) * run.slots)}


def samples(run, window):
    """Clip each request to the windows it intersects, including partial final windows."""
    start, end = run.marks[0], run.marks[-1]
    if window.endswith("%"):
        count = round(100 / float(window[:-1]))
        edges = [start + (end - start) * i / count for i in range(count)]
    else:
        step = int(window)
        edges = [start + i * step for i in range(ceil((end - start) / step))]
    buckets = [[] for _ in edges]
    edges.append(end)
    for a, b in run.windows:
        for i in range(bisect_right(edges, a) - 1, bisect_left(edges, b)):
            buckets[i].append((a, b))
    for (a, b), requests in zip(pairwise(edges), buckets):
        yield a, b, shares(run, a, b, requests)


def timeline_header(first, title, subtitle, width, footer):
    right = LEFT + width
    chart = Canvas(right + 356, footer + 105, title)
    chart.root.set("shape-rendering", "crispEdges")
    text = chart.text
    text(36, 34, f"HARD-51   /   C{first.workers}    ·    {len(first.tasks)} TASKS PER RUN", 15, "teal", 700)
    text(36, 77, title, 32, "ink", 700)
    text(36, 111, subtitle, 17, "muted")
    text(36, 157, "System", 15, "ink", 700)
    return chart


def label_run(chart, run, y, width):
    start, end = run.marks[0], run.marks[-1]
    chart.text(36, y + (11 if run.model_label else 16), run.label, 17, "teal", 700)
    if run.model_label:
        chart.text(36, y + 31, run.model_label, 14, "ink")
    slots = "1 slot" if run.slots == 1 else f"{run.slots} slots"
    chart.text(36, y + (51 if run.model_label else 39), f"{slots}  ·  {duration(end - start)}", 14, "muted")
    for mark in run.marks[1:]:
        chart.rect(LEFT + (mark - start) * width / (end - start), y + 49, 1, 7, "tick")


def gradient_legend(chart, right, footer):
    for i in range(320):
        chart.rect(right + i, footer + 45, 1, 16, color(i / 319))
    chart.text(right, footer + 84, "0%", 13, "muted")
    chart.text(right + 320, footer + 84, "100%", 13, "muted", anchor="end")


def render(runs, window, metric, writer):
    first = runs[0]
    if any(r.tasks != first.tasks or r.workers != first.workers for r in runs):
        raise ValueError("expected matching tasks and worker counts")
    count = len(first.tasks)
    remaining = first.workers - 1
    if not 0 < remaining < count:
        raise ValueError("expected at least two workers and one task per worker")
    # Leave at least one pixel per full window at the chart's native resolution.
    width = 1000
    if not window.endswith("%"):
        width = max(width, ceil(max(r.marks[-1] - r.marks[0] for r in runs) / int(window)))
    right = LEFT + width
    footer = 179 + 105 * len(runs)
    title = f"Inference slot {metric} over time"
    size = f"{window} of each run’s elapsed time" if window.endswith("%") else f"{window} seconds"
    measure = ("the share of time with all slots occupied" if metric == "saturation"
               else "the average share of slots occupied")
    subtitle = f"Each window spans {size}. Color shows {measure}."
    chart = timeline_header(first, title, subtitle, width, footer)
    text, rect = chart.text, chart.rect
    columns = (right + 106, right + 214, right + 320)
    for x, name in zip(columns, ("Overall", "Before", "After")):
        text(x, 157, name, 15, "ink", 700, "end")

    writer.writerow(["run", "elapsed_s", "interval_s", "completed_at_end", "slots",
                     "mean_occupied", "capacity_pct", "saturation_pct", "elapsed_pct"])
    for index, run in enumerate(runs):
        start, end = run.marks[0], run.marks[-1]
        wall = end - start
        scale = width / wall
        split = run.marks[count - remaining]
        if not start < split < end:
            raise ValueError(f"{run.label}: no distinct interval for the final tasks")
        before = shares(run, start, split, run.windows)[metric]
        after = shares(run, split, end, run.windows)[metric]
        overall = (before * (split - start) + after * (end - split)) / wall
        y = 179 + index * 105
        label_run(chart, run, y, width)
        for a, b, values in samples(run, window):
            elapsed, interval = a - start, b - a
            done = bisect_right(run.marks, b) - 1
            mean = values["occupancy"] * run.slots
            saturated = values["saturation"]
            writer.writerow([run.label, round(elapsed, 6), round(interval, 6), done, run.slots,
                             round(mean, 6), round(100 * values["occupancy"], 6),
                             round(100 * saturated, 6), round(100 * elapsed / wall, 6)])
            tip = (f"{run.label} · {elapsed / wall:.1%}–{(b - start) / wall:.1%} · "
                   f"+{duration(elapsed)} to +{duration(b - start)} · {values[metric]:.1%} {metric}"
                   f" · {mean:.2f} / {run.slots} slots on average · {done}/{count} tasks finished")
            rect(LEFT + elapsed * scale, y, interval * scale, 46, color(values[metric]), tip)
        text(36, y + 76, "10% interval averages", 14, "muted")
        for i, (_, _, values) in enumerate(samples(run, "10%")):
            text(LEFT + (i + 0.5) * width / 10, y + 76, f"{values[metric]:.0%}", 14, "muted", 600, "middle")
        rect(LEFT + (split - start) * scale - 1, y - 5, 2, 61, "retry",
             f"{count - remaining} tasks finished · {duration(end - split)} remaining")
        for x, value in zip(columns, (overall, before, after)):
            text(x, y + 29, f"{value:.2%}", 17, "ink", 700, "end")

    rect(36, footer, right + 284, 1, "rule")
    rect(36, footer + 18, 3, 18, "retry")
    text(49, footer + 32, f"Before and After refer to the orange line, when {count - remaining} tasks "
         f"have finished and {remaining} remain.", 14, "ink", 700)
    text(36, footer + 58, "Ticks mark task completions. Each row spans first dispatch to final completion.", 14, "muted")
    example = ("all four slots were occupied together for half the window" if metric == "saturation"
               else "two slots were occupied on average")
    text(36, footer + 84, f"On a four-slot server, 50% means {example}.", 14, "muted")
    gradient_legend(chart, right, footer)
    return chart


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="append", nargs=2, metavar=("LABEL", "RUN_DIR"), required=True)
    parser.add_argument("--window", choices=("0.1%", "0.5%", "30", "60"), default="0.5%",
                        help="share of elapsed time or seconds per cell (default 0.5%%)")
    parser.add_argument("--metric", choices=("occupancy", "saturation"), default="occupancy",
                        help="measure shown by the gradient and summaries (default occupancy)")
    parser.add_argument("--out", type=output_path, required=True)
    parser.add_argument("--png", action="store_true", help="also export PNG with GdkPixbuf")
    args = parser.parse_args(argv)
    try:
        runs = [read_run(label, Path(path)) for label, path in args.run]
        stream = StringIO()
        render(runs, args.window, args.metric, csv.writer(stream)).write(args.out, png=args.png)
        args.out.with_suffix(".csv").write_text(stream.getvalue(), encoding="utf-8", newline="")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
