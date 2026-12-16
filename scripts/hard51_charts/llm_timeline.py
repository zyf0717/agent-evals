#!/usr/bin/env python3
"""Plot single-slot LLM utilization over completed waves and export 30-second samples."""

import csv
from io import StringIO
from math import ceil
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.hard51_charts.worker_timeline import (
    INK, MUTED, TEAL, canvas, chart_parser, duration, read_wave, save_png, ticks,
)
from agent_evals.aggregate_hard51 import read_json
from agent_evals.harbor import verifier_result

STEP = 30
LEFT, RIGHT = 165, 1245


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
    stops = [(234, 241, 244), (178, 224, 219), (80, 186, 174), (17, 128, 139), (9, 59, 91)]
    i = min(int(4 * value), 3)
    return "#" + "".join(f"{round(a + (b - a) * (4 * value - i)):02x}"
                         for a, b in zip(stops[i], stops[i + 1]))


def render(waves, label, writer):
    footer = 186 + len(waves) * 65
    title = "LLM utilization by worker count"
    svg, text, rect = canvas(1596, footer + 102, f"{label} · {title}")
    text(36, 35, label, 15, TEAL, 700)
    text(36, 79, title, 33, INK, 700)
    text(36, 111, "One inference slot  ·  Elapsed time includes setup, verification and retries", 17, MUTED)
    text(36, 162, "Run", 16, INK, 700)
    longest = max(w.wall for w in waves)
    axis = ceil(longest / 3600) * 3600 if longest >= 3600 else longest
    scale = (RIGHT - LEFT) / axis
    marks = list(ticks(axis))
    for seconds, tick in marks:
        text(LEFT + seconds * scale, 162, tick, 14, MUTED, anchor="middle")
    for x, name in [(1334, "Mean"), (1460, "Idle"), (1560, "Tasks/h")]:
        text(x, 162, name, 15, INK, 700, "end")

    writer.writerow(["run", "elapsed_s", "interval_s", "busy_s", "utilization_pct"])
    for index, wave in enumerate(waves):
        tasks = completed_tasks(wave)
        bins = busy_bins(wave)
        run = f"C{len(wave.lanes)}"
        estimated = any(rows[0].queued is None for rows in wave.requests.values())
        y = 183 + 65 * index
        text(36, y + 16, run + (" *" if estimated else ""), 18, TEAL, 700)
        text(36, y + 38, duration(wave.wall), 14, MUTED)
        for i, busy in enumerate(bins):
            start = i * STEP
            interval = min(STEP, wave.wall - start)
            share = busy / interval
            writer.writerow([run, start, round(interval, 6), round(busy, 6), round(share * 100, 6)])
            rect(LEFT + start * scale, y, interval * scale, 42, color(share),
                 f"{run} · +{duration(start)} · {share:.1%} busy")
        for seconds, _ in marks[1:]:
            if seconds < wave.wall:
                rect(LEFT + seconds * scale, y - 5, 1, 5, "#a0b8bc")
        text(1334, y + 27, f"{sum(bins) / wave.wall:.1%}", 18, INK, 700, "end")
        text(1460, y + 27, duration(wave.wall - sum(bins)), 15, MUTED, anchor="end")
        text(1560, y + 27, f"{tasks * 3600 / wave.wall:.2f}", 18, INK, 700, "end")

    rect(36, footer, 1524, 1, "#d9e5e8")
    text(36, footer + 31, "Each cell covers up to 30 seconds. Darker shades show more time in prefill "
         "and decode. White space follows the end of each run.", 14, MUTED)
    text(36, footer + 61, "* Estimated from trajectory response timings. Other rows use Strata request logs.",
         14, MUTED)
    for i in range(400):
        rect(1156 + i, footer + 20, 1, 16, color(i / 399))
    for i in range(5):
        text(1156 + i * 100, footer + 59, f"{25 * i}%", 13, MUTED, anchor="middle")
    ET.indent(svg)
    return ET.tostring(svg, encoding="unicode") + "\n"


def main(argv=None):
    parser = chart_parser(__doc__)
    args = parser.parse_args(argv)
    if args.out.suffix.lower() != ".svg":
        parser.error("--out must end in .svg")
    try:
        waves = [read_wave(int(n), map(Path, paths)) for n, *paths in args.run]
        samples = StringIO()
        chart = render(waves, args.label, csv.writer(samples))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.with_suffix(".csv").write_text(samples.getvalue(), encoding="utf-8", newline="")
        args.out.write_text(chart, encoding="utf-8")
        if args.png:
            save_png(args.out)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
