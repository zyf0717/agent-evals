#!/usr/bin/env python3
"""Plot one or more Harbor waves on a shared elapsed-time axis."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
import sys
import time
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from agent_evals.aggregate_hard51 import read_json, time_window
from agent_evals.metrics import Trial, read_trials, runner_windows
from scripts.hard51_charts.timeline_output import Canvas, output_path
from scripts.hard51_charts.timeline_requests import Request, read_requests

PHASES = {
    "inference": "Inference",
    "queue": "Queue",
    "other": "Tools",
    "setup": "Setup",
    "verifier": "Verification",
    "idle": "Idle",
    "unknown": "Unmeasured",
}
SETUP = {"environment_setup": "Environment", "agent_setup": "Agent setup", "runner": "Runner overhead"}
WIDTH, LEFT, RIGHT = 1560, 142, 1060


class Attempt(NamedTuple):
    trial: Trial
    number: int


class Wave(NamedTuple):
    start: float
    wall: float
    lanes: list[list[Attempt]]
    requests: dict[Trial, list[Request]]


def assign_lanes(trials, workers):
    """Reconstruct slots by reusing the earliest free lane, breaking ties by index."""
    if not trials or workers < 1:
        raise ValueError("expected timed trials and a positive worker count")
    trials = sorted(trials, key=lambda t: (t.window, t.key))
    lanes = [[] for _ in range(workers)]
    start = trials[0].window[0]
    free = [start] * workers
    counts = Counter()
    for trial, (lo, hi) in zip(trials, runner_windows(trials, workers), strict=True):
        if not (isfinite(lo) and isfinite(hi) and lo < hi):
            raise ValueError(f"{trial.key}: invalid worker interval")
        lane = free.index(min(free))
        if free[lane] > lo:
            raise ValueError(f"{trial.key}: more than {workers} simultaneous attempts")
        counts[trial.key] += 1
        lanes[lane].append(Attempt(trial._replace(window=(lo, hi)), counts[trial.key]))
        free[lane] = hi
    return Wave(start, max(free) - start, lanes, {})


def read_wave(workers, paths, *, as_of=None):
    paths = list(paths)
    trials = []
    cutoff = time.time() if as_of is None else as_of
    for path in paths:
        rows = read_trials(path, as_of=cutoff)
        if as_of is None and any(not t.completed for t in rows):
            raise ValueError(f"{path}: unfinished attempts (use --live for a snapshot)")
        if not rows:
            raise ValueError(f"{path}: no timed attempts")
        trials.extend(rows)
    wave = assign_lanes(trials, workers)
    attempts = (a.trial for lane in wave.lanes for a in lane)
    requests = read_requests(paths, attempts, live=as_of is not None)
    return wave._replace(requests=requests)


def agent_phases(window, requests):
    cursor, end = window
    for queued, admitted, finished, _ in requests:
        start = admitted if queued is None else queued
        if not cursor <= start <= admitted <= finished <= end:
            raise ValueError("invalid or overlapping requests during agent execution")
        if cursor < start:
            yield "other", cursor, start
        if start < admitted:
            yield "queue", start, admitted
        yield "inference", admitted, finished
        cursor = finished
    if cursor < end:
        yield "other", cursor, end


def phases(trial, requests=()):
    """Partition the whole runner interval, preserving gaps between Harbor phases."""
    cursor, end = trial.window
    result = read_json(trial.result) if trial.result else {}
    measured = False
    for key in ("environment_setup", "agent_setup", "agent_execution", "verifier"):
        phase = result.get(key)
        if not phase:
            continue
        window = time_window(phase)
        if not window or not cursor <= window[0] <= window[1] <= end:
            raise ValueError(f"{trial.key}: invalid {key} interval")
        lo, hi = window
        if cursor < lo:
            yield "runner", cursor, lo
        if key == "agent_execution" and requests:
            yield from agent_phases(window, requests)
        else:
            yield key, lo, hi
        cursor = hi
        measured = True
    if cursor < end:
        yield "runner" if measured else "unknown", cursor, end


def duration(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02}m {seconds:02}s" if hours else f"{minutes}m {seconds:02}s"


def ticks(wall):
    """Choose legible tick intervals for short pilots and multi-hour runs."""
    step = next((s for s in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600,
                             7200, 10800, 21600, 43200) if wall <= 12 * s), 86400)
    for seconds in range(0, int(wall) + 1, step):
        if not seconds:
            yield 0, "Start"
        elif step >= 1800:
            yield seconds, f"+{seconds / 3600:g}h"
        elif seconds % 60 == 0:
            yield seconds, f"+{seconds // 60}m"
        else:
            yield seconds, f"+{seconds}s"


def render(waves, label):
    height = 267 + sum(56 + 37 * len(w.lanes) for w in waves)
    title = "Worker timelines by evaluation phase"
    chart = Canvas(WIDTH, height, f"{label} · {title}")
    text, rect = chart.text, chart.rect
    text(34, 34, label, 14, "teal", 700)
    text(34, 75, title, 30, "ink", 700)
    text(34, 105, "Elapsed time from first dispatch · Percentages show each phase’s share of wall time", 15, "muted")
    longest = max(w.wall for w in waves)
    scale = (RIGHT - LEFT) / longest
    marks = [(LEFT + s * scale, tick) for s, tick in ticks(longest)]
    text(34, 185, "Worker", weight=700)
    for x, tick in marks:
        text(x, 185, tick, 13, "muted", anchor="middle")
    columns = (("inference", 1190), ("queue", 1280), ("other", 1360), ("setup", 1440), ("verifier", 1525))
    for key, x in columns:
        name = "Verify" if key == "verifier" else PHASES[key]
        text(x, 185, name, color="inference" if key == "inference" else "ink", weight=700, anchor="end")

    y = 200
    unmeasured = False
    has_estimates = False
    has_retries = False
    for wave in waves:
        attempts = [a for lane in wave.lanes for a in lane]
        retries = sum(a.number > 1 for a in attempts)
        date = datetime.fromtimestamp(wave.start, timezone.utc).strftime("%d %b %Y")
        details = f"{date} · {len(attempts)} attempts" if len(attempts) != 1 else f"{date} · 1 attempt"
        if retries:
            has_retries = True
            details += " · 1 retry" if retries == 1 else f" · {retries} retries"
        if any(not a.trial.completed for a in attempts):
            details += " · In progress"
        estimated = any(rows[0].queued is None for rows in wave.requests.values())
        has_estimates |= estimated
        text(34, y + 19, f"C{len(wave.lanes)}" + (" *" if estimated else ""), 17, "teal", 700)
        text(80, y + 19, duration(wave.wall), 15, "ink", 700)
        text(220, y + 19, details, 14, "muted")
        y += 32
        for x, _ in marks[1:]:
            rect(x, y, 1, 37 * len(wave.lanes) - 11, "grid")
        for i, lane in enumerate(wave.lanes, 1):
            text(34, y + 18, f"Worker {i}")
            rect(LEFT, y, wave.wall * scale, 26, "idle")
            totals = Counter()
            for trial, number in lane:
                start, end = trial.window
                task = f"{trial.key} · attempt {number}"
                for phase, lo, hi in phases(trial, wave.requests.get(trial)):
                    key = "setup" if phase in SETUP else phase
                    totals[key] += hi - lo
                    color = "unknown" if key == "agent_execution" else key
                    name = SETUP.get(phase, PHASES[color])
                    tip = f"{task} · {name} · +{duration(lo - wave.start)} · {hi - lo:.2f}s"
                    rect(LEFT + (lo - wave.start) * scale, y, (hi - lo) * scale, 26, color, tip)
                if number > 1:
                    width = (end - start) * scale
                    rect(LEFT + (start - wave.start) * scale, y + 27,
                         width - min(width / 4, 1), 3, "retry", task)
            for x, _ in marks[1:]:
                if x < LEFT + wave.wall * scale:
                    rect(x, y, 1, 26, "paper")
            if totals["unknown"] or totals["agent_execution"]:
                unmeasured = True
            for key, x in columns:
                value = f"{100 * totals[key] / wave.wall:.1f}%"
                if (totals["unknown"] or estimated and key == "queue"
                        or totals["agent_execution"] and key in ("queue", "inference", "other")):
                    value = "—"
                text(x, y + 18, value, 14, "inference" if key == "inference" else "muted",
                     700 if key == "inference" else 400, "end")
            y += 37
        y += 24

    x = 34
    for key, name in PHASES.items():
        if key == "unknown" and not unmeasured:
            continue
        rect(x, 131, 18, 13, key)
        text(x + 26, 143, name, 14, "inference" if key == "inference" else "ink")
        x += 68 + 8 * len(name)
    if has_retries:
        rect(x, 139, 21, 4, "retry")
        text(x + 29, 143, "Retry", 14, "retry", 700)

    text(34, y, "Worker slots are inferred from dispatch and finish times. "
         "Setup includes environment setup, agent setup and runner overhead. Gaps between attempts show idle time.", 13, "muted")
    text(34, y + 21, "Queue runs from submission to admission. Inference runs from admission to completion. "
         "Tools covers tool calls, client processing and gaps between requests.", 13, "muted")
    if has_estimates or unmeasured:
        note = "A dash marks an unavailable percentage."
        if has_estimates:
            note += "  * Inference is estimated from trajectories. Queue time cannot be separated from Tools."
        text(34, y + 42, note, 13, "muted")
    return chart


def chart_parser(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--run", action="append", nargs="+", required=True, metavar="ARG",
                        help="WORKERS RUN_DIR [RETRY_DIR ...] (repeat for each wave)")
    parser.add_argument("--label", default="HARD-51", help="heading above the chart title")
    parser.add_argument("--out", type=output_path, required=True, help="output .html or .svg path")
    parser.add_argument("--png", action="store_true", help="also export PNG with GdkPixbuf")
    return parser


def main(argv=None):
    parser = chart_parser(__doc__)
    parser.add_argument("--live", action="store_true", help="show running attempts as unmeasured through now")
    args = parser.parse_args(argv)
    try:
        as_of = time.time() if args.live else None
        waves = [read_wave(int(n), map(Path, paths), as_of=as_of) for n, *paths in args.run]
        render(waves, args.label).write(args.out, png=args.png)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
