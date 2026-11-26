# agent-evals

Independent, artifact-first reruns of agentic coding benchmarks against
self-hosted model endpoints. Current target: **SWE-bench Pro v2 (HARD-51)**
against the local `halogen-flash` Qwen3.8-Flash-Next endpoint, harness
`mini-swe-agent`, protocol aligned with Scale's locked protocol where locally
reproducible.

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
benchlib/            library (config, manifest, render, collect, receipts)
scripts/             thin CLI wrappers (no logic worth testing twice)
configs/             per-model + per-benchmark configs (JSON)
tests/               unittest suite, fixtures included
receipts/            endpoint settings receipts (gitignored payloads, keep json)
runs/                run outputs (gitignored)
```

## Workflow

```sh
make test                                   # offline unit tests
make receipt                                # probe endpoint, write settings receipt
make fetch                                  # download v2 + HARD-51 task ids (needs `datasets`)
make manifest T_TASKS=tasks/hard51.json     # build trial grid manifest
make render M=<manifest.jsonl>              # render runnable commands (does not run)
make collect M=<manifest.jsonl>             # gather patches -> predictions.json
make smoke                                  # single canary chat request, verifies API + effort
```

## Protocol alignment (what we match from Scale's locked protocol, locally)

- Split: `ScaleAI/SWE-bench_Pro` default config (**v2**, 642 tasks); primary
  subset **HARD-51** (`v2/hard51_ids.txt`).
- Task images: `ghcr.io/scaleapi/swe-bench_pro-v2:{instance_id}` (public ghcr).
- Turn limit 250, uncapped cost (per Scale board legend for un-grayed rows).
- Offline agent phase: no web tools inside task containers (git-history
  exploit class is why v2 exists; containers still carry `.git` — the harness
  must not let the agent browse it).
- Sampling: model card's thinking-mode defaults (temp 1.0, top_p 0.95,
  top_k 20) + `reasoning_effort` explicit in config (Scale board rows carry
  effort tags; ours will too).
- Grading: harbor verifiers from the shipped task dirs; record both grades if
  re-grade applies.

**TODO gate before any real run:** pin the `mini-swe-agent` version and verify
the command template in `configs/swe-bench-pro-v2.json` against that version's
actual flags. The template is deliberately a template — rendering it is
tested; its content must be validated once, on the runner, not from memory.

## Runner placement

The benchmark driver should run **on evo-x2-ubuntu** (the model host): task
containers need local container runtime + RAM, and loopback removes tailnet
jitter from decode measurements. This repo lives on the gateway; clone it to
the node before running. `configs/halogen-flash-next.json` records
`run_host_hint` for the driver.

## Honest limits

- Not Scale's locked protocol verbatim — no trusted relay here; we are an
  independent rerun and will be labeled as such wherever quoted.
- Trials at temperature 1.0 ⇒ confidence intervals; report them, don't hide them.
- halogen's prompt cache is ON at the current defaults; the receipt records it.
  Cache mode can trade exactness for speed — the receipt, not this README, is
  the truth for a given run.
