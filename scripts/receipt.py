#!/usr/bin/env python3
"""Probe the endpoint and write a settings receipt. GET-only, safe anytime."""

import argparse
import datetime
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from benchlib import config as cfgmod
from benchlib import receipts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", required=True, help="model config json")
    ap.add_argument("--out", help="output path (default receipts/settings-<utc>.json)")
    ap.add_argument("--expect-version", help="fail if engine version differs")
    args = ap.parse_args(argv)

    model_cfg = cfgmod.validate_model_config(cfgmod.load(args.config))
    receipt = receipts.build_receipt(model_cfg)
    problems = receipts.check_receipt(receipt, expect_version=args.expect_version)

    if args.out:
        out = pathlib.Path(args.out)
    else:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out = pathlib.Path(__file__).resolve().parents[1] / "receipts" / f"settings-{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    receipts.write_receipt(receipt, out)

    print(f"receipt: {out}")
    print(f"engine version: {receipts.health_version(receipt)}")
    print(f"served models: {receipt.get('served_models')}")
    print(f"sampling fingerprint: {receipt['sampling_fingerprint']}")
    if problems:
        print("PROBLEMS:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("endpoint benchmark-ready: yes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
