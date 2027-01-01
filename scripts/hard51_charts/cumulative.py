"""Render the shared dashboard from each benchmark's current public studies."""

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from html import escape
from itertools import groupby
from operator import itemgetter

from common import BENCHMARK, OUT, ROOT, scored_rows, write_chart
from leaderboard import SCALE_SNAPSHOT, chart_row, local_entry, scale_entries
from repositories import manifest

sys.path.insert(0, str(ROOT / "src"))
from agent_evals.publication import MINI, task_rate, task_scores

DEEPSWE = ROOT / "benchmarks/deepswe-mini"
MINI_TASKS = json.loads((ROOT / "tasks/deepswe-mini.json").read_bytes())
MINI_SNAPSHOT = DEEPSWE / "leaderboard-2026-12-26.json"
RAW = "https://raw.githubusercontent.com/zyf0717/agent-evals/main"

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
    "EXL3 4.05 bpw": "Q4",
    "HT4": "Q4",
    "INT4": "Q4",
    "MXFP4": "Q4",
    "MXFP4 + Q4/Q5/Q6": "Q4",
    "NVFP4": "Q4",
    "Peonist Halogen v2 checkpoint": "Q4",
    "UD-IQ4_XS": "Q4",
    "UD-Q4_K_XL": "Q4",
    "UD-Q4_K_XL (Basalt)": "Q4",
}

# Principal target weight formats for checkpoints with abbreviated labels.
QUANT_LABELS = {
    ("Mistral 5 Nano", "MXFP4"): "MXFP4 + MXFP8",
    ("Qwen4-35B-A3B", "NVFP4"): "NVFP4 + INT8",
    ("Qwen4-35B-A3B", "UD-Q4_K_XL"): "UD-Q4_K_XL (GGUF)",
    ("Qwen3.8-Flash-Next", "Peonist Halogen v2 checkpoint"): "4-bit + 6-bit (v2)",
}

