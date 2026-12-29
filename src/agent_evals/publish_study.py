"""Export a sanitized study from completed runs and explicitly selected recoveries."""

import argparse
from dataclasses import dataclass
from datetime import datetime
import hashlib
from pathlib import Path
import tomllib

from . import aggregate_hard51, harbor
from .publication import MINI, MINI_FIELDS, TEST_COUNTS, TIMING_FIELDS, utc_timestamp, write_study


@dataclass(frozen=True)
class Verdict:
    reward: int | None
    outcome: str
    result: Path | None = None
    evidence: Path | None = None
    recovery: str = ""


def input_path(root, name, *, base=None):
    path = ((base or root) / name).resolve()
    if not path.is_relative_to(root):
        raise ValueError("artifact path escapes the runs directory")
    return path


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def scorecard_verdicts(root, run, source, eligible):
    scorecard = run / "results.json"
    data = aggregate_hard51.read_json(scorecard)
    missing = set(data.get("missing", []))
    reviews = {(row["task_id"], row["trial"]): row["reward"] for row in source.get("reviews", [])}
    if len(reviews) != len(source.get("reviews", [])):
        raise ValueError("duplicate reviewed trial")
    for row in data["trials"]:
        key = row["task_id"], row["trial"]
        if eligible is not None and key not in eligible:
            continue
        result = input_path(root, row["result_path"], base=run) if row.get("result_path") else None
        reward = harbor.recorded_reward(row)
        if key in reviews:
            if (reward is not None or row.get("status", "infra_error") != "infra_error"
                    or row.get("returncode") or row.get("error") or not result):
                raise ValueError(f"{key}: review must target an unscored verdict with a verifier result")
            parsed = harbor.parse_trial_result(result)
            reward = harbor.accepted_reward(parsed, reviewed_reward=reviews.pop(key))
            if parsed["exception"] != harbor.AGENT_EXIT or reward is None:
                raise ValueError(f"{key}: review does not match the verifier reward and agent exit")
            yield key, Verdict(reward, "scored", result, scorecard, "review")
        elif reward is not None or row.get("status") == "scored":
            if reward is None or result is None:
                raise ValueError(f"{key}: scored row lacks a valid verdict")
            parsed = harbor.parse_trial_result(result)
            if (parsed["exception"] != row.get("exception")
                    or harbor.accepted_reward(parsed, reviewed_reward=reward) != reward):
                raise ValueError(f"{key}: scorecard does not match the verifier")
            review = "review" if row.get("exception") == harbor.AGENT_EXIT else ""
            yield key, Verdict(reward, "scored", result, scorecard, review)
        else:
            outcome = "missing" if f"{key[0]}:t{key[1]}" in missing else "infra_error"
            yield key, Verdict(None, outcome, result)
    if reviews:
        raise ValueError("reviewed trial absent from scorecard")


def source_verdicts(root, source, eligible=None):
    run = input_path(root, source["path"])
    kind = source.get("format", "scorecard")
    if kind == "scorecard":
        yield from scorecard_verdicts(root, run, source, eligible)
    elif kind == "harbor":
        if not (run / "jobs").is_dir():
            raise ValueError(f"{run.name}: expected Harbor jobs directory")
        for key, attempt in aggregate_hard51.harbor_results(run / "jobs"):
            yield key, Verdict(attempt.reward, "scored", attempt.result, attempt.result)
    elif kind == "replay":
        report = run / "results.json"
        found = set()
        for key, attempt in aggregate_hard51.recovery_results(run):
            if attempt.reward in (0, 1):
                found.add(key[0])
                yield key, Verdict(attempt.reward, "scored", attempt.result, report, "replay")
        expected = {row["task_id"] for row in aggregate_hard51.read_json(report)
                    if row["verdict"] in ("passed", "failed")}
        if found != expected:
            raise ValueError(f"{run.name}: clean replay verdict has no matching patch attempt")
    else:
        raise ValueError(f"unknown source format {kind!r}")


