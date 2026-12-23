#!/usr/bin/env python3
"""Fetch benchmark task IDs from Hugging Face.

Only SWE-bench Pro needs the optional datasets package.
"""

import argparse
import json
import pathlib
import urllib.request

from . import config, manifest


def fetch_deepswe_mini(out_dir):
    bench = config.load("configs/deepswe-mini.json")
    url = (f"https://huggingface.co/datasets/{bench['dataset']}/resolve/"
           f"{bench['dataset_revision']}/data/tasks.jsonl")
    with urllib.request.urlopen(url, timeout=30) as response:
        ids = sorted(json.loads(line)["task_name"] for line in response)
    if len(ids) != 16 or len(set(ids)) != 16:
        raise ValueError("expected 16 distinct DeepSWE-mini tasks")
    out = pathlib.Path(out_dir) / "deepswe-mini.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(ids, indent=2) + "\n", encoding="utf-8")
    print(f"{len(ids)} ids -> {out}")


def fetch_from_hf(out_dir):
    try:
        from datasets import load_dataset  # noqa: WPS433 (lazy, network host only)
    except ImportError as e:
        raise SystemExit(
            "the 'datasets' package is required on the fetch host "
            "(uv run --with datasets python ..., or a venv)"
        ) from e
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    raw_dir = out / "raw"
    raw_dir.mkdir(exist_ok=True)
    for name, config in (("v2_all", "default"), ("hard51", "hard")):
        ds = load_dataset("ScaleAI/SWE-bench_Pro", config, split="test")
        ids = sorted(ds["instance_id"])
        (out / f"{name}.json").write_text(
            json.dumps(ids, indent=2) + "\n", encoding="utf-8"
        )
        # full task payloads (problem_statement etc.) for the runner; gitignored
        keep = ("instance_id", "problem_statement", "repo", "base_commit")
        for row in ds:
            slim = {k: row.get(k) for k in keep}
            (raw_dir / f"{row['instance_id']}.json").write_text(
                json.dumps(slim, indent=2, sort_keys=True), encoding="utf-8"
            )
        print(f"{name}: {len(ids)} ids -> {out / (name + '.json')} (+ raw)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", default="tasks")
    source = ap.add_mutually_exclusive_group()
    source.add_argument("--from-file", help="skip network; validate an existing id file")
    source.add_argument("--deepswe-mini", action="store_true",
                        help="fetch the pinned DeepSWE-mini selection from the repo root")
    args = ap.parse_args(argv)
    if args.from_file:
        ids = manifest.load_task_ids(args.from_file)
        print(f"validated {len(ids)} task ids from {args.from_file}")
        return 0
    if args.deepswe_mini:
        fetch_deepswe_mini(args.out_dir)
    else:
        fetch_from_hf(args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
