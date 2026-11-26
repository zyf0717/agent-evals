#!/usr/bin/env python3
"""Gather per-trial patches into predictions.json + coverage report."""

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from benchlib import collect, config as cfgmod, manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model-config", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--runs-dir", default="runs")
    ap.add_argument("--out", required=True)
    ap.add_argument("--allow-missing", action="store_true",
                    help="exit 0 even with missing trials (partial collection)")
    args = ap.parse_args(argv)

    model_cfg = cfgmod.validate_model_config(cfgmod.load(args.model_config))
    entries = manifest.read_manifest(args.manifest)
    model_id = model_cfg.get("resolved_model", model_cfg["model"])

    predictions, missing, empty = collect.collect_predictions(
        args.runs_dir, entries, model_id
    )
    extra = collect.find_extra_patches(args.runs_dir, entries)
    collect.validate_predictions(predictions)
    collect.write_predictions(predictions, args.out)

    print(json.dumps({
        "manifest_entries": len(entries),
        "collected": len(predictions),
        "missing": len(missing),
        "empty_patches": len(empty),
        "extra_unaccounted": len(extra),
    }, indent=2))
    if missing:
        print("missing:", ", ".join(missing[:10]), "..." if len(missing) > 10 else "")
    if extra:
        print("extra:", ", ".join(extra[:10]), "..." if len(extra) > 10 else "")
    if (missing or extra) and not args.allow_missing:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