# The Basalt pack comes from the same Qwen4 GGUF shards. Keep the artifact
# labels separate in the engine breakdown and CSV exports.
SUMMARY_QUANT_LABELS = {
    ("Qwen4-35B-A3B", "UD-Q4_K_XL"): "UD-Q4_K_XL",
    ("Qwen4-35B-A3B", "UD-Q4_K_XL (Basalt)"): "UD-Q4_K_XL",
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
            trials[row["run"]].append(row)
        for run in meta["runs"]:
            rows = trials[run["id"]]
            if not rows or run["agent"].partition(" ")[0] != "mini-swe-agent":
                continue
            extra = {}
            if meta["task_set"] == MINI:
                by_task = task_scores(rows)
                if by_task.keys() != set(MINI_TASKS):
                    continue
                workers = Counter(int(row["workers"]) for row in rows)
                mix = ", ".join(f"{n} × C{w}" for w, n in sorted(workers.items(), reverse=True))
                verified = [r for r in rows if r.get("recovery") not in ("manual_timeout", "model_failure")]
                extra = dict(by_task=by_task, worker_mix=mix, manual_timeouts=len(rows) - len(verified),
                             verified_within_3h=sum(bool(r.get("agent_seconds")) and float(r["agent_seconds"]) <= 10800
                                                    for r in verified))
            key = model["name"], model["quantization"], run["sampling"]["reasoning_effort"]
            current = comparison_settings(key, meta, run)
            previous = settings.setdefault(key, current)
            for field, value in current.items():
                if previous[field] != value:
                    raise ValueError(f"{study}/{run['id']}: incompatible {field} for {key}")
            for row in rows:
                tokens = int(row["predicted_n"]) if row["predicted_n"] else None
                tasks[key][row["task_id"]].append((row["outcome"] == "pass", tokens))
            runs[key].append({
                "quantization": model["quantization"],
                "study": study, "run": run["id"], "date": run["date"], "engine": run["engine"],
                "hardware": run.get("hardware", model["hardware"]), "concurrency": run["concurrency"],
                "passed": sum(row["outcome"] == "pass" for row in rows), "scored": len(rows), **extra,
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
        p = sum(counts[key][0] for key in keys if key in counts)
        n = sum(counts[key][1] for key in keys if key in counts)
        if n:
            rate = f"{100 * p / n:.2f}".rstrip("0").rstrip(".")
            cells.append(f'<span style="--rate:{rate}">{p}/{n} ({rate}%)</span>')
        else:
            cells.append('<span>—</span>')
    return f'<span>{escape(label)}</span>' + "".join(cells)


def repository_rows(scores, groups, *, mini=False):
    rows = []
    folder = DEEPSWE / "charts" if mini else OUT
    repositories = {"": [(task, task) for task in MINI_TASKS]} if mini else manifest()
    with (folder / "cumulative.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        fields = ["task_id", "model", "quantization", "effort", "passed", "scored",
                  "output_tokens", "mean_output_tokens"]
        writer.writerow(fields if mini else ["repository", *fields])
        for repo, tasks in repositories.items():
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
                    row = [task, *key, passed, scored, tokens, f"{mean:.2f}" if mean is not None else ""]
                    writer.writerow(row if mini else [repo, *row])
                details.append(f'<div>{score_row(revision, counts, groups)}</div>')
            if mini:
                rows.extend(details)
            else:
                rows.append(f'<details><summary>{score_row(repo, totals, groups)}</summary>{"".join(details)}</details>')
    return "\n".join(rows)


def rate(runs):
    if "by_task" in runs[0]:
        return task_rate([p for run in runs for p in run["by_task"][task]] for task in MINI_TASKS)
    return sum(r["passed"] for r in runs) / sum(r["scored"] for r in runs)


def quant_label(model, quant):
    return QUANT_LABELS.get((model, quant), quant)


def breakdown(model, runs):
    groups = defaultdict(list)
    for run in runs:
        workers = run.get("worker_mix", run["concurrency"])
        groups[run["quantization"], run["engine"], run["hardware"], workers].append(run)
    rows = []
    for (quant, engine, hardware, workers), group in sorted(groups.items()):
        engine = re.sub(r"^(Gufo \d+\.\d+\.\d+) \([0-9a-f]{7,40}\)$", r"\1", engine)
        passed = sum(r["passed"] for r in group)
        scored = sum(r["scored"] for r in group)
        rows.append(f"<tr><td>{escape(quant_label(model, quant))}</td><td>{escape(engine)}</td><td>{escape(hardware)}</td>"
                    f"<td>{workers}</td><td>{len(group)}</td><td>{passed}/{scored}</td><td>{rate(group):.2%}</td></tr>")
    return ('<div class="breakdown"><table><thead><tr><th>Quantization</th><th>Engine</th><th>Hardware</th>'
            '<th>Workers</th><th>Runs</th><th>Passed / scored</th><th>Pass rate</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table></div>")


def mini_entries():
    snapshot = json.loads(MINI_SNAPSHOT.read_bytes())
    config = json.loads((ROOT / "configs/deepswe-mini.json").read_bytes())
    if snapshot["task_ids"] != MINI_TASKS or snapshot["dataset_revision"] != config["dataset_revision"]:
        raise ValueError("DeepSWE-mini snapshot differs from the pinned task selection")
    for row in snapshot["entries"]:
        score = row["score_percent"]
        if row["tasks_scored"] != len(MINI_TASKS) or score is None:
            raise ValueError("incomplete DeepSWE-mini leaderboard entry")
        yield score, chart_row(row["label"], score, row["setup"], None, agent=row["agent"])


def leaderboard_rows(runs, groups, *, mini=False):
    entries = list(mini_entries()) if mini else [(entry[1], chart_row(*entry)) for entry in scale_entries()]
    for (model, label, effort), keys in groups.items():
        pooled = sorted((r for key in keys for r in runs.get(key, [])), key=itemgetter("date"))
        if not pooled:
            continue
        score = 100 * rate(pooled)
        counts = [(r["passed"], r["scored"]) for r in pooled]
        entry = local_entry(f"{model} · {label}", effort, counts, [100 * rate([r]) for r in pooled], score=score)
        row = chart_row(*entry, breakdown_html=breakdown(model, pooled), effort=effort)
        entries.append((score, row))
    return "\n".join(html for _, html in sorted(entries, key=itemgetter(0), reverse=True))


def write_runs(runs, folder, *, mini=False):
    with (folder / "cumulative-runs.csv").open("w", newline="", encoding="utf-8") as stream:
        fields = ["model", "quantization", "effort", "study", "run", "date", "engine",
                  "hardware", "concurrency", "passed", "scored"]
        if mini:
            fields.extend(["worker_mix", "scored_tasks", "task_pass_rate", "manual_timeouts", "verified_within_3h"])
        writer = csv.DictWriter(stream, fields, lineterminator="\n")
        writer.writeheader()
        for model, quant, effort in sorted(runs):
            for run in runs[model, quant, effort]:
                row = dict(model=model, effort=effort, **run)
                if mini:
                    row["scored_tasks"] = len(row.pop("by_task"))
                    row["task_pass_rate"] = round(rate([run]), 6)
                writer.writerow(row)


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
    pooled = [r for key in keys for r in runs.get(key, [])]
    if not pooled:
        return None
    trials = [trial for key in keys if key in scores for task in scores[key].values() for trial in task]
    _, mean = output_stats(trials)
    return (len(pooled), f"{sum(p for p, _ in trials)}/{len(trials)}",
            f"{rate(pooled):.2%}", f"{mean:,.0f}" if mean is not None else "—")


def summary_cells(keys, benchmarks):
    html, markdown = [], []
    for name, (runs, scores) in benchmarks.items():
        stats = summary_stats(keys, runs, scores)
        if not stats:
            html.append(f'<td data-benchmark="{name}">—</td>')
            markdown.append("—")
            continue
        count, fraction, percent, average = stats
        unit = "run" if count == 1 else "runs"
        html.append(f'<td data-benchmark="{name}" class="rate" style="--rate:{percent}">'
                    f'<strong>{percent}</strong><small>{fraction} · {count} {unit} · {average} tokens</small></td>')
        markdown.append(f"{percent} ({count} {unit} · {fraction})")
    return "".join(html), markdown


def summary_tables(groups, benchmarks):
    results = []
    overview = ["| Model | Effort | Quantization | HARD-51 | DeepSWE-mini |",
                "| --- | --- | --- | ---: | ---: |"]
    previous_model = None
    for (model, label, effort), keys in groups.items():
        cells, rates = summary_cells(keys, benchmarks)
        variants = defaultdict(list)
        for key in keys:
            quant = key[1]
            name = SUMMARY_QUANT_LABELS.get((model, quant), quant_label(model, quant))
            variants[escape(name)].append(key)
        details = []
        toggle = f'<details><summary>{escape(label)}</summary>'
        if len(variants) == 1:
            quant, = variants
            cell = quant if label == quant else toggle + quant + "</details>"
            markdown = cell
        else:
            lines = []
            for quant, variant_keys in variants.items():
                variant, values = summary_cells(variant_keys, benchmarks)
                lines.append(quant + " · " + " · ".join(
                    f"{name} {value}" for name, value in zip(benchmarks, values) if value != "—"))
                details.append(f'<tr><th scope="row">{quant}</th>{variant}</tr>')
            cell = toggle + "</details>"
            markdown = toggle + "<br>".join(lines) + "</details>"

        model_label = model if model != previous_model else ""
        bold = f"**{model}**" if model_label else ""
        overview.append(f"| {bold} | {effort} | {markdown} | {' | '.join(rates)} |")
        results.append(
            f'<tbody data-effort="{escape(effort)}"><tr><th scope="rowgroup" rowspan="0">{escape(model_label)}</th>'
            f'<th class="effort" rowspan="0" data-model="{escape(model)}"><span>{escape(effort)}</span></th>'
            f'<th scope="row">{cell}</th>{cells}</tr>'
            + "".join(details) + "</tbody>")
        previous_model = model
    return "\n".join(results), "\n".join(overview)


def benchmark_rows(name, runs, scores, groups):
    mini = name == MINI
    cells = [f"<span>{name}</span>"]
    for keys in groups.values():
        pooled = [r for key in keys for r in runs.get(key, [])]
        cells.append(f"<span>{rate(pooled):.2%}</span>" if pooled else "<span>—</span>")
    rows = repository_rows(scores, groups, mini=mini)
    benchmark = "mini" if mini else "hard"
    return (f'<details class="suite" data-benchmark="{benchmark}" open>'
            f'<summary>{"".join(cells)}</summary>{rows}</details>')


def benchmark_metadata(name, runs):
    mini = name == MINI
    benchmark = DEEPSWE if mini else BENCHMARK
    config_name = "deepswe-mini" if mini else "swe-bench-pro-v2"
    config = json.loads((ROOT / f"configs/{config_name}.json").read_bytes())
    prefix = "deepswe-mini/" if mini else ""
    data = {
        "tasks": len(MINI_TASKS) if mini else sum(map(len, manifest().values())),
        "aggregation": "mean_per_task_pass_rate" if mini else "pooled_trial_pass_rate",
        "local_runs": len(runs),
        "local_scored_trials": sum(r["scored"] for r in runs),
        "latest_run_date": max((r["date"] for r in runs), default=None),
        "benchmark_sha": config["protocol"]["official_repo_sha"],
        "task_csv": prefix + "cumulative.csv",
        "run_csv": prefix + "cumulative-runs.csv",
        "study_metadata_url_template": f"{RAW}/{benchmark.relative_to(ROOT)}/studies/{{study}}/metadata.json",
        "methodology_url": f"{RAW}/docs/{'deepswe-mini' if mini else 'protocol'}.md",
    }
    if mini:
        data["dataset_revision"] = config["dataset_revision"]
        data["eligibility"] = "Each local run must score every task after recovery."
        data["manual_timeout_failures"] = sum(r["manual_timeouts"] for r in runs)
        data["verifier_grades"] = data["local_scored_trials"] - data["manual_timeout_failures"]
        data["verified_within_3h"] = sum(r["verified_within_3h"] for r in runs)
    return data


def embed_metadata(section, benchmarks, **interpretation):
    """Each fragment carries its own context. Relative CSVs follow the archived report."""
    data = {
        "section": section,
        "benchmarks": benchmarks,
        "cross_benchmark_aggregation": False,
        "local_agent": "mini-swe-agent",
        "local_grouping": ["model", "reasoning_effort", "approximate_weight_precision"],
        "pooling": "A precision group can include multiple checkpoints, quantizations and engines.",
        "recovery": "Each recovered trial contributes one final verdict. Unscored trials are excluded.",
        **interpretation,
    }
    return json.dumps(data, indent=2, allow_nan=False).replace("<", "\\u003c")


def main():
    benchmarks = {"HARD-51": cumulative_runs(), MINI: cumulative_runs(DEEPSWE)}
    groups = display_groups({key for runs, _ in benchmarks.values() for key in runs})
    models = group_sizes(groups, itemgetter(0))
    efforts = group_sizes(groups, itemgetter(0, 2))
    results, overview = summary_tables(groups, benchmarks)
    counts, outcomes, rankings = [], [], []
    metadata = {}
    for name, (runs, scores) in benchmarks.items():
        mini = name == MINI
        folder = DEEPSWE / "charts" if mini else OUT
        folder.mkdir(exist_ok=True)
        write_runs(runs, folder, mini=mini)
        all_runs = [run for group in runs.values() for run in group]
        metadata[name] = benchmark_metadata(name, all_runs)
        scored = metadata[name]["local_scored_trials"]
        counts.append(f"<b>{name}</b> · {len(all_runs)} runs · {scored:,} scored trials")
        outcomes.append(benchmark_rows(name, runs, scores, groups))
        rankings.append(leaderboard_rows(runs, groups, mini=mini))
    summary_metadata = embed_metadata(
        "summary", metadata, order="model_release_descending", missing_value="no eligible observations",
        output_tokens="Mean across scored trials including failures. Omitted if any count is missing. "
                      "Counts depend on the model tokenizer.")
    leaderboard_metadata = embed_metadata(
        "leaderboard", metadata, order="score_percent_descending", default_scope="local",
        whiskers={"default": "sd", "sd": "Aggregate score ± one sample SD of run scores, clipped to 0–100%.",
                  "range": "Minimum and maximum run scores.", "minimum_runs": 2, "confidence_interval": False},
        external_comparisons="Separate observations. Agents, budgets and task revisions can differ.",
        external_sources={"HARD-51": f"{RAW}/{SCALE_SNAPSHOT.relative_to(ROOT)}",
                          MINI: f"{RAW}/{MINI_SNAPSHOT.relative_to(ROOT)}"})
    outcomes_metadata = embed_metadata(
        "task-outcomes", metadata, cell_format="passed / scored (percentage)",
        missing_value="no eligible observations", repository_aggregation="pooled_trial_pass_rate",
        benchmark_rows="Each benchmark uses its own aggregation across tasks.")
    latest = max(data["latest_run_date"] for data in metadata.values() if data["local_runs"])
    write_chart("cumulative.html", "cumulative.html", latest=latest, counts=" &nbsp; / &nbsp; ".join(counts),
                verified=metadata[MINI]["verifier_grades"], within_budget=metadata[MINI]["verified_within_3h"],
                summary_metadata=summary_metadata, leaderboard_metadata=leaderboard_metadata,
                outcomes_metadata=outcomes_metadata,
                count=len(groups), models=group_headings(models, 0), efforts=group_headings(efforts, 2),
                columns="".join(f"<span>{escape(label)}</span>" for _, label, _ in groups),
                results=results, leaderboard=rankings[0], mini_leaderboard=rankings[1],
                outcomes="\n".join(outcomes))
    readme = ROOT / "README.md"
    before, rest = readme.read_text().split("<!-- cumulative:start -->")
    _, after = rest.split("<!-- cumulative:end -->")
    readme.write_text(before + "<!-- cumulative:start -->\n" + overview
                      + "\n<!-- cumulative:end -->" + after)


if __name__ == "__main__":
    main()
