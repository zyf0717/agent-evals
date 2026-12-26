"""Pool comparable HARD-51 trials across engines and current study revisions."""

import csv
import json
import re
from collections import defaultdict
from datetime import date
from html import escape
from itertools import groupby
from operator import itemgetter

from common import BENCHMARK, OUT, ROOT, scored_rows, write_chart
from leaderboard import chart_row, local_entry, scale_entries
from repositories import manifest

# First public release of the named model, shared by all its checkpoints.
MODEL_RELEASES = {
    # https://research.meta.ai/blog/muse-glimmer-1-5
    "Muse Glimmer 1.5 30B": date(2026, 12, 18),
    # https://mistral.ai/news/mistral-5/
    "Mistral 5 Nano": date(2026, 12, 17),
    # https://github.com/QwenLM/Qwen4#news
    "Qwen4-35B-A3B": date(2026, 12, 4),
    "Qwen3.8-Flash-Next": date(2026, 8, 26),
}

# Display groups only. Keep the exact checkpoint in comparison keys and exports.
QUANT_GROUPS = {
    "HT4": "Q4",
    "INT4": "Q4",
    "MXFP4": "Q4",
    "MXFP4 + Q4/Q5/Q6": "Q4",
    "NVFP4": "Q4",
    "Peonist Halogen v2 checkpoint": "Q4",
    "UD-IQ4_XS": "Q4",
}

# These historical pools already combine direct and replay grades from the pinned verifier.
MIXED_GRADING = {
    ("Qwen3.8-Flash-Next", "Peonist Halogen v2 checkpoint", "xhigh"),
    ("Qwen4-35B-A3B", "UD-IQ4_XS", "high"),
}


def comparison_settings(key, meta, run):
    model = meta["model"]
    verifier = run["verifier"]
    replay = "Pinned upstream verifier on an independent exact patch replay"
    # Replay harness revisions can differ while grading with the same pinned task verifier.
    if re.fullmatch(replay + r"( \([a-f0-9]{40}\))?", verifier):
        verifier = "Pinned upstream task verifier" if key in MIXED_GRADING else replay
    return {
        "artifact": model["artifact"], "context_tokens": model["context_tokens"],
        "benchmark_sha": meta["benchmark_sha"], "task_set_sha256": meta["task_set_sha256"],
        "agent": run["agent"], "runner": run["runner"], "sampling": run["sampling"],
        "verifier": verifier,
    }


def cumulative_runs(benchmark=BENCHMARK):
    # The public index omits superseded studies and has one row per cohort.
    with (benchmark / "results.csv").open(newline="", encoding="utf-8") as stream:
        studies = sorted({row["study"] for row in csv.DictReader(stream)})
    runs = defaultdict(list)
    tasks = defaultdict(lambda: defaultdict(list))
    settings = {}
    for study in studies:
        path = benchmark / "studies" / study
        meta = json.loads((path / "metadata.json").read_bytes())
        model = meta["model"]
        trials = defaultdict(list)
        for row in scored_rows(path):
            tokens = int(row["predicted_n"]) if row["predicted_n"] else None
            trials[row["run"]].append((row["task_id"], row["outcome"] == "pass", tokens))
        for run in meta["runs"]:
            rows = trials[run["id"]]
            if not rows or run["agent"].partition(" ")[0] != "mini-swe-agent":
                continue
            key = model["name"], model["quantization"], run["sampling"]["reasoning_effort"]
            current = comparison_settings(key, meta, run)
            previous = settings.setdefault(key, current)
            for field, value in current.items():
                if previous[field] != value:
                    raise ValueError(f"{study}/{run['id']}: incompatible {field} for {key}")
            for task, passed, tokens in rows:
                tasks[key][task].append((passed, tokens))
            runs[key].append({
                "quantization": model["quantization"],
                "study": study, "run": run["id"], "date": run["date"], "engine": run["engine"],
                "hardware": run.get("hardware", model["hardware"]), "concurrency": run["concurrency"],
                "passed": sum(passed for _, passed, _ in rows), "scored": len(rows),
            })
    return runs, {key: tasks[key] for key in sorted(tasks)}


