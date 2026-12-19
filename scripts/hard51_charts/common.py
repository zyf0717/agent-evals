"""Inputs and output paths for the two HARD-51 articles."""

import csv
import json
from collections import defaultdict
from pathlib import Path
from string import Template

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BENCHMARK = ROOT / "benchmarks/swe-bench-pro-v2-hard51"
HALOGEN = BENCHMARK / "studies/2026-11-28-qwen3.8-flash-next"
QWEN4 = BENCHMARK / "studies/2026-12-12-qwen4-35b-a3b-strata"
OUT = BENCHMARK / "charts"


def scored_rows(study):
    with (study / "trials.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["outcome"] in ("pass", "fail"):
                yield row


def scored_trials(study):
    runs = json.loads((study / "metadata.json").read_bytes())["runs"]
    efforts = {run["id"]: run["group"] for run in runs}
    for row in scored_rows(study):
        run = row["run"]
        yield efforts[run], run, row["task_id"], row["outcome"] == "pass"


def task_scores(study):
    scores = defaultdict(lambda: defaultdict(list))
    for effort, _, task, passed in scored_trials(study):
        scores[effort][task].append(passed)
    return scores


def write_chart(filename, template, **values):
    html = Template((HERE / template).read_text(encoding="utf-8")).substitute(values)
    OUT.mkdir(exist_ok=True)
    (OUT / filename).write_text(html, encoding="utf-8")