def select_trials(runs, expected, primary, recoveries, *, mini=False):
    """Keep original scores and fill each unresolved slot at most once."""
    runs = runs.resolve()
    selected = {}
    for key, verdict in source_verdicts(runs, primary):
        if key not in expected or key in selected:
            raise ValueError(f"{key}: unexpected or duplicate primary trial")
        selected[key] = verdict

    if mini:
        decision = input_path(runs, primary["path"]) / "model-failure.json"
        if decision.is_file():
            record = aggregate_hard51.read_json(decision)
            key = record["task_id"], record["trial"]
            original = selected.get(key)
            if (record["classification"] != "model_failure" or record["outcome"] != "fail"
                    or not original or original.outcome != "infra_error" or not original.result):
                raise ValueError(f"{key}: model failure requires an unscored primary result")
            selected[key] = Verdict(0, "scored", original.result, decision, "model_failure")

    original_scores = {key for key, verdict in selected.items() if verdict.outcome == "scored"}
    recovered = set()
    eligible = expected - original_scores
    for source in recoveries:
        for key, verdict in source_verdicts(runs, source, eligible):
            if key not in eligible or verdict.outcome != "scored":
                continue
            if key in recovered:
                raise ValueError(f"{key}: multiple recovered verdicts")
            selected[key] = Verdict(verdict.reward, "scored", verdict.result, verdict.evidence,
                                    verdict.recovery or "retry")
            recovered.add(key)

    retained = {tuple(key) for key in primary.get("retained_recoveries", [])}
    if not retained.issubset(original_scores):
        raise ValueError("retained recovery has no scored primary verdict")
    rows = []
    for key in sorted(expected):
        verdict = selected.get(key, Verdict(None, "missing"))
        row = trial_row(key, verdict, key in retained)
        if mini:
            row.update(mini_evidence(verdict))
        rows.append(row)
    if "manual_timeout" in primary:
        if not mini:
            raise ValueError("manual timeout requires DeepSWE-mini")
        run = input_path(runs, primary["path"])
        cutoff = input_path(runs, primary["manual_timeout"], base=run)
        apply_manual_timeout(rows, run, cutoff, primary.get("manual_timeout_trajectory_sha256"))
    return rows


def apply_manual_timeout(rows, run, cutoff, trajectory_hash):
    """Count a documented stop without attributing a grade to the verifier."""
    record = aggregate_hard51.read_json(cutoff)

    def match(trials):
        return next((t for t in trials if t["task_id"] == record["task_id"] and t["trial"] == record["trial"]), None)

    row = match(rows)
    attempt = match(aggregate_hard51.read_json(run / "results.json")["trials"])
    if not row or row["outcome"] != "infra_error" or not attempt:
        raise ValueError("manual timeout requires an unresolved primary trial")
    task = tomllib.loads((run / "tasks" / row["task_id"] / "task.toml").read_text())
    start = datetime.fromisoformat(utc_timestamp(attempt["started_at"]))
    solo = datetime.fromisoformat(utc_timestamp(record["last_competing_response_utc"]))
    stop = datetime.fromisoformat(utc_timestamp(record["manual_stop_utc"]))
    if (attempt.get("failure_kind") != "missing_result" or attempt.get("result_path")
            or attempt.get("reward") is not None or start > solo
            or record["commit"] != task["metadata"]["base_commit_hash"]
            or (stop - solo).total_seconds() < task["agent"]["timeout_sec"]
            or abs((stop - start).total_seconds() - attempt["elapsed_s"]) > 1):
        raise ValueError("manual timeout requires a missing result after three hours of exclusive access")
    row.update(outcome="fail", recovery="manual_timeout", verdict_sha256=digest(cutoff),
               started_at=utc_timestamp(attempt["started_at"]), finished_at=utc_timestamp(record["manual_stop_utc"]),
               workers=aggregate_hard51.read_json(run / "run.json")["concurrency"])
    if trajectory_hash is not None:
        trajectory = cutoff.parent / "agent" / "mini-swe-agent.trajectory.json"
        if digest(trajectory) != trajectory_hash:
            raise ValueError("manual timeout trajectory hash mismatch")
        responses = aggregate_hard51.trajectory_responses(cutoff)
        if not responses:
            raise ValueError("manual timeout trajectory has no recorded responses")
        # The final request may still be in flight. Keep this trial out of timing aggregates.
        row.update(trajectory_sha256=trajectory_hash,
                   predicted_n=sum(r["timings"]["predicted_n"] for r in responses))


