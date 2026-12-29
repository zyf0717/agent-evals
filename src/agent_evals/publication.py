"""Render and verify the public representation of a benchmark study."""

from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
from io import StringIO
import ipaddress
import json
import math
from pathlib import Path
from random import Random
import re
from statistics import mean
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit


TIMING_FIELDS = ("prompt_n", "prompt_ms", "predicted_n", "predicted_ms", "cache_n")
MINI = "DeepSWE-mini"
TEST_COUNTS = ("f2p_passed", "f2p_total", "p2p_passed", "p2p_total")
MINI_FIELDS = ("workers", "patch_sha256", *TEST_COUNTS)
FIELDS = ("run", "task_id", "trial", "outcome", "recovery", "result_sha256", "verdict_sha256",
          "trajectory_sha256", "started_at", "finished_at", "agent_seconds", "requests", *TIMING_FIELDS)
NUMERIC = {"trial", "agent_seconds", "requests", *TIMING_FIELDS}
META_FIELDS = set("schema_version id title article benchmark_sha task_set task_set_sha256 model runs notes".split())
MODEL_FIELDS = {"name", "artifact", "quantization", "hardware", "context_tokens", "kv_cache"}
RUN_FIELDS = set("id cohort group date repeats concurrency engine speculation cache harness_sha runner agent verifier sampling notes".split())
ID = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*")
HASH = re.compile(r"[0-9a-f]{64}")
SHA = re.compile(r"[0-9a-f]{40}")
OUTCOMES = ("pass", "fail", "infra_error", "missing")

# Reject common credentials and local identifiers in curated publication text.
PRIVATE_TEXT = re.compile(
    r"(?i)\b(?:localhost|[\w.-]+\.(?:local|localhost|internal|lan|ts\.net))\b"
    r"|/(?:home|tmp|mnt|Users)/|-----BEGIN .*PRIVATE KEY"
    r"|\b(?:gh[pousr]_|github_pat_|sk-(?:proj-)?|hf_)[A-Za-z0-9_-]{20,}"
    r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\b\d{8,12}:[A-Za-z0-9_-]{35}\b"
)


def check_public(text):
    if PRIVATE_TEXT.search(text):
        raise ValueError("publication contains a local identifier or credential pattern")
    for token in re.findall(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])", text):
        try:
            address = ipaddress.ip_address(token)
        except ValueError:
            continue
        # A four-component 0.x engine version is also an IPv4 literal.
        if not address.is_global and (not token.startswith("0.") or address.is_unspecified):
            raise ValueError("publication contains a non-public IP address")
    for url in re.findall(r"https?://[^\s)>\]\"']+", text):
        parsed = urlsplit(url)
        try:
            address = ipaddress.ip_address(parsed.hostname or "")
        except ValueError:
            pass
        else:
            if not address.is_global:
                raise ValueError("publication URL contains a non-public IP address")
        if ("." not in (parsed.hostname or "") or parsed.username or parsed.password
                or parsed.query or parsed.port is not None or parsed.netloc.startswith("[")):
            raise ValueError("publication requires public URLs without credentials, ports or queries")


def utc_timestamp(value):
    at = datetime.fromisoformat(value)
    if at.tzinfo is None:
        raise ValueError("trial timestamp must include a timezone")
    return at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def csv_text(fields, rows):
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def json_text(value):
    return json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n"


def trial_fields(meta):
    return FIELDS + MINI_FIELDS if meta["task_set"] == MINI else FIELDS


