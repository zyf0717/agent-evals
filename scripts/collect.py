#!/usr/bin/env python3
"""Collect a scorecard for all manifest entries. Exit 2 for unscored trials."""

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from benchlib import harbor, manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--jobs-root", help="default: <manifest dir>/jobs — the same "
                      "root the renderer used by default")
    ap.add_argument("--out", required=True)
    ap.add_argument("--allow-missing", action="store_true",
                    help="permit missing results without changing scorecard counts")
    args = ap.parse_args(argv)

    manifest_path = pathlib.Path(args.manifest).resolve()
    run_dir = manifest_path.parent
    jobs_root = args.jobs_root or run_dir / "jobs"
    try:
        entries = manifest.read_manifest(manifest_path)
        harvest = harbor.harvest(jobs_root, entries, run_dir=run_dir)
    except (OSError, ValueError) as error:
        ap.error(str(error))
    summary = harbor.scorecard(harvest["results"])

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"summary": summary, "trials": harvest["results"],
                    "missing": harvest["missing"]}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2))
    if harvest["missing"]:
        print(f"missing results: {len(harvest['missing'])} "
              f"(first: {harvest['missing'][:5]})")
    unscored = summary["n_infra_errors"]
    if args.allow_missing:
        unscored -= len(harvest["missing"])
    return 2 if unscored else 0


if __name__ == "__main__":
    raise SystemExit(main())
