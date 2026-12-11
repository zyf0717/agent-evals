"""Deterministic run manifests: task x trial grids as JSONL."""

import json

MANIFEST_KEYS = ("task_id", "trial", "seed", "output_dir")


def load_task_ids(path):
    """Accept one-id-per-line .txt or a JSON list file."""
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    stripped = text.lstrip()
    if stripped.startswith("["):
        ids = json.loads(text)
        if not all(isinstance(x, str) and x.strip() for x in ids):
            raise ValueError("JSON task file must contain non-empty strings")
    else:
        ids = [line.strip() for line in text.splitlines() if line.strip()]
    if not ids:
        raise ValueError("task list is empty")
    dupes = {x for x in ids if ids.count(x) > 1}
    if dupes:
        raise ValueError(f"duplicate task ids: {sorted(dupes)[:5]}")
    return sorted(ids)


def make_seed(run_id, task_id, trial):
    return f"{run_id}:{task_id}:t{trial}"


def build_manifest(task_ids, trials, run_id, model_slug=None):
    """Build the trial grid, sorted (task_id, trial). Pure, no clocks.

    output_dir is RUN-RELATIVE (<task>/t<n>): render and collect both join it
    with the run's jobs root, so a run dir can move as a unit and later runs
    never overwrite earlier artifacts.
    """
    if trials <= 0:
        raise ValueError("trials must be > 0")
    entries = []
    for task_id in sorted(task_ids):
        for trial in range(1, trials + 1):
            entries.append(
                {
                    "task_id": task_id,
                    "trial": trial,
                    "seed": make_seed(run_id, task_id, trial),
                    "output_dir": f"{task_id}/t{trial}",
                }
            )
    seen = {(e["task_id"], e["trial"]) for e in entries}
    if len(seen) != len(entries):
        raise AssertionError("manifest contains duplicate (task_id, trial)")
    return entries


def write_manifest(entries, path):
    with open(path, "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, sort_keys=True) + "\n")


def read_manifest(path):
    entries = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            e = json.loads(line)
            if tuple(sorted(e.keys())) != tuple(sorted(MANIFEST_KEYS)):
                raise ValueError(f"bad manifest line keys: {sorted(e.keys())}")
            entries.append(e)
    return entries


def manifest_task_ids(entries):
    return sorted({e["task_id"] for e in entries})
