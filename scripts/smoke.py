#!/usr/bin/env python3
"""Canary chat request: one short completion to verify endpoint + effort params.

--dry-run prints the payload without sending (safe in CI)."""

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from benchlib import config as cfgmod
from benchlib import receipts, smoke


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    model_cfg = cfgmod.validate_model_config(cfgmod.load(args.config))
    model = model_cfg["model"]
    if model == "auto":
        root = receipts.api_base_to_root(model_cfg["base_url"])
        served, err = receipts.tolerant_get(f"{root}/v1/models")
        ids = [m.get("id") for m in (served or {}).get("data", [])] if served else []
        model = cfgmod.resolve_model_id(model_cfg, ids)
        if not args.dry_run:
            print(f"resolved model: {model}")
        model = model if model != "auto" else "REQUIRES_LIVE_ENDPOINT"

    if args.dry_run:
        payload = smoke.build_canary_payload(model, model_cfg["sampling"])
        print(json.dumps(payload, indent=2))
        return 0

    summary = smoke.canary_chat(model_cfg["base_url"], model, model_cfg["sampling"])
    print(json.dumps(summary, indent=2))
    ok = bool(summary["content"].strip()) and summary.get("finish_reason") in (
        "stop", "length")
    effort = model_cfg["sampling"].get("reasoning_effort")
    if effort and effort != "none" and summary["reasoning_chars"] == 0:
        print("WARNING: reasoning_effort set but no reasoning_content came back")
    print("smoke: " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
