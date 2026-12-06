# agent-evals

Independent, artifact-first reruns of agentic coding benchmarks against
self-hosted model endpoints. Current target: **SWE-bench Pro v2 (HARD-51)**
against the local `halogen-flash` Qwen3.8-Flash-Next endpoint, harness
**Harbor (`-e podman -a mini-swe-agent`) running Scale's own pinned v2 Harbor
task tree** (`scaleapi/SWE-bench_Pro-os`, `v2/tasks/`), protocol aligned with
Scale's release gate where locally reproducible.

This repo produces *auditable artifacts*, not leaderboard submissions — Scale's
SEAL boards are populated by Scale's own runs (no public intake). The audience
for a run from this repo is third-party trackers (deepswe.dev, llm-stats) and
anyone who wants to re-grade us.

## Design rules

1. **Receipts before runs.** Every run starts by snapshotting the endpoint's
   live settings (`/health`, `/v1/models`, `/cache`) into `receipts/`. A
   benchmark number without a settings receipt is folklore.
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
# review runs/$RUN/run_commands.sh, then execute it on the runner host
# (cwd = repo root, runs/<RUN>/mini-swe.env present)
make collect RUN=$RUN                       # runs/$RUN/jobs -> results.json + scorecard
make smoke                                  # single canary chat request, verifies API + effort
```

The rendered script embeds the receipt's sampling fingerprint; collect exits 2
while manifest entries lack results (infrastructure gaps, rerun those).

## Protocol alignment (what we match from Scale's release gate, locally)

- Task source of truth: **pinned official Harbor tree** `v2/tasks/` at
  `official_repo_sha` in the bench config (642 tasks; `v2/hard51_ids.txt`
  cross-checked byte-identical against the HF dataset's `hard` config).
  Split data on HF is used for task-id lists only.
- Scale's own release gate (`v2/GATE.md`) ran this tree under **Harbor 0.22 on
  Modal** with oracle/nop controls (642/642 both ways). We run **Harbor 0.27,
  `-e podman`, `-a mini-swe-agent 2.4.6`** on bare metal — same task semantics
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

**Gate status:** harness pinning (mini-swe-agent 2.4.6 via harbor `--ak
version`) was validated against the installed harbor 0.27 schema on the node,
not from memory. Remaining pre-fleet gate: one-task pilot (agent + verify)
plus oracle/nop controls on that same task, with explicit go.

## Runner placement

The benchmark driver runs **on evo-x2-ubuntu**: task containers need local
container runtime + RAM. As of 2026-12-06 the model endpoint is no longer on
the same box (strata/qwen4-35b-a3b on the gateway host via
`http://100.105.153.85:1234/v1`), so decode measurements include tailnet
latency and every trial's egress allowlist must carry the endpoint's IP
(`protocol.allow_agent_host` -- moved together with the model config
`base_url`). This repo lives on the gateway; clone it to the node before
running. The active model config records `run_host_hint` for the driver.

Runner prerequisites (all present as of 2026-11-26, recorded here so a fresh
box is checkable): `podman`, `harbor` (`uv tool install harbor`), and a clone
of `scaleapi/SWE-bench_Pro-os` at the pinned `official_repo_sha` under
`~/repos/`, with the task tree path matching `protocol.tasks_root`. Also
`~/pins/litellm.txt` (contents: `litellm==1.108.18`) on the runner:
`protocol.uv_constraint` bind-mounts it into every trial env as
`UV_CONSTRAINT`, because mini-swe installs litellm unpinned and floating to
newest has broken twice (1.111.0 crash, Nov recovery; misclassified
connection errors, Dec 2026 pilot). Wave execution is **serial**
(concurrency 1): the current endpoint serves a single slot — see the model
config notes and the bench config notes.

Generated run scripts disable Podman's Compose provider banner because Harbor
parses Compose output to detect the task image's package manager. Set
`PODMAN_COMPOSE_WARNING_LOGS=false` in the runner environment when executing
individual Harbor commands outside the generated script.

### Harbor 0.27 model response timeout

Apply the sidecar patch on the runner after installing Harbor 0.27.0. It raises
GOST's upstream response-header timeout from 15 seconds to 3600 seconds, matching
the mini-swe-agent request timeout.

```sh
harbor_python="$(dirname "$(readlink -f "$(command -v harbor)")")/python"
sidecar_dir=$("$harbor_python" -c 'from harbor.environments.podman import PodmanEnvironment; print(PodmanEnvironment._EGRESS_CONTROL_SIDECAR_CONTEXT_PATH)')
patch --forward -d "$sidecar_dir" -p0 < patches/harbor-0.27-egress-read-timeout.patch
```

Harbor builds the patched sidecar under a new context-derived image tag at the
next trial. Confirm that a trial receives a model response that takes over
15 seconds before starting the full benchmark.

## Verified recovery

`scripts/verify_recovery.py` runs a plan serially on the Halogen host using
Harbor 0.27, rootless Podman and `socat`. It requires a fresh run directory,
the original settings receipt and a locally pulled Python 3.12 relay image.
Pass the relay image by digest. The relay exposes the existing Halogen server
inside the sandbox through its loopback interface and a host Unix socket.

The plan is an ordered JSON array with a `task_id` in each entry. Optional
`serial_go`, `verifier_timeout_multiplier` and `memory_mb` settings are recorded
with the outcomes. Treat memory overrides as diagnostic results. Run with:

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