def mini_evidence(verdict):
    """Audit the committed patch and its verifier grade or timeout decision."""
    if verdict.outcome != "scored":
        return dict.fromkeys(MINI_FIELDS, "")
    read = aggregate_hard51.read_json
    trial = verdict.result.parent
    raw = read(verdict.result)
    artifacts = read(trial / "artifacts/manifest.json")
    if not any(a["destination"] == "artifacts/logs/artifacts" and a["status"] == "ok" for a in artifacts):
        raise ValueError(f"{raw['task_name']}: patch collection failed")
    run = verdict.evidence.parent
    # A resumed scorecard can contain jobs dispatched by an earlier wave.
    if origin := raw.get("config", {}).get("trials_dir"):
        # Harbor stores <run>/jobs/<task>/t<n>/<timestamp> in trials_dir.
        original = input_path(run.parent, Path(origin).parents[3].name)
        if original != run:
            if digest(original / verdict.result.relative_to(run)) != digest(verdict.result):
                raise ValueError("resumed trial differs from its original result")
            run = original
    evidence = {"workers": read(run / "run.json")["concurrency"],
                "patch_sha256": digest(trial / "artifacts/logs/artifacts/model.patch")}
    if verdict.recovery == "model_failure":
        record = read(verdict.evidence)
        if (raw["verifier_environment_mode"] != "separate" or raw["verifier_result"] is not None
                or (raw.get("exception_info") or {}).get("exception_type") != "VerifierTimeoutError"
                or record["patch_sha256"] != evidence["patch_sha256"] or not record["reason"].strip()):
            raise ValueError(f"{raw['task_name']}: model failure requires a matching patch and verifier timeout")
        return {**evidence, **dict.fromkeys(TEST_COUNTS, "")}
    rewards = read(trial / "verifier/reward.json")
    tests = read(trial / "verifier/ctrf.json")["results"]["tests"]
    if (raw["verifier_environment_mode"] != "separate" or not raw["reward_valid"]
            or rewards != raw["verifier_result"]["rewards"] or rewards["reward"] != verdict.reward
            or len(tests) != rewards["f2p_total"] + rewards["p2p_total"]
            or sum(t["status"] == "passed" for t in tests) != rewards["f2p_passed"] + rewards["p2p_passed"]):
        raise ValueError(f"{raw['task_name']}: inconsistent separate verifier evidence")
    return {**evidence, **{key: rewards[key] for key in TEST_COUNTS}}


def trial_row(key, verdict, retained_recovery):
    row = dict(zip(("task_id", "trial"), key))
    row.update(outcome=verdict.outcome, recovery="", result_sha256="", verdict_sha256="",
               trajectory_sha256="", started_at="", finished_at="", agent_seconds="", requests="")
    row.update(dict.fromkeys(TIMING_FIELDS, ""))
    if verdict.outcome != "scored":
        return row
    if verdict.reward not in (0, 1) or isinstance(verdict.reward, bool):
        raise ValueError(f"{key}: expected a binary verifier reward")
    result = verdict.result
    metadata = aggregate_hard51.read_json(result)
    if metadata["task_name"].rsplit("/", 1)[-1] != key[0]:
        raise ValueError(f"{key}: verifier result belongs to another task")
    row.update(outcome="pass" if verdict.reward else "fail",
               recovery=verdict.recovery or ("retry" if retained_recovery else ""),
               result_sha256=digest(result), verdict_sha256=digest(verdict.evidence))
    if metadata.get("started_at") and metadata.get("finished_at"):
        row.update(started_at=utc_timestamp(metadata["started_at"]),
                   finished_at=utc_timestamp(metadata["finished_at"]))
    if execution := aggregate_hard51.time_window(metadata.get("agent_execution")):
        row["agent_seconds"] = round(execution[1] - execution[0], 6)
    responses = aggregate_hard51.trajectory_responses(result)
    timings = [response.get("timings") for response in responses]
    if timings and all(t and all(field in t for field in TIMING_FIELDS) for t in timings):
        for field in TIMING_FIELDS:
            row[field] = round(sum(t[field] for t in timings), 6)
        row["requests"] = len(timings)
        row["trajectory_sha256"] = digest(result.parent / "agent" / "mini-swe-agent.trajectory.json")
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="benchmark directory")
    args = parser.parse_args(argv)
    try:
        manifest = aggregate_hard51.read_json(args.manifest)
        metadata = manifest["metadata"]
        task_ids = aggregate_hard51.read_json(args.manifest.parent / manifest["task_ids"])
        if len(set(task_ids)) != len(task_ids):
            raise ValueError("task list contains duplicates")
        if set(manifest["sources"]) != {run["id"] for run in metadata["runs"]}:
            raise ValueError("each publication run must have one source definition")
        rows = []
        mini = metadata["task_set"] == MINI
        for run in metadata["runs"]:
            source = manifest["sources"][run["id"]]
            recoveries = source.get("recoveries", [])
            if mini and any(s.get("format", "scorecard") != "scorecard" for s in [source["primary"], *recoveries]):
                raise ValueError("DeepSWE-mini requires Harbor scorecards")
            expected = {(task, trial) for task in task_ids for trial in range(1, run["repeats"] + 1)}
            for row in select_trials(args.runs, expected, source["primary"], recoveries, mini=mini):
                rows.append({"run": run["id"], **row})
        write_study(args.out, metadata, rows)
    except (KeyError, OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