def check_metadata(meta):
    required = META_FIELDS
    if meta["task_set"] == MINI:
        required = required | {"dataset_revision"}
        if not SHA.fullmatch(meta["dataset_revision"]):
            raise ValueError("invalid dataset revision")
    elif meta["task_set"] != "HARD-51":
        raise ValueError("unknown task set")
    if set(meta) - {"supersedes"} != required or meta["schema_version"] != 1:
        raise ValueError("unexpected study metadata fields or schema version")
    if not ID.fullmatch(meta["id"]) or not SHA.fullmatch(meta["benchmark_sha"]):
        raise ValueError("invalid study ID or benchmark revision")
    if not meta["article"].startswith("https://") or set(meta["model"]) != MODEL_FIELDS:
        raise ValueError("invalid article URL or model metadata")
    if not meta["model"]["artifact"].startswith("https://"):
        raise ValueError("model artifact requires a public HTTPS URL")
    ids = set()
    cohorts = {}
    for run in meta["runs"]:
        if set(run) - {"hardware"} != RUN_FIELDS or (set(run["sampling"]) - {
            "temperature", "top_p", "top_k", "min_p", "presence_penalty", "repetition_penalty",
            "reasoning_effort", "preserve_thinking", "max_tokens",
        }):
            raise ValueError("unexpected run metadata fields")
        if (any(not ID.fullmatch(run[key]) for key in ("id", "cohort", "group"))
                or run["id"] in ids or run["repeats"] < 1 or run["concurrency"] < 1
                or (run["harness_sha"] is not None and not SHA.fullmatch(run["harness_sha"]))):
            raise ValueError("invalid or duplicate run identifier or configuration")
        settings = {key: run[key] for key in RUN_FIELDS - {"id", "date", "notes"}}
        settings["hardware"] = run.get("hardware", meta["model"]["hardware"])
        if cohorts.setdefault(run["cohort"], settings) != settings:
            raise ValueError("runs in one cohort must have the same configuration")
        ids.add(run["id"])
    if not ids:
        raise ValueError("at least one run is required")
    if "supersedes" in meta and (not ID.fullmatch(meta["supersedes"]) or not meta["notes"]):
        raise ValueError("a revision requires a valid previous study ID and a changelog")


def validate_rows(meta, rows):
    fields = trial_fields(meta)
    run_defs = {run["id"]: run for run in meta["runs"]}
    keys = set()
    by_run = defaultdict(list)
    for row in rows:
        key = row["run"], row["task_id"], row["trial"]
        if (set(row) != set(fields) or key in keys or row["run"] not in run_defs
                or not re.fullmatch(r"[A-Za-z0-9_.-]+", row["task_id"])
                or type(row["trial"]) is not int or row["trial"] < 1):
            raise ValueError("invalid or duplicate trial key or fields")
        keys.add(key)
        by_run[row["run"]].append(row)
        outcome = row["outcome"]
        model_failure = row["recovery"] == "model_failure"
        if model_failure:
            if meta["task_set"] != MINI or outcome != "fail" or any(row[f] != "" for f in TEST_COUNTS):
                raise ValueError("invalid DeepSWE-mini model failure")
        elif outcome not in OUTCOMES or row["recovery"] not in ("", "retry", "replay", "review", "manual_timeout"):
            raise ValueError("invalid outcome or recovery")
        for field in NUMERIC - {"trial"}:
            if row[field] != "" and (type(row[field]) not in (int, float)
                                     or not math.isfinite(row[field]) or row[field] < 0):
                raise ValueError("invalid numeric trial metric")
        if row["recovery"] == "manual_timeout":
            if (meta["task_set"] != MINI or outcome != "fail" or not HASH.fullmatch(row["verdict_sha256"])
                    or type(row["workers"]) is not int or row["workers"] < 1
                    or not row["started_at"] or not row["finished_at"]
                    or any(row[f] != "" for f in ("result_sha256", "patch_sha256", "agent_seconds", *TEST_COUNTS))):
                raise ValueError("invalid DeepSWE-mini manual timeout")
        elif outcome in ("pass", "fail"):
            if not all(HASH.fullmatch(row[f]) for f in ("result_sha256", "verdict_sha256")):
                raise ValueError("scored trial requires evidence hashes")
            if meta["task_set"] == MINI:
                if (not HASH.fullmatch(row["patch_sha256"]) or row["recovery"] == "replay"
                        or type(row["workers"]) is not int or row["workers"] < 1):
                    raise ValueError("invalid DeepSWE-mini audit evidence")
                if not model_failure and (any(type(row[f]) is not int or row[f] < 0 for f in TEST_COUNTS)
                                          or any(row[k + "_passed"] > row[k + "_total"] for k in ("f2p", "p2p"))):
                    raise ValueError("invalid DeepSWE-mini test counts")
        elif any(row[f] != "" for f in fields[4:]):
            raise ValueError("unscored trials may contain only trial identity and outcome")
        if row["requests"] != "":
            if (row["requests"] <= 0 or not HASH.fullmatch(row["trajectory_sha256"])
                    or any(row[f] == "" for f in TIMING_FIELDS)):
                raise ValueError("incomplete timing evidence")
        elif row["recovery"] == "manual_timeout" and row["predicted_n"] != "":
            # The second revision of the December 27 study published only the output count.
            if (type(row["predicted_n"]) is not int or not HASH.fullmatch(row["trajectory_sha256"])
                    or any(row[f] != "" for f in TIMING_FIELDS if f != "predicted_n")):
                raise ValueError("invalid manual timeout output evidence")
        elif any(row[f] != "" for f in (*TIMING_FIELDS, "trajectory_sha256")):
            raise ValueError("incomplete timing evidence")
        start, finish = row["started_at"], row["finished_at"]
        if bool(start) != bool(finish) or (start and (utc_timestamp(start) != start
                                                   or utc_timestamp(finish) != finish
                                                   or datetime.fromisoformat(finish) < datetime.fromisoformat(start))):
            raise ValueError("invalid trial time window")

    tasks = sorted({row["task_id"] for row in rows})
    task_hash = hashlib.sha256(("\n".join(tasks) + "\n").encode()).hexdigest()
    if not tasks or task_hash != meta["task_set_sha256"]:
        raise ValueError("trial task IDs do not match the declared task set")
    for run, definition in run_defs.items():
        if {(r["task_id"], r["trial"]) for r in by_run[run]} != {
            (task, repeat) for task in tasks for repeat in range(1, definition["repeats"] + 1)
        }:
            raise ValueError(f"{run}: incomplete trial matrix")


