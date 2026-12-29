"""Render both articles' leaderboards against the same dated Scale snapshot."""

import csv
import json
from collections import defaultdict
from html import escape
from statistics import stdev

from common import HALOGEN, HERE, QWEN4, scored_trials, write_chart

SCALE_SNAPSHOT = HERE / "scale-hard-2026-12-07.csv"


def local_entries(study, model):
    groups = defaultdict(lambda: defaultdict(list))
    for effort, run, _, passed in scored_trials(study):
        groups[effort][run].append(passed)
    for effort, runs in groups.items():
        counts = [(sum(trials), len(trials)) for trials in runs.values()]
        yield local_entry(model, effort, counts, [100 * p / n for p, n in counts])


def local_entry(model, effort, counts, rates, *, score=None):
    """Keep the benchmark's aggregate score and weight each run equally for spread."""
    passes = sum(p for p, _ in counts)
    scored = sum(n for _, n in counts)
    if score is None:
        score = 100 * passes / scored
    detail = f"mini-swe-agent · {effort} · {passes}/{scored} trials passed."
    bounds = {}
    if len(rates) > 1:
        sd = stdev(rates)
        low, high = min(rates), max(rates)
        bounds = {"sd": (max(0, score - sd), min(100, score + sd)), "range": (low, high)}
        run_counts = ", ".join(f"{p}/{n}" for p, n in counts)
        detail += (f" Run counts {run_counts}. Run SD {sd:.2f} pp. "
                   f"Observed range {low:.2f}–{high:.2f}%.")
    return f"{model} ({effort})", score, detail, bounds


def chart_row(name, score, detail, bounds, *, breakdown_html="", effort="", agent=""):
    whiskers = "".join(
        f'<span class="whisker {mode}" style="left: {low:.5f}%; width: {high - low:.5f}%"></span>'
        for mode, (low, high) in (bounds or {}).items()
    )
    attribute = f' data-effort="{escape(effort)}"' if effort else ""
    if agent:
        attribute += f' data-agent="{escape(agent)}"'
    kind = "published" if bounds is None else "local"
    return (f'<details class="{kind}"{attribute}><summary title="{escape(detail)}">'
            f'<span>{escape(name)}</span><span class="track" aria-hidden="true">'
            f'<span class="bar" style="width: {score:.5f}%"></span>{whiskers}</span>'
            f'<strong>{score:.2f}%</strong></summary><p>{escape(detail)}</p>{breakdown_html}</details>')


def scale_entries():
    with SCALE_SNAPSHOT.open(encoding="utf-8", newline="") as stream:
        return [(r["model"], float(r["score_percent"]), r["setup"], None) for r in csv.DictReader(stream)]


def main():
    entries = scale_entries()
    halogen = list(local_entries(HALOGEN, "Halogen Flash Next"))
    qwen4 = list(local_entries(QWEN4, "Qwen4-35B-A3B"))
    for slug, local in [("halogen", halogen), ("qwen4", halogen + qwen4)]:
        ranked = sorted(entries + local, key=lambda row: row[1], reverse=True)
        write_chart(f"{slug}-leaderboard.html", "leaderboard.html",
                    rows="\n".join(chart_row(*row) for row in ranked),
                    entries=json.dumps(entries + local, indent=2).replace("<", "\\u003c"))


if __name__ == "__main__":
    main()