def output_stats(trials):
    # Require the same denominator as the pass rate, even for partially timed runs.
    counts = [tokens for _, tokens in trials]
    if not counts or None in counts:
        return None, None
    total = sum(counts)
    return total, total / len(counts)


def display_groups(scores):
    """Show newest models first in the tables, with undated models last."""
    def release_order(key):
        model, quant, effort = key
        return -MODEL_RELEASES.get(model, date.min).toordinal(), model, effort, quant

    groups = defaultdict(list)
    for key in sorted(scores, key=release_order):
        model, quant, effort = key
        groups[model, QUANT_GROUPS.get(quant, quant), effort].append(key)
    return groups


def score_row(label, counts, groups):
    cells = []
    for keys in groups.values():
        p = sum(counts[key][0] for key in keys)
        n = sum(counts[key][1] for key in keys)
        if n:
            rate = f"{100 * p / n:.2f}".rstrip("0").rstrip(".")
            cells.append(f'<span style="--rate:{rate}">{p}/{n} ({rate}%)</span>')
        else:
            cells.append('<span>—</span>')
    return f'<span>{escape(label)}</span>' + "".join(cells)


def repository_rows(scores, groups):
    rows = []
    with (OUT / "cumulative.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["repository", "task_id", "model", "quantization", "effort", "passed", "scored",
                         "output_tokens", "mean_output_tokens"])
        for repo, tasks in manifest().items():
            totals = {key: [0, 0] for key in scores}
            details = []
            for task, revision in tasks:
                counts = {}
                for key in scores:
                    results = scores[key][task]
                    passed, scored = sum(p for p, _ in results), len(results)
                    tokens, mean = output_stats(results)
                    counts[key] = passed, scored
                    totals[key][0] += passed
                    totals[key][1] += scored
                    writer.writerow([repo, task, *key, passed, scored,
                                     tokens, f"{mean:.2f}" if mean is not None else ""])
                details.append(f'<div>{score_row(revision, counts, groups)}</div>')
            rows.append(f'<details><summary>{score_row(repo, totals, groups)}</summary>{"".join(details)}</details>')
    return "\n".join(rows)