def ratio(numerator, denominator):
    return round(numerator / denominator, 6) if denominator else None


def summarize(rows):
    counts = Counter(row["outcome"] for row in rows)
    scored = counts["pass"] + counts["fail"]
    timed = [row for row in rows if row["requests"] != ""]
    totals = {field: sum(row[field] for row in timed) for field in TIMING_FIELDS}
    wall = None
    if (len({row["run"] for row in rows}) == 1 and len(timed) == len(rows)
            and all(row["started_at"] and not row["recovery"] for row in rows)):
        start = min(datetime.fromisoformat(row["started_at"]) for row in rows)
        finish = max(datetime.fromisoformat(row["finished_at"]) for row in rows)
        wall = ratio(totals["predicted_n"], (finish - start).total_seconds())
    return {
        "expected": len(rows), "scored": scored, "passed": counts["pass"], "failed": counts["fail"],
        "infra_error": counts["infra_error"], "missing": counts["missing"],
        "recovered": sum(row["recovery"] in ("retry", "replay") for row in rows),
        "reviewed_agent_exits": sum(row["recovery"] == "review" for row in rows),
        "pass_rate_scored": ratio(counts["pass"], scored),
        "timed_trials": len(timed), "requests": sum(row["requests"] for row in timed),
        "decode_tokens_per_second": ratio(1000 * totals["predicted_n"], totals["predicted_ms"]),
        "fresh_prefill_tokens_per_second": ratio(1000 * totals["prompt_n"], totals["prompt_ms"]),
        "prompt_cache_fraction": ratio(totals["cache_n"], totals["cache_n"] + totals["prompt_n"]),
        "end_to_end_tokens_per_second": wall,
    }


def task_scores(rows):
    by_task = defaultdict(list)
    for row in rows:
        if row["outcome"] in ("pass", "fail"):
            by_task[row["task_id"]].append(row["outcome"] == "pass")
    return by_task


def pooled_rate(tasks):
    return sum(map(sum, tasks)) / sum(map(len, tasks))


def task_rate(tasks):
    """Give each task equal weight, regardless of how many attempts it has."""
    return mean(map(mean, tasks))


def mini_summary(rows):
    scores = task_scores(rows)
    by_run = {row["run"]: set() for row in rows}
    for row in rows:
        if row["outcome"] in ("pass", "fail"):
            by_run[row["run"]].add(row["task_id"])
    complete = all(len(tasks) == 16 for tasks in by_run.values())
    score = round(task_rate(scores.values()), 6) if complete else None
    return dict(summarize(rows), scored_tasks=len(scores), task_pass_rate=score)


