"""Regenerate or verify a benchmark's public study index and study files."""

import argparse
import hashlib
import json
from pathlib import Path

from .publication import check_files, csv_text, rate_text, read_study


def index_files(root, tasks):
    directories = sorted((root / "studies").iterdir())
    task_hash = hashlib.sha256(("\n".join(sorted(tasks)) + "\n").encode()).hexdigest()
    studies = {}
    revisions = {}
    for directory in directories:
        meta, summary = read_study(directory)
        if meta["task_set"] != "HARD-51" or meta["task_set_sha256"] != task_hash:
            raise ValueError(f"{directory.name}: study task set differs from the pinned HARD-51 list")
        study = meta["id"]
        studies[study] = meta, summary
        revisions[study] = meta.get("supersedes")
    for study, previous in revisions.items():
        visited = {study}
        while previous:
            if previous in visited or previous not in revisions:
                raise ValueError(f"{study}: invalid study revision chain")
            visited.add(previous)
            previous = revisions[previous]

    records = []
    by_model = {}
    superseded = set(revisions.values())
    for study, (meta, summary) in studies.items():
        if study in superseded:
            continue
        model = meta["model"]
        by_model.setdefault(model["name"], []).append(
            f"- {model['quantization']} · [{meta['title']}](studies/{study}/)")
        for cohort, metrics in sorted(summary["cohorts"].items()):
            records.append({"study": study, "cohort": cohort, **metrics})
    if not records:
        raise ValueError("no published study cohorts")

    lines = ["# SWE-bench Pro v2 HARD-51", "",
             "Independent reruns on the 51-task HARD subset of SWE-bench Pro v2.",
             "Use cohort metadata to check comparability across engine builds, decoding settings, "
             "effort levels, concurrency and recovery protocols.", "",
             "[Benchmark protocol](../../docs/protocol.md) · [Results CSV](results.csv) · "
             "[Study metadata schema](../schemas/study.schema.json)", "",
             "## Studies by model", "",
             "[Cumulative results by quantization and effort](https://yifei.sg/agent-evals/cumulative.html)", ""]
    for model, entries in sorted(by_model.items()):
        lines.extend([f"### {model}", "", *entries, ""])
    lines += ["## Cohort results", "",
              "| Study | Cohort | Passed / scored | Unscored | Recovered | Pass rate |",
              "| --- | --- | ---: | ---: | ---: | ---: |"]
    for row in records:
        study, cohort = row["study"], row["cohort"]
        lines.append(f"| [{study}](studies/{study}/) | {cohort} | "
                     f"{row['passed']}/{row['scored']} | {row['infra_error'] + row['missing']} | "
                     f"{row['recovered']} | {rate_text(row['pass_rate_scored'])} |")
    return {"README.md": "\n".join(lines) + "\n", "results.csv": csv_text(records[0], records)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark", type=Path)
    parser.add_argument("--tasks", type=Path, default=Path("tasks/hard51.json"))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        files = index_files(args.benchmark, json.loads(args.tasks.read_bytes()))
        if args.check:
            check_files(args.benchmark, files)
        else:
            for name, contents in files.items():
                (args.benchmark / name).write_bytes(contents.encode())
    except (KeyError, OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
