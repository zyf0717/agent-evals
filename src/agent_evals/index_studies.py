"""Regenerate or verify a benchmark's public study index and study files."""

import argparse
import hashlib
import json
from pathlib import Path

from .publication import MINI, check_files, csv_text, read_study, study_rate


def index_files(root, tasks, config=None):
    mini = root.name == "deepswe-mini"
    name = MINI if mini else "HARD-51"
    directories = sorted((root / "studies").iterdir())
    task_hash = hashlib.sha256(("\n".join(sorted(tasks)) + "\n").encode()).hexdigest()
    studies = {}
    revisions = {}
    for directory in directories:
        meta, summary = read_study(directory)
        if meta["task_set"] != name or meta["task_set_sha256"] != task_hash:
            raise ValueError(f"{directory.name}: study task set differs from the pinned {name} list")
        if config and (meta["benchmark_sha"] != config["protocol"]["official_repo_sha"]
                       or (mini and meta["dataset_revision"] != config["dataset_revision"])):
            raise ValueError(f"{directory.name}: study differs from the pinned {name} revision")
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

    title = MINI if mini else "SWE-bench Pro v2 HARD-51"
    description = ("Pass rates average the 16 task rates. Each run needs a score on every task after recovery."
                   if mini else "Independent reruns on the 51-task HARD subset of SWE-bench Pro v2.")
    protocol = "deepswe-mini" if mini else "protocol"
    lines = [f"# {title}", "", description,
             "Use cohort metadata to check comparability across engine builds, decoding settings, "
             "effort levels, concurrency and recovery protocols.", "",
             f"[Benchmark protocol](../../docs/{protocol}.md) · [Results CSV](results.csv) · "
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
                     f"{row['recovered']} | {study_rate(row)} |")
    return {"README.md": "\n".join(lines) + "\n", "results.csv": csv_text(records[0], records)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark", type=Path)
    parser.add_argument("--tasks", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        mini = args.benchmark.name == "deepswe-mini"
        config = json.loads(Path("configs/deepswe-mini.json" if mini else "configs/swe-bench-pro-v2.json").read_bytes())
        tasks = args.tasks or Path(config["subsets"]["deepswe-mini" if mini else "hard51"])
        files = index_files(args.benchmark, json.loads(tasks.read_bytes()), config)
        if args.check:
            check_files(args.benchmark, files)
        else:
            for name, contents in files.items():
                (args.benchmark / name).write_bytes(contents.encode())
    except (KeyError, OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
