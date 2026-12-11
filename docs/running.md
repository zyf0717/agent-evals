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

Both agents save `agent/model.patch` under each Harbor trial before grading.
The mini-swe-agent wrapper captures the final repository diff against the
starting commit, including new non-ignored files and binary changes, while
preserving the agent's index. An empty patch means the repository had no
capturable changes. A missing patch means capture was unavailable or failed.
This default applies when rendering new run commands.

The wave score comes from the task's Harbor verifier. Review the patches
after the wave, when the scores and verifier logs are available. To check
whether a verdict reproduces from the patch alone, use the original task
and verifier overrides to replay the patch in a fresh container. Set
`TASK_DIR` and `PATCH_PATH` to absolute paths.

```sh
PYTHONPATH="$PWD/scripts" harbor run -p "$TASK_DIR" -e docker \
  -a recovery_agents:ExactReplayAgent --ak "patch_path=$PATCH_PATH" \
  -n 1 --jobs-dir "runs/$RUN/replays"
```

On Harbor 0.27, the locked Codex wrapper applies a 49-minute container
deadline independently of the wave's Harbor timeout multiplier.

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
| `jobs/<task>/t<n>/<job>/<trial>/agent/model.patch` | Final repository patch for review and replay |
| `logs/`, `attempts.jsonl` | Trial logs and outcomes recorded as they arrive |
| `results.json` | Scorecard and trial results in manifest order |

`make render` and `make collect` derive the same jobs directory from the
manifest path. The wave writes `results.json` itself. Use
`make collect RUN="$RUN"` to reconstruct the scorecard or include Harbor jobs
run directly. Collection includes every manifest entry and uses any recorded
process failures in `attempts.jsonl` and matching reviews in
`reviewed-verdicts.json`. Both commands exit with status 2 if a trial is
unscored. The collector's `--allow-missing` option permits absent results
while still counting them in the scorecard. Use the
[recovery guide](recovery.md) to diagnose gaps.

### Compare HARD-51 runs

```bash
python3 scripts/aggregate_hard51.py "$RUN" runs --baseline qwen4-xhigh --baseline "$OTHER_RUN"
```

Use a run directory name or a named historical group from `--help`. The report
reads the finished scorecard or completed entries in the live journal. A
comparison uses the completed task IDs and trial numbers shared by all selected
runs. Wins and losses count verdict changes for each baseline where both sides
were scored.

Passes per active hour divides passes by the union of the selected trial
intervals, so overlapping trials count once and gaps between them are excluded.
Recorded output tokens per pass include tokens from failed and unscored trials
in the selection. Named groups use their retained attempts after retries.
The report includes timing coverage, median and nearest-rank p90 trial wall
time, and mean seconds per measured phase. Agent time outside prefill and decode
includes tool execution and request overhead. Phase samples use the selected
agent trial's Harbor timestamps, including for trials scored by a separate
verifier replay.

Decode buckets use cached plus fresh tokens at request start. The fixed bucket
boundaries include Strata's 20,480-token KV residency setting. Prefill buckets
count requests with fresh input. Bucket limits are inclusive and a null limit
represents overflow. Recorded Strata offload settings appear under
`strata_config`.

Export the Strata journal from the inference host to add expert-cache hit rate
and the share of routed experts sent over PCIe.

```bash
journalctl --user -u strata.service -o json --no-pager --grep '^\[strata\] done:' > strata.jsonl
python3 scripts/aggregate_hard51.py "$RUN" runs --baseline qwen4-xhigh --strata-journal strata.jsonl
```

The report shows request-level medians, p10 for cache hits, p90 for PCIe share,
and matched request counts, overall and by decode context bucket. The journal
must cover the selected runs. Absent or ambiguous matches reduce coverage.

## Develop locally

`benchlib/` holds the standard-library implementation and `scripts/` provides
the CLI entry points. `configs/` holds the benchmark and model settings.
`make test` runs the offline `unittest` suite with bundled fixtures. `make pytest`
runs the same tests through pytest with `uv`.