def clustered_interval(values, statistic=mean):
    if len(values) < 2:
        return None
    rng = Random(0)
    draws = sorted(statistic(rng.choices(values, k=len(values))) for _ in range(2000))
    return [round(draws[index], 6) for index in (50, 1949)]


def build_summary(meta, rows):
    mini = meta.get("task_set") == MINI
    summarize_rows = mini_summary if mini else summarize
    cohorts = defaultdict(list)
    groups = defaultdict(list)
    runs = {run["id"]: run for run in meta["runs"]}
    for row in rows:
        definition = runs[row["run"]]
        cohorts[definition["cohort"]].append(row)
        groups[definition["group"]].append(row)
    per_group = {}
    scores = {group: task_scores(group_rows) for group, group_rows in groups.items()}
    for group, group_rows in groups.items():
        tasks = list(scores[group].values())
        metrics = summarize_rows(group_rows)
        if mini:
            interval = clustered_interval([mean(t) for t in tasks]) if metrics["task_pass_rate"] is not None else None
        else:
            interval = clustered_interval(tasks, pooled_rate)
        per_group[group] = dict(metrics, scored_tasks=len(tasks), task_cluster_ci95=interval)
    paired = None
    if set(groups) == {"high", "xhigh"} and all(row.get("task_pass_rate", 0) is not None for row in per_group.values()):
        high, xhigh = scores["high"], scores["xhigh"]
        deltas = [mean(xhigh[task]) - mean(high[task]) for task in sorted(high.keys() & xhigh.keys())]
        if deltas:
            paired = {"shared_tasks": len(deltas), "xhigh_minus_high": round(mean(deltas), 6),
                      "task_cluster_ci95": clustered_interval(deltas)}
    return {"cohorts": {key: summarize_rows(value) for key, value in cohorts.items()},
            "groups": per_group, "paired_effort": paired}


def rate_text(value):
    return "—" if value is None else f"{value:.2%}"


def study_rate(row):
    return rate_text(row.get("task_pass_rate", row["pass_rate_scored"]))


