# agent-evals

Independent, artifact-first reruns of agentic coding benchmarks against
self-hosted model endpoints. Current target: **SWE-bench Pro v2 (HARD-51)**
against Qwen4 35B A3B on Strata. **Harbor with mini-swe-agent or Codex** runs Scale's
pinned v2 Harbor task tree (`scaleapi/SWE-bench_Pro-os`, `v2/tasks/`) with
the release gate protocol where locally reproducible.

This repo produces *auditable artifacts*, not leaderboard submissions — Scale's
SEAL boards are populated by Scale's own runs (no public intake). The audience
for a run from this repo is third-party trackers (deepswe.dev, llm-stats) and
anyone who wants to re-grade us.

## Design rules

1. **Receipts before runs.** Every run starts by snapshotting the endpoint's
   live settings (`/health`, `/v1/models`, and cache counters from `/cache` or
   Strata's `/metrics`) into a receipt.
2. **Deterministic manifests.** Task × trial grids are generated files with
   explicit seeds — never implicit iteration order, never wall-clock-derived
   seeds inside the library.
3. **Generation is not execution.** `render_commands.py` emits the exact shell
   commands a run would execute; a human reads them before anything runs.
4. **Stdlib only** for the core library (python3.12+ anywhere, no venv needed on
   the node). `datasets` is only needed by `fetch_tasks.py` (network).
5. **No network in tests.** `make test` must pass offline, always.

## Layout

```
benchlib/            library (config, manifest, render, harbor, receipts, smoke)
scripts/             thin CLI wrappers (no logic worth testing twice)
configs/             per-model + per-benchmark configs (JSON)
tests/               unittest suite, fixtures included
receipts/            standalone endpoint settings receipts (gitignored payloads, keep json)
runs/<run-id>/       one directory per run, self-contained (gitignored):
                     receipt.json, manifest.jsonl, run.json (meta),
                     run_commands.sh (generated, never auto-run),
                     jobs/<task>/t<n>/ (harbor --jobs-dir output),
                     results.json + scorecard
```

## Workflow

One run id (`RUN`) keys every step; all artifacts of a run land under
`runs/<RUN>/` and later runs never overwrite earlier ones. `render` and
`collect` derive the same jobs root (`runs/<RUN>/jobs`) from the manifest
path, so they cannot drift apart.

```sh
make test                                   # offline unit tests
make pytest                                 # same suite under pytest+uv (dev extra)
export RUN=20261126T2100-flash              # pick a memorable run id once
make receipt                                # snapshot endpoint settings
make receipt RUN=$RUN                       # -> runs/$RUN/receipt.json (pins resolved model)
make manifest RUN=$RUN T_TASKS=tasks/hard51.json  # -> runs/$RUN/manifest.jsonl + run.json
make render RUN=$RUN                        # -> runs/$RUN/run_commands.sh (NOT executed)
# review runs/$RUN/run_commands.sh, then launch the wave on the runner host
# (cwd = repo root, env file at protocol.env_file present)
python3 scripts/run_wave.py "runs/$RUN"      # run reviewed commands and clean up each task image
make smoke                                  # single canary chat request, verifies API + effort
```

The rendered script embeds the receipt's sampling fingerprint. The wave writes
the scorecard and exits 2 if any trial lacks a score. Review those gaps using the
[recovery workflow](#recovery).

### Choose the agent

Set `protocol.agent` in the benchmark config or pass `AGENT=codex` to
`make render` (`--agent codex` on `scripts/render_commands.py`). The default
is `mini-swe-agent`, including for older benchmark configs. Use a separate
run ID for each agent so both runs retain their own results.

```sh
make render RUN="$RUN" AGENT=codex
```

Pass your runner's `BENCH_CONFIG` and `MODEL_CONFIG` as usual when using a
model relay.

The Codex option uses `locked_codex:LockedCodex` from Scale's pinned checkout.
Harbor loads it from the `tooling/` directory beside `protocol.tasks_root`.
It installs the checksum-pinned Codex CLI (currently 0.155.1) and uses the
model config's `base_url` and `reasoning_effort`. The endpoint must serve the
Responses API. Harbor reads `MSWEA_API_KEY` from the configured env file for
either agent. The Docker image cache and model relay work with either agent.

Codex saves `agent/model.patch` for replay. The wave score uses the task's
Harbor verifier. For Scale's clean-container score, replay the saved patch
with the pinned checkout's `patch_replay:PatchReplayAgent`. The locked Codex
wrapper also applies a 49-minute deadline inside the container on Harbor
0.27, independent of the wave's Harbor timeout multiplier.

## Protocol alignment (what we match from Scale's release gate, locally)

- Task source of truth: **pinned official Harbor tree** `v2/tasks/` at
  `official_repo_sha` in the bench config (642 tasks; `v2/hard51_ids.txt`
  cross-checked byte-identical against the HF dataset's `hard` config).
  Split data on HF is used for task-id lists only.
- Scale's own release gate (`v2/GATE.md`) ran this tree under **Harbor 0.22 on
  Modal** with oracle/nop controls (642/642 both ways). We run **Harbor 0.27,
  `-e docker`, `-a mini-swe-agent 2.4.6`** on bare metal — same task semantics
  (the pinned tree is authoritative for turn limits, test scripts, parsers),
  different infrastructure. The verifier grades final container state
  (`tests/run_script.sh` + `parser.py`) during the standard run. Serial
  recovery captures the model patch and grades it in a fresh container.
- Agent phase network: offline except `--allow-agent-host <endpoint-ip>` — the
  model endpoint is the only egress (git-history exploit class is why v2
  exists; the same concern applies to network).
- Oracle (`-a oracle`) and nop (`-a nop`) control runs are first-class: before
  trusting model numbers, reproduce the gate's 642→642 / 0-pases controls on
  the pilot subset.
- Sampling: model card's thinking-mode defaults (temp 1.0, top_p 0.95,
  top_k 20) + `reasoning_effort` explicit in config (Scale board rows carry
  effort tags; ours will too).

GTi13's Docker pilot completed with mini-swe-agent 2.4.6 and verifier output
for all 311 required NodeBB tests. The oracle and nop controls returned rewards
of 1.0 and 0.0 respectively. The Qwen4 `high` trial returned 0.0 with one
failing test. See `runs/local-qwen4-gti13-20261206/` on GTi13 for the artifacts.

## Runner placement

The eval runner uses Docker Engine and Docker Compose on GTi13 or Evo x2.
Install Harbor with `uv tool install 'harbor==0.27.0'` and check out
`scaleapi/SWE-bench_Pro-os` at the configured `official_repo_sha` under
`protocol.tasks_root`. Put `litellm==1.108.18` in `~/pins/litellm.txt`.
`protocol.uv_constraint` mounts that file into each trial to pin the agent's
LiteLLM install.

Choose the model config and bench config for the host. For direct connections,
the model config's `base_url` and `protocol.allow_agent_host` must point to
the same endpoint. If the Docker bridge cannot reach the endpoint, use a
Unix-socket relay as shown below and verify it with a pilot trial before the
wave. The default is one trial at a time for Strata's single slot. On a
multi-slot endpoint such as Halogen on Evo x2, set a limit that fits the
available model slots and host resources.

```sh
python3 scripts/run_wave.py "runs/$RUN" --concurrency 3
```

The runner fills slots as trials finish. It appends attempts to `attempts.jsonl`
as it receives their results and writes `results.json` in manifest order. In
parallel mode each slot prepares its task image before launching Harbor. Trials
that share an image reuse its preparation and keep it until the last trial
using it finishes.

### Local Docker runner on GTi13

GTi13 has Docker Engine, Docker Compose and `socat`. The local setup uses
`uv tool install 'harbor==0.27.0'`, the same pinned task checkout and LiteLLM
constraint as Evo, and `runs/mini-swe.env` with `MSWEA_API_KEY=dummy`.

The machine-specific files are in `runs/local-qwen4-runner/`. Its bench
config sets `protocol.extra_docker_compose` to the relay overlay. The overlay
mounts a temporary host Unix socket into a Python relay in Harbor's sandbox
network namespace. The agent uses loopback
for inference and Harbor enforces the agent-phase egress policy. The receipt
queries Strata directly from the host.

```sh
export RUN=local-qwen4-$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "runs/$RUN"
python3 -c 'import json; print(json.load(open("tasks/hard51.json"))[0])' > "runs/$RUN/task.txt"
make receipt RUN="$RUN" MODEL_CONFIG=configs/qwen4-35b-a3b-high.json
make manifest RUN="$RUN" MODEL_CONFIG=configs/qwen4-35b-a3b-high.json \
  T_TASKS="runs/$RUN/task.txt" TRIALS=1
make render RUN="$RUN" MODEL_CONFIG=runs/local-qwen4-runner/model.json \
  BENCH_CONFIG=runs/local-qwen4-runner/bench.json
# Review the command before running it.
cat "runs/$RUN/run_commands.sh"
printf 'exec python3 scripts/run_wave.py %q\n' "runs/$RUN" > "runs/$RUN/wave.sh"
runs/local-qwen4-runner/run-with-model.sh "runs/$RUN/wave.sh"
```

In serial mode the runner prefetches one upcoming Docker image while the
current trial runs. It skips reused trials and cached
images. Prefetch makes up to three pull attempts within 30 minutes. If it
fails, Harbor can pull the image on demand. The wave records each new trial
before removing its prebuilt image tag, including when Harbor fails. If
Docker refuses to remove an image that is still present, the runner stops
starting new trials and records any trials already running.

#### GTi13 task image registry

The persistent Docker container `agent-evals-registry` listens at
`127.0.0.1:5000` on GTi13. Its compressed image data, digest inventory, and
seeding log live under `~/.local/share/agent-evals/registry/`.

```sh
docker ps --filter name=agent-evals-registry
curl -fsS http://127.0.0.1:5000/v2/_catalog
systemctl --user status agent-evals-registry-seed.service
```

Add `--image-registry 127.0.0.1:5000` to the `scripts/run_wave.py`
invocation in `wave.sh` to use the cache. The runner pulls and unpacks each
image when needed, tags it with the original task image name, and removes it
from Docker after the trial. The registry retains the compressed layers.
Missing cache entries fall back to the source registry.

To resume seeding from the digest inventory, run
`bash scripts/seed_image_registry.sh ~/.local/share/agent-evals/registry/hard51-images.tsv`.
The seeder skips tags that already match their pinned manifest digests.

To continue a stopped wave, stage the original manifest and reviewed commands
in a fresh directory and change each command's `--jobs-dir` to match. Copy
accepted per-trial job directories to their matching slots, along with the
settings receipt and any `reviewed-verdicts.json`. The wave reuses those
results and runs the other manifest entries.

### Element memory limit

The runner gives Element task `66d0b318` 8192 MiB by default.
The task hit its upstream 4096 MiB limit, and the November recovery
passed at 8192 MiB. Generated commands record the override. To specify a
different limit, map the full task ID to a positive integer in
`protocol.task_memory_mb`.

### Harbor 0.27 model response timeout

Apply the sidecar patch when model requests go through GOST. It raises the
upstream response-header timeout from 15 seconds to 3600 seconds, matching
the mini-swe-agent request timeout.

```sh
harbor_python="$(dirname "$(readlink -f "$(command -v harbor)")")/python"
sidecar_dir=$("$harbor_python" -c 'from harbor.environments.docker import EGRESS_CONTROL_SIDECAR_CONTEXT_PATH; print(EGRESS_CONTROL_SIDECAR_CONTEXT_PATH)')
patch --forward -d "$sidecar_dir" -p0 < patches/harbor-0.27-egress-read-timeout.patch
```

Harbor builds the patched sidecar under a new context-derived image tag at the
next trial. Confirm that a trial receives a model response that takes over
15 seconds before starting the full benchmark.

## Recovery

### Retry a pre-agent infrastructure failure

Use `scripts/retry_infra.py` after diagnosing a failure.
Keep the original pinned task checkout, environment file, mounts, relay, and
Harbor installation available. Prepare a fresh directory with the selected
trials. Launch when the primary wave has freed the endpoint slot.

```sh
python3 scripts/retry_infra.py prepare --source-run runs/original \
  --run-dir runs/recovery --trial task-id/t1
python3 scripts/retry_infra.py check --run-dir runs/recovery
bash runs/recovery/launch.sh
```

If Harbor exited without a trial result, review the original log for a
conclusive pre-agent error and select that trial with
`--confirm-pre-agent task-id/t1=runs/original/logs/task-id.log`. The prepare
step checks existing results for a terminal exception before agent execution
and refuses trials with agent or verifier activity. Review `plan.json` for
the original evidence and commands. The manifest carries over the trial and
seed. Each retry uses Docker and writes to a fresh jobs directory. Record any
backend change when comparing the retry with its source run.

If the source used a direct HTTP model endpoint that Docker cannot reach, add
`--relay-image docker.io/library/python@sha256:<digest>` to `prepare`. Pull
that Python 3.12 image locally and install `socat`. The runner creates a
private Unix socket to the original endpoint and mounts it into a relay in
Harbor's sandbox network namespace. Harbor allows the agent to reach the
relay on loopback. The receipt still checks the original endpoint. Start
separate retry plans to run trials concurrently with independent sockets.

`check` verifies the endpoint against the original receipt and runs Harbor's
Docker egress capability probe. Launch repeats those checks and
uses the original network policy. On GTi13, replace the launch command with
`runs/local-qwen4-runner/run-with-model.sh runs/recovery/launch.sh` to supply
the original loopback relay. Launch runs serially, uses the waves' four-hour
outer watchdog, and records each attempt before moving on. Review
`attempts.jsonl`, per-trial logs, `receipt.json`, and
`results.json` in the recovery directory. Use successful same-settings retries
to fill only the matching original infrastructure gaps when reporting scores.

See the [December Flipt incident](records/hard51-20261206-flipt.md) for an
example involving a container runtime outage. Generated recovery artifacts
and local notification scripts live under the gitignored `runs/` directory.

### Verify a recovered patch

`scripts/verify_recovery.py` runs a plan serially on the Halogen host using
Harbor 0.27, Docker Compose and `socat`. It requires a fresh run directory,
the original settings receipt and a locally pulled Python 3.12 relay image.
Pass the relay image by digest. The relay exposes the existing Halogen server
inside the sandbox through its loopback interface and a host Unix socket.
The relay container uses the runner's UID and GID to access that socket.

The plan is an ordered JSON array with a `task_id` in each entry. Optional
`serial_go`, `verifier_timeout_multiplier` and `memory_mb` settings are recorded
with the outcomes. Keep trials with changed resource limits separate from
standard scores. Run with:

```sh
python3 scripts/verify_recovery.py --plan /path/to/plan.json \
  --run-dir runs/recovery --original-receipt runs/original/receipt.json \
  --relay-image docker.io/library/python@sha256:<digest>
```

For each task the runner checks the reference and empty-patch controls, captures
the agent's diff, and applies it in a new sandbox for grading. The result must
include every required test. Controls, attempts, and replays have separate logs
and the runner records failed steps in `results.json` before continuing.

See the [November HARD-51 recovery record](records/hard51-20261127.md) for
the runner workarounds, affected trials, and artifact locations on Evo.

## Honest limits

- Not Scale's locked protocol verbatim — no trusted relay here; we are an
  independent rerun and will be labeled as such wherever quoted.
- Trials at temperature 1.0 ⇒ confidence intervals; report them, don't hide them.
- halogen's prompt cache is ON at the current defaults; the receipt records it.
  Cache mode can trade exactness for speed — the receipt, not this README, is
  the truth for a given run.
