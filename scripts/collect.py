#!/usr/bin/env python3
"""Harvest harbor trial results into results.json + coverage report.

Exit 2 (retryable) when manifest entries lack results — treat those as
infrastructure gaps, not model failures; rerun just those."""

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
    ap.add_argument("--allow-missing", action="store_true")
    args = ap.parse_args(argv)

    entries = manifest.read_manifest(args.manifest)
    jobs_root = args.jobs_root or str(
        pathlib.Path(args.manifest).resolve().parent / "jobs")
    harvest = harbor.harvest(jobs_root, entries)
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
    if harvest["missing"] and not args.allow_missing:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
