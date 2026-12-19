"""Pool selected HARD-51 configurations across current study revisions."""

import csv
import json
from collections import defaultdict
from html import escape

from common import BENCHMARK, OUT, scored_trials, write_chart
from leaderboard import chart_row, local_entry, scale_entries
from repositories import manifest

GROUPS = {
    ("Qwen4-35B-A3B", "UD-IQ4_XS", "Strata", "xhigh"): "Qwen4",
    ("Qwen3.8-Flash-Next", "Peonist Halogen v2 checkpoint", "Halogen", "xhigh"): "Flash-Next",
    ("Qwen4-35B-A3B", "UD-IQ4_XS", "Strata", "high"): "Qwen4",
}


def cumulative_runs():
    # The public index omits superseded studies and has one row per cohort.
    with (BENCHMARK / "results.csv").open(newline="", encoding="utf-8") as stream:
        studies = sorted({row["study"] for row in csv.DictReader(stream)})
    runs = {key: [] for key in GROUPS}
    tasks = {key: defaultdict(list) for key in GROUPS}
    dates = []
    for study in studies:
        path = BENCHMARK / "studies" / study
        meta = json.loads((path / "metadata.json").read_bytes())
        model = meta["model"]
        selected = {}
        for run in meta["runs"]:
            key = (model["name"], model["quantization"], run["engine"].split()[0],
                   run["sampling"]["reasoning_effort"])
            if key in GROUPS:
                selected[run["id"]] = key, []
                dates.append(run["date"])
        for _, run, task, passed in scored_trials(path):
            if run in selected:
                key, trials = selected[run]
                trials.append(passed)
                tasks[key][task].append(passed)
        for key, trials in selected.values():
            if trials:
                runs[key].append((sum(trials), len(trials)))
    return runs, tasks, max(dates)


def score_row(label, counts):
    cells = [f'<span style="--rate:{100 * p / n:.2f}%">{p}/{n}</span>' if n else '<span>—</span>'
             for p, n in counts]
    return f'<span>{escape(label)}</span>' + "".join(cells)


def repository_rows(scores):
    rows = []
    with (OUT / "cumulative.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["repository", "task_id", "model", "engine", "effort", "passed", "scored"])
        for repo, tasks in manifest().items():
            totals = [[0, 0] for _ in GROUPS]
            details = []
            for task, revision in tasks:
                counts = []
                for total, key in zip(totals, GROUPS):
                    model, _, engine, effort = key
                    results = scores[key][task]
                    passed, scored = sum(results), len(results)
                    counts.append((passed, scored))
                    total[0] += passed
                    total[1] += scored
                    writer.writerow([repo, task, model, engine, effort, passed, scored])
                details.append(f'<div>{score_row(revision, counts)}</div>')
            rows.append(f'<details><summary>{score_row(repo, totals)}</summary>{"".join(details)}</details>')
    return "\n".join(rows)


def main():
    runs, scores, latest = cumulative_runs()
    entries = scale_entries()
    cards = []
    columns = []
    for key, counts in runs.items():
        model, _, engine, effort = key
        entry = local_entry(model, effort, counts)
        entries.append(entry)
        passed = sum(p for p, _ in counts)
        scored = sum(n for _, n in counts)
        columns.append(f'<span>{GROUPS[key]}<br>{effort}</span>')
        cards.append(f'<div><b>{model}</b><span>{engine} · {effort}</span>'
                     f'<strong>{entry[1]:.2f}%</strong><span>{passed}/{scored} · {len(counts)} runs</span></div>')
    ranked = sorted(entries, key=lambda entry: entry[1], reverse=True)
    OUT.mkdir(exist_ok=True)
    write_chart("cumulative.html", "cumulative.html", latest=latest,
                columns="".join(columns), cards="\n".join(cards),
                leaderboard="\n".join(chart_row(*row) for row in ranked),
                repositories=repository_rows(scores))


if __name__ == "__main__":
    main()