def breakdown(runs):
    groups = defaultdict(list)
    for run in runs:
        groups[run["quantization"], run["engine"], run["hardware"], run["concurrency"]].append(run)
    rows = []
    for (quant, engine, hardware, workers), group in sorted(groups.items()):
        passed = sum(r["passed"] for r in group)
        scored = sum(r["scored"] for r in group)
        rows.append(f"<tr><td>{escape(quant)}</td><td>{escape(engine)}</td><td>{escape(hardware)}</td>"
                    f"<td>{workers}</td><td>{len(group)}</td><td>{passed}/{scored}</td><td>{passed / scored:.2%}</td></tr>")
    return ('<div class="breakdown"><table><thead><tr><th>Quantization</th><th>Engine</th><th>Hardware</th>'
            '<th>Workers</th><th>Runs</th><th>Passed / scored</th><th>Pass rate</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table></div>")


def leaderboard_rows(runs, groups):
    entries = [(entry[1], chart_row(*entry)) for entry in scale_entries()]
    for (model, label, effort), keys in groups.items():
        pooled = sorted((run for key in keys for run in runs[key]), key=itemgetter("date"))
        counts = [(run["passed"], run["scored"]) for run in pooled]
        entry = local_entry(f"{model} · {label}", effort, counts)
        entries.append((entry[1], chart_row(*entry, breakdown_html=breakdown(pooled), effort=effort)))
    return "\n".join(html for _, html in sorted(entries, key=itemgetter(0), reverse=True))


def write_runs(runs):
    with (OUT / "cumulative-runs.csv").open("w", newline="", encoding="utf-8") as stream:
        fields = ["model", "quantization", "effort", "study", "run", "date", "engine",
                  "hardware", "concurrency", "passed", "scored"]
        writer = csv.DictWriter(stream, fields, lineterminator="\n")
        writer.writeheader()
        for model, quant, effort in sorted(runs):
            for run in runs[model, quant, effort]:
                writer.writerow(dict(model=model, effort=effort, **run))


def group_sizes(order, by):
    """Map each group's first row to its span in the repository header."""
    sizes = {}
    for _, group in groupby(order, key=by):
        rows = list(group)
        sizes[rows[0]] = len(rows)
    return sizes


def group_headings(sizes, field):
    headings = []
    for key, n in sizes.items():
        label = escape(key[field])
        attribute = f' data-effort="{label}"' if field == 2 else ""
        headings.append(f'<span{attribute} style="grid-column:span {n}"><b>{label}</b></span>')
    return "".join(headings)


def summary_stats(keys, runs, scores):
    trials = [trial for key in keys for task in scores[key].values() for trial in task]
    passed = sum(p for p, _ in trials)
    _, mean = output_stats(trials)
    return (sum(len(runs[key]) for key in keys), f"{passed}/{len(trials)}",
            f"{passed / len(trials):.2%}", f"{mean:,.0f}" if mean is not None else "—")


def summary_cells(count, fraction, rate, average):
    unit = "run" if count == 1 else "runs"
    return (f'<td class="rate" style="--rate:{rate}"><strong>{rate}</strong></td>'
            f'<td>{fraction}</td><td>{count}<span> {unit}</span></td>'
            f'<td>{average}<span> avg. output tokens</span></td>')


def summary_tables(groups, runs, scores):
    results = []
    overview = ["| Model | Effort | Quantization | Runs | Passed / scored | Pass rate |",
                "| --- | --- | --- | ---: | ---: | ---: |"]
    previous_model = None
    for (model, label, effort), keys in groups.items():
        stats = summary_stats(keys, runs, scores)
        count, fraction, rate, _ = stats
        details = []
        toggle = f'<details><summary>{escape(label)}</summary>'
        if len(keys) == 1:
            # The summary already shows this checkpoint's statistics.
            quant = keys[0][1]
            cell = escape(quant) if label == quant else toggle + escape(quant) + "</details>"
            markdown = cell
        else:
            lines = []
            for key in keys:
                quant = escape(key[1])
                variant = summary_stats([key], runs, scores)
                n, score, percent, _ = variant
                lines.append(f"{quant} · {n} {'run' if n == 1 else 'runs'} · {score} ({percent})")
                details.append(f'<tr><th scope="row">{quant}</th>{summary_cells(*variant)}</tr>')
            cell = toggle + "</details>"
            markdown = toggle + "<br>".join(lines) + "</details>"

        model_label = model if model != previous_model else ""
        bold = f"**{model}**" if model_label else ""
        overview.append(f"| {bold} | {effort} | {markdown} | {count} | {fraction} | {rate} |")
        results.append(
            f'<tbody data-effort="{escape(effort)}"><tr><th scope="rowgroup" rowspan="0">{escape(model_label)}</th>'
            f'<th class="effort" rowspan="0" data-model="{escape(model)}"><span>{escape(effort)}</span></th>'
            f'<th scope="row">{cell}</th>{summary_cells(*stats)}</tr>'
            + "".join(details) + "</tbody>")
        previous_model = model
    return "\n".join(results), "\n".join(overview)


def main():
    runs, scores = cumulative_runs()
    all_runs = [run for group in runs.values() for run in group]
    groups = display_groups(scores)
    models = group_sizes(groups, itemgetter(0))
    efforts = group_sizes(groups, itemgetter(0, 2))
    results, overview = summary_tables(groups, runs, scores)
    OUT.mkdir(exist_ok=True)
    write_runs(runs)
    write_chart("cumulative.html", "cumulative.html", latest=max(run["date"] for run in all_runs),
                runs=len(all_runs), scored=f'{sum(run["scored"] for run in all_runs):,}',
                count=len(groups), models=group_headings(models, 0), efforts=group_headings(efforts, 2),
                columns="".join(f"<span>{escape(label)}</span>" for _, label, _ in groups),
                results=results,
                leaderboard=leaderboard_rows(runs, groups),
                repositories=repository_rows(scores, groups))
    readme = ROOT / "README.md"
    before, rest = readme.read_text().split("<!-- cumulative:start -->")
    _, after = rest.split("<!-- cumulative:end -->")
    readme.write_text(before + "<!-- cumulative:start -->\n" + overview
                      + "\n<!-- cumulative:end -->" + after)


if __name__ == "__main__":
    main()
