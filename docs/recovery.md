# Wave and trial recovery

## Resume a stopped wave

Stage the original `manifest.jsonl` and reviewed `run_commands.sh` in a fresh
run directory. Update each command's `--jobs-dir` to the absolute path of its
new trial slot. Copy the settings receipt and any `reviewed-verdicts.json`,
along with accepted per-trial job directories under `jobs/`. Leave the other
trial slots empty and launch the staged wave. The runner reuses accepted
results and runs the remaining entries.

## Retry a pre-agent infrastructure failure

Use `scripts/retry_infra.py` after diagnosing a failure. Keep the original
pinned task checkout, environment file, mounts, relay, and Harbor installation
available. Prepare a fresh directory with the selected trials and launch when
the primary wave frees the endpoint slot.

```sh
python3 scripts/retry_infra.py prepare --source-run runs/original \
  --run-dir runs/retry --trial task-id/t1
python3 scripts/retry_infra.py check --run-dir runs/retry
bash runs/retry/launch.sh
```

If Harbor exited without a trial result, review the original log for a
conclusive pre-agent error. Use
`--confirm-pre-agent task-id/t1=runs/original/logs/task-id--t1.log` in place of
`--trial task-id/t1` for that trial. The prepare step checks existing results
for a terminal exception before agent execution and refuses trials with agent
or verifier activity. Review `plan.json` for the original evidence and
commands. The manifest carries over the trial and seed. Each retry uses Docker
and writes to a fresh jobs directory. Record any backend change when comparing
the retry with its source run.

If the source used a direct HTTP endpoint that Docker cannot reach, add
`--relay-image 'docker.io/library/python@sha256:<digest>'` to `prepare`. Pull
that Python 3.12 image locally and install `socat`. The runner creates a
private Unix socket to the original endpoint and mounts it into a relay in
Harbor's sandbox network namespace. The agent reaches the relay on loopback.
The receipt still checks the original endpoint. Separate retry plans can run
concurrently with independent sockets.

`check` verifies the endpoint against the original receipt and runs Harbor's
Docker egress capability probe. Launch repeats those checks and uses the
original network policy. On GTi13, launch with
`runs/local-qwen4-runner/run-with-model.sh runs/retry/launch.sh` to supply the
original loopback relay. Launch runs serially, uses the wave's four-hour outer
watchdog, and records each attempt before moving on. Review `attempts.jsonl`,
per-trial logs, `receipt.json`, and `results.json` in the retry directory. Use
successful same-settings retries to fill only the matching infrastructure gaps
when reporting scores.

Generated recovery artifacts and local notification scripts live under the
gitignored `runs/` directory. For an example of a container runtime outage
and retry, see the [December Flipt incident](../records/hard51-20261206-flipt.md).

## Verify a recovered patch

`scripts/verify_recovery.py` runs a plan serially on the Halogen host using
Harbor 0.27, Docker Compose, and `socat`. It requires a fresh run directory,
the original settings receipt, and a locally pulled Python 3.12 relay image
specified by digest. The relay exposes Halogen inside the sandbox through
loopback and a host Unix socket. The relay container uses the runner's UID and
GID to access the socket.

The plan is an ordered JSON array with a `task_id` in each entry. Optional
`serial_go`, `verifier_timeout_multiplier`, and `memory_mb` settings are
recorded with the outcomes. Report trials with changed limits separately.

```sh
python3 scripts/verify_recovery.py --plan /path/to/plan.json \
  --run-dir runs/recovery --original-receipt runs/original/receipt.json \
  --relay-image 'docker.io/library/python@sha256:<digest>'
```

For each task the runner checks the reference and empty-patch controls,
captures the agent's diff, and applies it in a new sandbox for grading. The
result must include every required test. Controls, attempts, and replays have
separate logs. The runner records failed steps in `results.json` before
continuing.

For runner workarounds, affected trials, and artifact locations on Evo, see
the [November HARD-51 recovery record](../records/hard51-20261127.md).
