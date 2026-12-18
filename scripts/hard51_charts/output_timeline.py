#!/usr/bin/env python3
"""Plot aggregate output tokens per wall second over equal fractions of each run."""

import argparse
from bisect import bisect_right
import csv
import gzip
from io import StringIO
from itertools import pairwise
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from agent_evals.aggregate_hard51 import read_json, read_jsonl
from scripts.hard51_charts.llm_timeline import color
from scripts.hard51_charts.slot_timeline import LEFT, gradient_legend, label_run, read_run, timeline_header
from scripts.hard51_charts.timeline_output import output_path
from scripts.hard51_charts.worker_timeline import duration


def strata_points(path, journal, run):
    """Anchor in-flight journal counts to the native first-token and finish events."""
    if run.slots != 1:
        raise ValueError("Strata progress messages require a single slot")
    first = {row["request_id"]: row["at"] for row in read_jsonl(path / "native-events.jsonl")
             if row["event"] == "first_token"}
    records = {row["id"]: row["output_tokens"] for row in read_jsonl(path / "native-requests.jsonl")}
    if first.keys() != records.keys():
        raise ValueError(f"{path}: missing first-token or output records")
    rows = read_jsonl(journal)
    total = 0
    yield run.marks[0], total
    for key, (admitted, finished) in zip(sorted(first, key=first.get), sorted(run.windows), strict=True):
        start = first[key]
        if not admitted <= start < finished:
            raise ValueError(f"{path}: mismatched Strata request timing")
        # Keep the cumulative count flat through idle time and prefill.
        yield start, total
        for row in rows:
            message = row["MESSAGE"]
            at = int(row["__REALTIME_TIMESTAMP"]) / 1_000_000
            if done := re.match(r"^\[strata\] done: (\d+) tokens", message):
                if int(done[1]) != records[key]:
                    raise ValueError(f"{journal}: output count disagrees with Strata")
                break
            # A final progress line can reach journald just after native completion.
            if start < at < finished and (match := re.search(r": (\d+) of (?:budget|max) ", message)):
                yield at, total + int(match[1])
        else:
            raise ValueError(f"{journal}: incomplete Strata progress journal")
        total += records[key]
        yield finished, total
    if any(row["MESSAGE"].startswith("[strata] done:") for row in rows):
        raise ValueError(f"{journal}: unexpected extra Strata completions")
    if finished < run.marks[-1]:
        yield run.marks[-1], total


def halogen_points(path):
    """Read the server-wide generated-token counter, including in-flight requests."""
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        for row in map(json.loads, stream):
            yield row["at"], row["values"]["llamacpp:tokens_predicted_total"]


def window_rates(points, start, end, count):
    """Interpolate cumulative counts only at window boundaries."""
    times, tokens = zip(*points)
    if (times[0] > start or times[-1] < end or any(b <= a for a, b in pairwise(times))
            or any(b < a for a, b in pairwise(tokens))):
        raise ValueError("expected monotonic output samples covering the full run")

    def at(t):
        i = bisect_right(times, t) - 1
        if times[i] == t:
            return tokens[i]
        fraction = (t - times[i]) / (times[i + 1] - times[i])
        return tokens[i] + fraction * (tokens[i + 1] - tokens[i])

    step = (end - start) / count
    totals = [at(start + i * step) for i in range(count)] + [at(end)]
    return [(b - a) / step for a, b in pairwise(totals)], totals[-1] - totals[0]


def read_output(label, path, progress, count):
    run = read_run(label, path)
    if (path / "native-events.jsonl").is_file():
        points = strata_points(path, progress, run)
        before, after = (read_json(path / f"telemetry-{stage}.json")["totals"]
                         for stage in ("before", "after"))
        expected = after["output_tokens"] - before["output_tokens"]
    else:
        points = halogen_points(progress)
        expected = read_json(path / "metrics.json")["throughput"]["generated_tokens"]
    rates, total = window_rates(points, run.marks[0], run.marks[-1], count)
    if total != expected or total <= 0:
        raise ValueError(f"{label}: observed {total} output tokens, expected {expected}")
    return run, rates, expected


