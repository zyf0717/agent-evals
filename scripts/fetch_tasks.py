#!/usr/bin/env python3
"""Fetch SWE-bench Pro v2 + HARD-51 task ids from HuggingFace (network step).

Needs the `datasets` package on the machine that fetches. Parse-only reruns
from a local file (--from-file) need nothing.
"""

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from benchlib import manifest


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
    ap.add_argument("--from-file", help="skip network; validate an existing id file")
    args = ap.parse_args(argv)
    if args.from_file:
        ids = manifest.load_task_ids(args.from_file)
        print(f"validated {len(ids)} task ids from {args.from_file}")
        return 0
    fetch_from_hf(args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
