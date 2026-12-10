# Run options and artifacts

Run commands from the repository root on a configured runner. Use a fresh run
ID for each new wave as shown in the [quick start](../README.md#quick-start).

## Select tasks and configs

`T_TASKS` accepts a JSON array of task IDs or a text file with one ID per line.
Use `tasks/hard51.json` for HARD-51 or `tasks/v2_all.json` for the full v2 tree.
The benchmark config sets the trial count (three by default). Use `TRIALS=1` with
`make manifest` for a single pass.

The Makefile defaults to `configs/qwen4-35b-a3b.json` and
`configs/swe-bench-pro-v2.json`. Pass `MODEL_CONFIG` to `make receipt`,
`make manifest`, and `make render` when changing the model or sampling. Pass
`BENCH_CONFIG` to `make manifest` and `make render` when changing the benchmark
settings. For a relay, the receipt queries the original endpoint and rendering
uses the model config with the relay URL. See the
[GTi13 example](runner-setup.md#local-docker-runner-on-gti13).

`make smoke` sends one chat request using the selected model config to check
that the endpoint accepts the configured effort. `make receipt` without `RUN`
stores a standalone snapshot under `receipts/`.

The checked-in task lists are sufficient to run the benchmark. To regenerate
them from Hugging Face, use `uv run --with datasets python scripts/fetch_tasks.py`.
The `datasets` dependency is specific to fetching.

## Choose an agent

The default is mini-swe-agent, including for older benchmark configs. Set
`protocol.agent` in the benchmark config or select Codex when rendering.

```sh
make render RUN="$RUN" AGENT=codex
```

The CLI equivalent is `--agent codex` on `scripts/render_commands.py`. Use
separate run IDs when comparing agents.

The Codex option uses `locked_codex:LockedCodex` from the pinned Scale checkout.
Harbor loads it from `tooling/` beside `protocol.tasks_root`. The wrapper
installs the checksum-pinned Codex CLI (0.155.1 at the configured checkout) and
uses the model config's `base_url` and `reasoning_effort`. The endpoint must
serve the Responses API. Both agents use `MSWEA_API_KEY` from the configured
env file and work with the Docker image cache and model relay.

Codex saves `agent/model.patch`. The wave score comes from the task's Harbor
verifier. To reproduce Scale's clean-container scoring step, replay the patch
with `patch_replay:PatchReplayAgent` from the pinned checkout. On Harbor 0.27,
the locked Codex wrapper also applies a 49-minute container deadline
independently of the wave's Harbor timeout multiplier.

## Set concurrency

The wave defaults to one trial at a time for Strata's single slot. For a
multi-slot endpoint such as Halogen on Evo x2, set `--concurrency` to a limit
that fits the available model slots and host resources.

```sh
python3 scripts/run_wave.py "runs/$RUN" --concurrency 3
```

The runner fills slots as trials finish. Each slot prepares its task image
before launching Harbor. Trials sharing an image reuse the preparation and
keep the image until the last trial using it finishes.

## Read the artifacts

| Path under `runs/<run-id>/` | Contents |
| --- | --- |
| `receipt.json` | Endpoint settings, resolved model, and sampling fingerprint |
| `manifest.jsonl`, `run.json` | Task and trial grid with explicit seeds, plus run metadata |
| `run_commands.sh` | Generated Harbor commands with the receipt's sampling fingerprint |
| `jobs/<task>/t<n>/` | Harbor job output for one trial |
| `logs/`, `attempts.jsonl` | Trial logs and outcomes recorded as they arrive |
| `results.json` | Scorecard and trial results in manifest order |

`make render` and `make collect` derive the same jobs directory from the
manifest path. The wave writes `results.json` itself. To harvest Harbor jobs
scored outside the wave runner, use `make collect RUN="$RUN"`.
An unscored trial gives the wave exit status 2. Use the
[recovery guide](recovery.md) to diagnose the gap.

## Develop locally

`benchlib/` holds the standard-library implementation and `scripts/` provides
the CLI entry points. `configs/` holds the benchmark and model settings.
`make test` runs the offline `unittest` suite with bundled fixtures. `make pytest`
runs the same tests through pytest with `uv`.