def table(summary):
    lines = ["| Cohort | Passed / scored | Unscored | Recovered | Pass rate |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for name, row in sorted(summary.items()):
        lines.append(f"| {name} | {row['passed']}/{row['scored']} | "
                     f"{row['infra_error'] + row['missing']} | {row['recovered']} | "
                     f"{study_rate(row)} |")
    return "\n".join(lines)


def study_readme(meta, summary, *, model_failures=False):
    sha = meta["benchmark_sha"]
    if meta["task_set"] == MINI:
        intro = "Independent reruns on the 16-task DeepSWE-mini subset."
        links = (f"[Task tree](https://github.com/datacurve-ai/deep-swe/tree/{sha}/tasks) · "
                 f"[Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/{meta['dataset_revision']}) · "
                 f"[Protocol](../../../../docs/deepswe-mini.md) · [Engine]({meta['article']})")
        method = ("Pass rate averages the 16 per-task pass rates. Every contributing run must score all "
                  "16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch.")
        if model_failures:
            method += (" Trials marked `model_failure` count as failures without a verifier grade because "
                       "the submitted patch reproducibly caused the verifier to hang.")
    else:
        intro = "Independent reruns on the SWE-bench Pro v2 HARD-51 subset."
        links = (f"[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/{sha}/v2/hard51_ids.txt) · "
                 f"[Protocol](../../../../docs/protocol.md) · [Article]({meta['article']})")
        method = "Pass rate divides passes by scored trials."
    lines = [f"# {meta['title']}", "", intro, links, "",
             "[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · "
             "[Checksums](checksums.sha256)", ""]
    if previous := meta.get("supersedes"):
        lines.extend([f"Supersedes [{previous}](../{previous}/).", ""])
    lines.extend(["## Results", "", table(summary["cohorts"]), "",
                  "### Across runs", ""])
    for group, row in sorted(summary["groups"].items()):
        ci = row["task_cluster_ci95"]
        bounds = f" (95% task-cluster interval {ci[0]:.2%} to {ci[1]:.2%})" if ci else ""
        lines.append(f"- **{group}** · {row['passed']}/{row['scored']} scored trials, "
                     f"{study_rate(row)}{bounds}.")
    if paired := summary["paired_effort"]:
        lines += ["", f"The mean paired difference across {paired['shared_tasks']} shared tasks was "
                  f"{paired['xhigh_minus_high'] * 100:+.2f} percentage points for xhigh versus high. "
                  "Engine builds and decoding settings vary across these runs."]
    lines.extend(["", "## Methodology", "",
                  f"{method} The 95% intervals resample tasks with "
                  "replacement and keep all repeated scores for each sampled task together. The paired "
                  "comparison uses differences in per-task pass rates on shared tasks.", "",
                  "Recovery contributes one final verdict for each recovered trial, including clean "
                  "verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.", "",
                  "Decode and prefill rates divide total tokens by summed request processing time. "
                  "End-to-end rates use the full trial wall interval for a single fully timed run without "
                  "recoveries. Aggregate server decode requires aligned server events. This snapshot "
                  "publishes those rates only where its trial data provides the denominator. Raw "
                  "server events and trajectories are private.", ""])
    lines.extend(f"- {note}" for note in meta["notes"])
    for run in meta["runs"]:
        link = (f" · [harness revision](https://github.com/zyf0717/agent-evals/tree/{run['harness_sha']})"
                if run["harness_sha"] else "")
        hardware = f" · {run['hardware']}" if "hardware" in run else ""
        lines.extend(["", f"### {run['id']}", "",
                      f"{run['date']} · {run['engine']} · {run['speculation']} · "
                      f"{run['sampling']['reasoning_effort']} · concurrency {run['concurrency']}{hardware}{link}", ""])
        lines.extend(f"- {note}" for note in run["notes"])
    return "\n".join(lines).rstrip() + "\n"


def study_files(meta, rows):
    check_metadata(meta)
    rows = sorted(rows, key=lambda row: (row["run"], row["task_id"], row["trial"]))
    validate_rows(meta, rows)
    summary = build_summary(meta, rows)
    files = {"metadata.json": json_text(meta), "trials.csv": csv_text(trial_fields(meta), rows),
             "summary.json": json_text(summary),
             "README.md": study_readme(meta, summary, model_failures=any(r["recovery"] == "model_failure" for r in rows))}
    for content in files.values():
        check_public(content)
    files["checksums.sha256"] = "".join(
        f"{hashlib.sha256(content.encode()).hexdigest()}  {name}\n"
        for name, content in sorted(files.items())
    )
    return files


def write_study(root, meta, rows):
    files = study_files(meta, rows)
    parent = root / "studies"
    target = parent / meta["id"]
    if target.exists():
        check_study_files(target, files)
        return
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root) as temp:
        stage = Path(temp) / target.name
        stage.mkdir()
        for name, content in files.items():
            (stage / name).write_bytes(content.encode())
        stage.rename(target)


def check_files(directory, files):
    for name, content in files.items():
        path = directory / name
        if path.is_symlink() or path.read_bytes() != content.encode():
            raise ValueError(f"{directory.name}/{name} differs from the generated publication")


def check_study_files(directory, files):
    if directory.is_symlink() or {p.name for p in directory.iterdir()} != files.keys():
        raise ValueError("study directory contains unexpected files")
    check_files(directory, files)


def read_study(directory):
    meta = json.loads((directory / "metadata.json").read_bytes())
    if meta["id"] != directory.name:
        raise ValueError("study ID must match its directory")
    with (directory / "trials.csv").open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != trial_fields(meta):
            raise ValueError("unexpected trials.csv header")
        numeric = NUMERIC.union(TEST_COUNTS, {"workers"}).intersection(reader.fieldnames)
        rows = []
        for row in reader:
            for field in numeric:
                if row[field]:
                    raw = row[field]
                    row[field] = float(raw) if "." in raw or "e" in raw else int(raw)
            rows.append(row)
    files = study_files(meta, rows)
    check_study_files(directory, files)
    return meta, json.loads(files["summary.json"])
