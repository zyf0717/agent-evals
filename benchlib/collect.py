"""Collect per-task patches into SWE-bench-style predictions JSON, with
coverage accounting against the manifest (missing / extra / empty)."""

import json
import os

PREDICTION_KEYS = ("instance_id", "model", "trial", "patch", "seed")


def collect_predictions(runs_dir, manifest, model_id):
    """Scan runs_dir for {output_dir}/patch.diff per manifest entry.

    Returns (predictions, missing, empty) sorted by (task_id, trial).
    """
    predictions, missing, empty = [], [], []
    for e in manifest:
        path = os.path.join(runs_dir, e["output_dir"], "patch.diff")
        if not os.path.isfile(path):
            missing.append(e["task_id"] + f":t{e['trial']}")
            continue
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            patch = f.read()
        if not patch.strip():
            empty.append(e["task_id"] + f":t{e['trial']}")
            continue
        predictions.append(
            {
                "instance_id": e["task_id"],
                "model": model_id,
                "trial": e["trial"],
                "patch": patch,
                "seed": e["seed"],
            }
        )
    predictions.sort(key=lambda p: (p["instance_id"], p["trial"]))
    return predictions, missing, empty


def find_extra_patches(runs_dir, manifest):
    """Any patch.diff under runs_dir that the manifest does not account for."""
    expected_dirs = {e["output_dir"] for e in manifest}
    extras = []
    for root, _dirs, files in os.walk(runs_dir):
        if "patch.diff" in files:
            rel = os.path.relpath(root, runs_dir)
            if rel not in expected_dirs:
                extras.append(rel)
    return sorted(extras)


def write_predictions(predictions, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(predictions, f, indent=2, sort_keys=True)
        f.write("\n")


def validate_predictions(predictions):
    """Schema check; raise on anything a grader would choke on."""
    if not isinstance(predictions, list):
        raise ValueError("predictions must be a list")
    for p in predictions:
        if tuple(sorted(p.keys())) != tuple(sorted(PREDICTION_KEYS)):
            raise ValueError(f"bad prediction keys: {sorted(p.keys())}")
        if not p["patch"].strip():
            raise ValueError(f"empty patch for {p['instance_id']}")
    return True
