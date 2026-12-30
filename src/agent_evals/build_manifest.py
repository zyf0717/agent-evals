#!/usr/bin/env python3
"""Build the deterministic task x trial manifest."""

import argparse
import datetime
import json
import pathlib

from . import config as cfgmod
from . import manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model-config", required=True)
    ap.add_argument("--bench-config", required=True)
    ap.add_argument("--tasks", help="JSON or text task list (defaults to the benchmark's sole subset)")
    ap.add_argument("--run-id", help="default: utc-stamp")
    ap.add_argument("--telegram-label",
                    help="free text for alert line 2, e.g. DeepSWE-mini · Qwen4 UD3.5 high · GTi13 · 1/3")
    ap.add_argument("--trials", type=int, help="override bench config protocol.trials")
    ap.add_argument("--out", help="default: runs/<run-id>/manifest.jsonl")
    args = ap.parse_args(argv)

    model_cfg = cfgmod.validate_model_config(cfgmod.load(args.model_config))
    bench_cfg = cfgmod.validate_bench_config(cfgmod.load(args.bench_config))
    if args.tasks is None:
        subsets = bench_cfg.get("subsets", {})
        if len(subsets) != 1:
            ap.error("--tasks is required unless the benchmark has exactly one subset")
        args.tasks, = subsets.values()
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
        **cfgmod.benchmark_source(bench_cfg),
        "model_slug": model_cfg["slug"],
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(
            timespec="seconds"),
        "tasks": len(task_ids),
        "trials": trials,
        "entries": len(entries),
        "seeds": "deterministic: <run_id>:<task_id>:t<n>",
        "jobs_root": str(out.parent / "jobs"),
    }
    if args.telegram_label is not None:
        meta["telegram_label"] = args.telegram_label
    (out.parent / "run.json").write_text(json.dumps(meta, indent=2) + "\n",
                                         encoding="utf-8")
    meta.pop("created_utc", None)
    print(json.dumps(meta, indent=2))
    print(f"manifest: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
