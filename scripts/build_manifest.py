#!/usr/bin/env python3
"""Build the deterministic task x trial manifest."""

import argparse
import datetime
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from benchlib import config as cfgmod
from benchlib import manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model-config", required=True)
    ap.add_argument("--bench-config", required=True)
    ap.add_argument("--tasks", required=True, help="hard51.json / v2_all.json / .txt")
    ap.add_argument("--run-id", help="default: utc-stamp")
    ap.add_argument("--trials", type=int, help="override bench config protocol.trials")
    ap.add_argument("--out", help="default: runs/<run-id>/manifest.jsonl")
    args = ap.parse_args(argv)

    model_cfg = cfgmod.validate_model_config(cfgmod.load(args.model_config))
    bench_cfg = cfgmod.validate_bench_config(cfgmod.load(args.bench_config))
    task_ids = manifest.load_task_ids(args.tasks)
    trials = args.trials or bench_cfg["protocol"]["trials"]
    run_id = args.run_id or datetime.datetime.now(
        datetime.timezone.utc
    ).strftime("%Y%m%dT%H%M%SZ")

    entries = manifest.build_manifest(
        task_ids, trials, run_id=run_id, model_slug=model_cfg["slug"]
    )
    out = pathlib.Path(args.out) if args.out else pathlib.Path("runs") / run_id / "manifest.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_manifest(entries, out)

    # run.json: everything a later reader needs to re-derive where artifacts are
    meta = {
        "run_id": run_id,
        "model_slug": model_cfg["slug"],
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(
            timespec="seconds"),
        "tasks": len(task_ids),
        "trials": trials,
        "entries": len(entries),
        "seeds": "deterministic: <run_id>:<task_id>:t<n>",
        "jobs_root": str(out.parent / "jobs"),
    }
    (out.parent / "run.json").write_text(json.dumps(meta, indent=2) + "\n",
                                         encoding="utf-8")
    meta.pop("created_utc", None)
    print(json.dumps(meta, indent=2))
    print(f"manifest: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