def render(series, shared_peak, writer):
    first, rates, _ = series[0]
    if any(r.tasks != first.tasks or r.workers != first.workers for r, _, _ in series):
        raise ValueError("expected matching tasks and worker counts")
    count = len(rates)
    peak = max(max(values) for _, values, _ in series) if shared_peak else None
    row_height = 80
    footer = 179 + len(series) * row_height
    title = "Output tokens per second over the full run"
    scale = f"the fastest window across all runs ({peak:.1f} tokens/s)" if shared_peak else "each run’s fastest window"
    subtitle = f"Each window spans {100 / count:g}% of the run’s elapsed time. The gradient reaches 100% at {scale}."
    chart = timeline_header(first, title, subtitle, 1000, footer)
    text, rect = chart.text, chart.rect
    columns = (1380, 1458, 1576)
    for x, name, unit in zip(columns, ("Run average", "Peak", "Total"),
                             ("tokens/s", "tokens/s", "tokens")):
        text(x, 145, name, 14, "ink", 700, "end")
        text(x, 163, unit, 13, "muted", anchor="end")

    writer.writerow(["run", "elapsed_pct", "elapsed_s", "interval_s", "output_tokens_per_s",
                     "peak_tokens_per_s", "scale_max_tokens_per_s", "gradient_pct"])
    for index, (run, rates, total) in enumerate(series):
        start, end = run.marks[0], run.marks[-1]
        wall = end - start
        step = wall / count
        row_peak = max(rates)
        maximum = peak if shared_peak else row_peak
        y = 179 + index * row_height
        label_run(chart, run, y, 1000)
        for i, rate in enumerate(rates):
            level = rate / maximum
            writer.writerow([run.label, round(100 * i / count, 1), round(i * step, 6), round(step, 6),
                             round(rate, 6), round(row_peak, 6), round(maximum, 6), round(100 * level, 6)])
            tip = (f"{run.label} · {i / count:.1%}–{(i + 1) / count:.1%} · +{duration(i * step)} to "
                   f"+{duration((i + 1) * step)} · {rate:.2f} tokens/s · {level:.1%} of peak")
            rect(LEFT + i * 1000 / count, y, 1000 / count, 46, color(level), tip)
        for x, value in zip(columns, (f"{total / wall:.1f}", f"{row_peak:.1f}", f"{total:,}")):
            text(x, y + 29, value, 17, "ink", 700, "end")
    rect(36, footer, 1540, 1, "rule")
    text(36, footer + 32, "The run average includes all slots and all elapsed time from first task dispatch to last completion, including idle time.", 14, "ink", 700)
    text(36, footer + 58, "Peak is the highest average output rate in a single window. Ticks mark task completions.", 14, "muted")
    text(36, footer + 84, "Window rates use linear interpolation between recorded token counts. Run totals come from the original counters.", 14, "muted")
    gradient_legend(chart, LEFT + 1000, footer)
    return chart


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="append", nargs=3, metavar=("LABEL", "RUN_DIR", "PROGRESS"), required=True)
    parser.add_argument("--window", choices=("0.1%", "0.5%"), default="0.5%")
    parser.add_argument("--shared-peak", action="store_true", help="use one peak across all runs")
    parser.add_argument("--out", type=output_path, required=True)
    parser.add_argument("--png", action="store_true")
    args = parser.parse_args(argv)
    try:
        count = round(100 / float(args.window[:-1]))
        series = [read_output(label, Path(path), Path(progress), count) for label, path, progress in args.run]
        stream = StringIO()
        render(series, args.shared_peak, csv.writer(stream)).write(args.out, png=args.png)
        args.out.with_suffix(".csv").write_text(stream.getvalue(), encoding="utf-8", newline="")
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
