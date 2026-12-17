#!/usr/bin/env python3
"""Plot single-slot LLM utilization over completed waves and export 30-second samples."""

import csv
from io import StringIO
from math import ceil
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.hard51_charts.timeline_output import Canvas
from scripts.hard51_charts.worker_timeline import chart_parser, duration, read_wave, ticks
from agent_evals.aggregate_hard51 import read_json
from agent_evals.harbor import verifier_result

STEP = 30
LEFT, RIGHT = 165, 1125


def busy_bins(wave):
    """Intersect each prefill + decode interval with the wave's elapsed-time bins."""
    bins = [0.0] * ceil(wave.wall / STEP)
    requests = sorted((r for rows in wave.requests.values() for r in rows), key=lambda r: r.finished)
    previous = wave.start
    for request in requests:
        if not previous <= request.admitted <= request.finished <= wave.start + wave.wall:
            raise ValueError("expected a single inference slot and non-overlapping request intervals")
        previous = request.finished
        end = request.finished - wave.start
        start = max(request.admitted, request.finished - request.busy) - wave.start
        if not start <= end:
            raise ValueError("invalid request duration")
        for i in range(int(start // STEP), ceil(end / STEP)):
            bins[i] += min(end, (i + 1) * STEP) - max(start, i * STEP)
    return bins


def completed_tasks(wave):
    """Count each task/trial reaching a verifier verdict once, regardless of pass or fail."""
    completed = set()
    for lane in wave.lanes:
        for trial, _ in lane:
            if not trial.result:
                raise ValueError(f"{trial.key}: missing trial result")
            result = read_json(trial.result)
            if result.get("agent_execution") and not wave.requests.get(trial):
                raise ValueError(f"{trial.key}: missing agent request timings")
            if trial.reward is not None or verifier_result(result)["reward"] in (0, 1):
                completed.add(trial.key)
    return len(completed)


def color(value):
    """Map busy fraction to increasing contrast against each background."""
    light = [(234, 241, 244), (178, 224, 219), (80, 186, 174), (17, 128, 139), (9, 59, 91)]
    dark = [(37, 55, 71), (27, 94, 110), (19, 144, 150), (71, 197, 181), (167, 244, 220)]
    i = min(int(4 * value), 3)

    def interpolate(stops):
        return "#" + "".join(f"{round(a + (b - a) * (4 * value - i)):02x}"
                             for a, b in zip(stops[i], stops[i + 1]))

    return interpolate(light), interpolate(dark)


def render(waves, label, writer):
    footer = 186 + len(waves) * 65
    title = "LLM utilization by worker count"
    chart = Canvas(1596, footer + 102, f"{label} · {title}")
    text, rect = chart.text, chart.rect
    text(36, 35, label, 15, "teal", 700)
    text(36, 79, title, 33, "ink", 700)
    text(36, 111, "One inference slot  ·  Elapsed time from first dispatch to last completion", 17, "muted")
    text(36, 162, "Run", 16, "ink", 700)
    longest = max(w.wall for w in waves)
    axis = ceil(longest / 3600) * 3600 if longest >= 3600 else longest
    scale = (RIGHT - LEFT) / axis
    if STEP * scale >= 1:
        # Avoid pale seams between adjacent cells without hiding subpixel intervals.
        chart.root.set("shape-rendering", "crispEdges")
    marks = list(ticks(axis))
    for seconds, tick in marks:
        text(LEFT + seconds * scale, 162, tick, 14, "muted", anchor="middle")
    for x, name in [(1240, "Occupied"), (1334, "Busy"), (1460, "Idle"), (1560, "Tasks/h")]:
        text(x, 162, name, 15, "ink", 700, "end")

    writer.writerow(["run", "elapsed_s", "interval_s", "busy_s", "utilization_pct"])
    has_estimates = False
    for index, wave in enumerate(waves):
        tasks = completed_tasks(wave)
        bins = busy_bins(wave)
        run = f"C{len(wave.lanes)}"
        estimated = any(rows[0].queued is None for rows in wave.requests.values())
        has_estimates |= estimated
        y = 183 + 65 * index
        text(36, y + 16, run + (" *" if estimated else ""), 18, "teal", 700)
        text(36, y + 38, duration(wave.wall), 14, "muted")
        for i, busy in enumerate(bins):
            start = i * STEP
            interval = min(STEP, wave.wall - start)
            share = busy / interval
            writer.writerow([run, start, round(interval, 6), round(busy, 6), round(share * 100, 6)])
            rect(LEFT + start * scale, y, interval * scale, 42, color(share),
                 f"{run} · +{duration(start)} · {share:.1%} busy")
        for seconds, _ in marks[1:]:
            if seconds < wave.wall:
                rect(LEFT + seconds * scale, y - 5, 1, 5, "tick")
        occupied = sum(r.finished - r.admitted for rows in wave.requests.values() for r in rows)
        text(1240, y + 27, "—" if estimated else f"{occupied / wave.wall:.1%}", 16, "muted", anchor="end")
        text(1334, y + 27, f"{sum(bins) / wave.wall:.1%}", 18, "ink", 700, "end")
        text(1460, y + 27, duration(wave.wall - sum(bins)), 15, "muted", anchor="end")
        text(1560, y + 27, f"{tasks * 3600 / wave.wall:.2f}", 18, "ink", 700, "end")

    rect(36, footer, 1524, 1, "rule")
    text(36, footer + 31, "Each cell shows the share of up to 30 seconds spent in prefill and decode. "
         "Busy is the average over the full run.", 14, "muted")
    text(36, footer + 57, "Occupied covers admission to completion, including server overhead. "
         "Idle is the time outside prefill and decode.", 14, "muted")
    if has_estimates:
        text(36, footer + 83, "* Estimated from trajectory timings. Slot occupancy is unavailable for these runs.",
             14, "muted")
    for i in range(400):
        rect(1156 + i, footer + 20, 1, 16, color(i / 399))
    for i in range(5):
        text(1156 + i * 100, footer + 59, f"{25 * i}%", 13, "muted", anchor="middle")
    return chart


def main(argv=None):
    parser = chart_parser(__doc__)
    args = parser.parse_args(argv)
    try:
        waves = [read_wave(int(n), map(Path, paths)) for n, *paths in args.run]
        samples = StringIO()
        render(waves, args.label, csv.writer(samples)).write(args.out, png=args.png)
        args.out.with_suffix(".csv").write_text(samples.getvalue(), encoding="utf-8", newline="")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
