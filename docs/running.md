# Run options and artifacts

Run commands from the repository root on a configured runner. Use a fresh run
ID for each new wave as shown in the [quick start](../README.md#quick-start).

## Select tasks and configs

`T_TASKS` accepts a JSON array of task IDs or a text file with one ID per line.
Use `tasks/hard51.json` for HARD-51 or `tasks/v2_all.json` for the full v2 tree.
For [DeepSWE-mini](deepswe-mini.md), pass its `BENCH_CONFIG` to both manifest
and render. You can omit `T_TASKS` for a config with a single subset.
The benchmark config sets the trial count (three by default). Use `TRIALS=1` with
`make manifest` for a single pass.

The Makefile looks for `qwen4-35b-a3b.json` and `swe-bench-pro-v2.json`
in `configs/local/` first, then in `configs/`. Pass `MODEL_CONFIG` to `make receipt`,
`make manifest`, and `make render` when changing the model or sampling. Pass
`BENCH_CONFIG` to `make manifest` and `make render` when changing the benchmark
settings. For a relay, the receipt queries the original endpoint and rendering
uses the model config with the relay URL. See the
[GTi13 example](runner-setup.md#local-docker-runner-on-gti13).

`make smoke` sends one chat request using the selected model config to check
that the endpoint accepts the configured effort. `make receipt` without `RUN`
stores a standalone snapshot under `receipts/`.

For Gufo, [the Glimmer configuration](../configs/gufo-muse-glimmer-1.5-30b.json)
targets `muse-glimmer-1.5-30b` at `http://127.0.0.1:1234/v1` with `xhigh`
reasoning. For a remote server, copy the file into `configs/local/` and set
`base_url` to the server URL. Check the endpoint before preparing a run.

```sh
make receipt MODEL_CONFIG=configs/local/gufo-muse-glimmer-1.5-30b.json
```

To regenerate the SWE-bench Pro lists from Hugging Face, use
`uv run --with datasets python scripts/fetch_tasks.py`. For DeepSWE-mini,
use `python3 scripts/fetch_tasks.py --deepswe-mini`.

## Choose an agent

The default is mini-swe-agent, including for older benchmark configs. For
SWE-bench Pro, set `protocol.agent` or select Codex when rendering.

```sh
make render RUN="$RUN" AGENT=codex
```

The CLI equivalent is `--agent codex` on `scripts/render_commands.py`. Use
separate run IDs when comparing agents.

Both agents use the same [Ubuntu package sources](runner-setup.md#ubuntu-package-sources)
during installation. The Codex adapter inherits `locked_codex:LockedCodex`
from `tooling/` beside `protocol.tasks_root` in the pinned Scale checkout. The wrapper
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
whether a verdict reproduces from the patch alone, [replay the saved
patches](recovery.md#replay-saved-patches) with the original Harbor version,
tasks and verifier overrides.

On Harbor 0.27, the locked Codex wrapper applies a 49-minute container
deadline independently of the wave's Harbor timeout multiplier.

## Set concurrency

Model waves default to one trial at a time for Strata's single slot. For a
multi-slot endpoint such as Halogen on Evo x2, set `--concurrency` to a limit
that fits the available model slots and host resources.

```sh
python3 scripts/run_wave.py "runs/$RUN" --concurrency 3
```

Before starting a wave with pending jobs, the runner checks Harbor's Docker
egress capability. A failed check leaves the wave unstarted. Waves under the
same Linux account serialize preflight checks, image inspections and prefetches
through `~/.cache/agent-evals/docker-prepare.lock`. Harbor trials still run
concurrently. See [startup retries](recovery.md#automatic-startup-retries)
for failure handling after dispatch.

After an infrastructure error, a model wave with work left to dispatch
checks `/v1/models` at the original endpoint in `receipt.json`. It checks for
the recorded model ID when available. Each request has a five-second timeout.
After the first failure it retries with delays of 1, 2 and 4 seconds. If all
four checks fail, the runner stops dispatching, records the remaining active
trials in `attempts.jsonl` and exits with status 2 without writing
`results.json`. [Resume in a fresh directory](recovery.md#resume-a-stopped-wave).
Waves without a recorded endpoint skip this check.

### Configure replays per Ubuntu host

Use [the replay command](recovery.md#replay-saved-patches) to stage a wave,
merge recovery results and compare scores without calling the model.

Independent patch replays (`"agent": "recovery_agents:ExactReplayAgent"` in
`run.json`) check each pending command's `patch_path` before budgeting memory
or preparing images. A missing file stays unscored in the journal and scorecard
without launching Harbor. A zero-byte patch still runs the verifier.

Replays use the following defaults on GTi13, Evo x2 and other Ubuntu hosts.
Both configuration files are optional. Set machine defaults in
`/etc/agent-evals/replay.json`. The runner account can override individual
keys in `~/.config/agent-evals/replay.json` (or under `$XDG_CONFIG_HOME`).

```json
{
  "max_workers": 4,
  "reserve_mib": 4096,
  "wait_for_local_inference": true
}
```

By default a replay waits for active local model waves sharing the same
`runs/` directory. Both waves must use the updated runner. It checks the
endpoint in `receipt.json` because a container relay can use loopback even
for remote inference. Remote waves can overlap a replay. Set
`wait_for_local_inference` to `false` to allow local overlap too.

After the wait, the runner reads Linux `MemAvailable` once and subtracts
`reserve_mib` (a nonnegative integer). It fits the largest pending task
memory limits, including `--override-memory-mb`, up to `max_workers` (1–4).
With the defaults, one 8 GiB task and three 4 GiB tasks fit at 24 GiB
available. The runner uses one worker if memory information is missing or the
budget is too small. Omit `--concurrency` for automatic sizing or set a lower
ceiling. Python launchers should likewise omit `concurrency` in
`run_wave.run(...)` for automatic sizing. The count stays fixed. `wave.json`
records the settings, available MiB and worker count.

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

## Concurrency and wall throughput

`agent-evals metrics` reports one launch. It excludes reused trials and keeps
worker occupancy, slot occupancy, queue waits, and wall throughput on their
respective clocks. The default wall interval runs from the first trial dispatch
to the last trial completion, including gaps. Use `--clock harbor` to reproduce
comparisons measured inside Harbor's trial timestamps. Use `--workers` if a
historical launch did not record the configured worker count.

```bash
uv run --locked agent-evals metrics "runs/$RUN" --live
uv run --locked agent-evals aggregate-hard51 "$RUN" runs --baseline "$SERIAL" --wave-metrics
```

Live reports include open trials and native Strata admissions up to the latest
recorded event or sample. Benchmark token rates count completed trial
trajectories. Native Strata rates use completed server requests over the
observed wall interval, including traffic from other clients. Inspect capture
coverage before comparing the rates. A gap in the native event sequence makes
occupancy unavailable. Inference phase occupancy uses completed request
durations and ends before the first request still missing phase timings.

### Plot worker timelines

Pass one `--run` per wave, followed by its worker count, primary directory and
any retry directories. For example, with `C1` through `C4` set to run IDs and
retries for the last two waves, run

```bash
python3 scripts/hard51_charts/worker_timeline.py \
  --run 1 "runs/$C1" --run 2 "runs/$C2" \
  --run 3 "runs/$C3" "runs/$C3"-retry* \
  --run 4 "runs/$C4" "runs/$C4"-retry* \
  --label "HARD-51 / STRATA · QWEN4 HIGH · DFLASH2" --out build/worker-timeline.html
```

Both timeline scripts produce self-contained HTML with inline SVG. Open the
file offline or embed it in an iframe. The chart follows the browser's light
or dark theme and includes the article charts' `frame.js` for theme overrides
and automatic iframe height. Scroll horizontally on narrow screens.

Use a `.svg` output path for a standalone light SVG. Both formats use the
Python standard library. Add `--png` to either command for a light PNG
alongside the chart using PyGObject and GdkPixbuf's SVG loader.

Each wave starts at its first dispatch and shares the same time scale. Hover
over a segment to see the task, attempt, phase, offset and duration.
The worker legend runs from highest to lowest contrast in both themes,
starting with Inference, then Queue, Tools, Setup, Verification and Idle.
Each shade identifies a phase. Segment width shows elapsed time.

The journal omits thread IDs, so each dispatch takes the earliest free
worker slot. Orange underlines mark retries of the same task and trial.
Every attempt contributes time, including failed setup. Each percentage
uses the whole wave as its denominator. Gray gaps show idle time. Dates are UTC.

Setup combines environment setup, agent setup and runner overhead outside
Harbor's timed phases. Queue spans request submission to admission.
Inference spans admission through completion, including server overhead.
Tools covers the remaining agent time, including tool calls, client processing
and gaps between requests. Verify covers Harbor's verifier phase.

For a Strata wave, include all retry directories from the same server
instance. The chart deduplicates overlapping recordings and matches request
timings and token counts to each attempt's trajectory. One worker can queue
while another runs inference. A completed capture with missing events or
ambiguous request attribution raises an error.

If mini-swe-agent exits during a tool call, its console can show a final
step missing from the trajectory. The charts can attribute one extra native
request when all saved responses match and exactly one interrupted trial
matches the console step, last tool timestamp, execution window and cached
token count. All timings still come from Strata.

Without native telemetry, the chart estimates inference from response
timestamps and prefill plus decode durations. An asterisk marks these waves.
Queue time cannot be isolated and stays in Tools. Agent execution without
usable response timings appears as Unmeasured. The chart also uses this
color for attempts without phase data, including open attempts in a
`--live` snapshot. Dashes mark unavailable percentages.

### Plot LLM utilization

Use the same `--run` groups with `llm_timeline.py` for completed waves on a
single inference slot. For example, compare two runs and their retries.

```bash
python3 scripts/hard51_charts/llm_timeline.py \
  --run 3 "runs/$C3" "runs/$C3"-retry* \
  --run 4 "runs/$C4" "runs/$C4"-retry* \
  --label "HARD-51 / STRATA · QWEN4 HIGH · DFLASH2" --out build/llm-timeline.html
```

Omit retry globs for runs without retries. Each row shows the fraction of
each 30-second interval spent in prefill and decode. This excludes admission
overhead and queue waits. Higher utilization appears darker in light mode
and brighter in dark mode. The adjacent CSV records the actual duration of
each interval, including the final partial interval. Busy divides total prefill
and decode time by wall time from first dispatch to last completion. Idle is
the remaining wall time.
Tasks/h counts each task and trial pair with a verifier verdict once, including
failures. All attempts contribute elapsed time. The same trajectory estimate
applies to older waves without native logs. Add `--png` for PNG output.

### Compare inference slot occupancy and saturation

For completed runs with the same tasks and worker count, pass a label and
one run directory per row. Each row spans 0–100% of its own elapsed time.

```bash
python3 scripts/hard51_charts/slot_timeline.py \
  --run "GTi13 · Strata" "$STRATA_RUN_DIR" \
  --run "Evo-X2 · Halogen" "$HALOGEN_RUN_DIR" \
  --window 0.5% --out build/concurrency/c4-slot-timeline.html --png
```

The default `0.5%` window aligns 200 cells across runs of different lengths.
Use `--window 0.1%` for 1,000 cells or `--window 30` or `60` for fixed
seconds. The final partial window uses its actual duration.

By default, color shows occupancy, the fraction of available slot-seconds
used. The numbers below each row average the same measure over successive
10% intervals of elapsed time. Use `--metric saturation` for the fraction of
time all slots were occupied together. The CSV includes both measures.
Hover for elapsed time, the selected measure, mean occupied slots and
completed task count. The orange line splits the run when fewer tasks
remain than workers. The before and after summaries use that exact
completion time, even within a window.

Use native Strata captures or Halogen runs with paired admissions and
releases in `halogen-slot-events.jsonl` and request counts in `metrics.json`.
The Halogen completion journal alone cannot establish slot occupancy.

### Compare total output tokens per second

Use the same run directories and add a progress file to each `--run`.
For single-slot Strata, export the full progress journal on the inference
host for the run's time range. Keep the intermediate counts as well as the
completion lines. Halogen uses the server-wide `llamacpp:tokens_predicted_total`
counter from the run's metrics samples. Plain or gzipped JSON Lines work
for the Halogen samples.

```bash
journalctl --user -u strata.service --since "$START" --until "$END" \
  --no-pager -o json --output-fields=MESSAGE > strata-progress.jsonl
python3 scripts/hard51_charts/output_timeline.py \
  --run "GTi13 · Strata" "$STRATA_RUN_DIR" strata-progress.jsonl \
  --run "Evo-X2 · Halogen" "$HALOGEN_RUN_DIR" "$HALOGEN_RUN_DIR/halogen-samples.jsonl" \
  --out build/concurrency/c4-output.html --png
```

Each cell divides the change in cumulative output tokens across all slots
by wall seconds, including idle time. Counts at window boundaries use
linear interpolation. The script checks the totals against Strata's
telemetry snapshots and Halogen's trajectory totals. The default scale
sets each row's fastest 0.5% window to 100%. Use `--shared-peak` to compare
absolute rates on one scale. Changing to `--window 0.1%` also changes the
duration over which the peak is measured.

### Capture inference telemetry

Harbor saves agent trajectories. For native timings and host samples, run
`capture-engine` on the Linux inference host alongside the wave. This is opt-in.
The collector makes read-only requests and follows the engine's user journal
where available. It can run independently of the connection to the runner.

| Engine | Capture | Request timing in `metrics` |
| --- | --- | --- |
| Crucible | Identity, KV pool response, Prometheus, progress, turns and errors | Queue, restore, prefill, first token, decode and stalls |
| Gufo | Properties, Prometheus, HTTP and cache events | Queue, restore and first token |
| Basalt | JSON metrics with rolling request history | First token, deduplicated by server start and request ID |
| Halogen | Cache, Prometheus and completion journal | Estimated inference windows from matched completions |
| Strata | Existing `capture-strata` wrapper below | Native admissions and phase windows |

For Crucible, set `protocol.crucible_telemetry` to `true` in the wave's bench
config **before rendering** mini-swe-agent commands. Each trial sends an opaque
`X-Client-Request-Id` derived from its manifest seed. Pair the server request ID
with the systemd invocation ID across restarts. Glimmer reports its non-paged
cache budget through identity. Pool occupancy and evictions remain unavailable.
The client prompt duration includes waiting. Use native `prefill_s` for engine work.

On the inference host, use a new directory per wave. Set `ENGINE` to
`crucible`, `gufo`, `halogen` or `basalt` and `UNIT` to the serving user unit.
Omit `--unit` for Basalt. Set `HTTP_ROOT` to the local endpoint without `/v1`.

```bash
stats="stats-$RUN"
out="$HOME/.local/state/agent-evals/$RUN/telemetry"
systemd-run --user --unit="$stats" --property=KillMode=mixed --property=UMask=0077 \
  /usr/bin/python3 "$PWD/src/agent_evals/capture_engine.py" "$out" \
  --engine "$ENGINE" --unit "$UNIT" --endpoint "$HTTP_ROOT"
# Wait for the first sample before starting the wave.
until test -s "$out/$ENGINE-samples.jsonl"
do
  systemctl --user is-active --quiet "$stats" || exit 1
  sleep 1
done
head -1 "$out/$ENGINE-samples.jsonl"
# After the wave finishes, flush the final snapshots.
systemctl --user stop "$stats"
```

Copy the private `telemetry` directory into `runs/$RUN/` on the runner and run
`uv run --locked agent-evals metrics "runs/$RUN"`. Samples include Linux memory
pressure, available RAM, swap and available AMD GPU counters. Override
`--device /sys/class/drm/card1/device` for a different card. Sampling runs
every two seconds, or every 0.5 seconds for Halogen. Host samples cover all
work on the server. Keep raw snapshots and journals out of published studies.

Check `telemetry.metrics_errors` and request coverage before comparing runs.
Native latencies use unique matches within the agent execution window by token
counts, plus the trial header and decode duration on Crucible or prompt duration
on Basalt. Keep host clocks synchronized. Ambiguous and missing matches are
excluded. Unsupported durations are null. Halogen reports coverage under
`inference` and still needs a separate slot log for exact occupancy.

Capture Strata telemetry by wrapping the existing wave command. Run preparation
must already have created the run directory.

```bash
uv run --locked agent-evals capture-strata --endpoint "$STRATA_HTTP_ROOT" "runs/$RUN" -- \
  uv run --locked agent-evals run-wave "runs/$RUN" --concurrency 2
```

Strata admission events provide queue wait percentiles. Joining request
records to trial trajectories also provides p95 for requests after tool blocks
under 250 ms. The trajectory report includes token-weighted KV reuse.

For older runs, export the Halogen journal as JSON Lines and specify the tag used by
that run. For example, the Dec 9 run logged to `sg` and the Dec 6 run to
`halogen-flash`. Constrain the export to the wave to minimize unrelated entries.

```bash
journalctl --user -u halogen -t "$HALOGEN_LOG_TAG" --since "$START" --until "$END" \
  --no-pager -o json --grep '^serve_api: .* tok in ' > halogen.jsonl
uv run --locked agent-evals metrics "runs/$RUN" --halogen-journal halogen.jsonl
```

Halogen estimates prefill and decode windows from matched request completions.
Occupancy is available for completed waves with matching coverage. Historical
Halogen journals lack the timestamps needed for per-request queue waits.
`--wave-metrics` adds full-launch metrics for concrete run names in the
aggregate, even when its score comparison is restricted to a shared task set.

## Telegram trial alerts

`run-wave`, `retry-infra run` and `replay run` start a Telegram observer when a
chat ID and bot token are configured. Pass `--no-telegram` to skip it for one
run. Python calls to `run_wave.run()` and `retry_infra.run()` use the same
default. Pass `telegram=False` to opt out.
The runner checks only local settings. It never contacts Telegram at startup.

When the runner uses a frozen harness under `runs/`, the automatic observer
loads the enclosing checkout's `src/agent_evals` at startup. Workers keep
using the frozen code. Standalone copies without a checkout use their own
package. Restart just the observer to pick up edits during a run.

Put `{"chat_id": 123456789}` with your chat ID in
`~/.local/state/agent-evals/telegram/default.json`, or set
`TELEGRAM_SETTINGS` to another JSON file outside the checkout. Supply the
token through `TELEGRAM_BOT_TOKEN` or add a `telegram_config` path to the
settings. The referenced file supplies `channels.telegram.botToken`.
An absent default file skips alerts silently. Incomplete settings produce
a warning and the benchmark continues.

For runs with a systemd `unit` in `run.json`, follow the separate observer
with `journalctl --user -fu "${unit%.service}-tg"`. Other runs log to
`runs/$RUN/telegram.log`. The observer warns and retries network failures,
timeouts, rate limits and server errors with backoff from 5 to 60 seconds.
Other HTTP 4xx responses, including credential or permission failures,
stop the observer. The benchmark continues in either case.

To set line 2 for automatic alerts, pass `TELEGRAM_LABEL` when creating the
manifest. The suggested format is `benchmark · model and effort · inference machine · round`.
Use any wording or omit fields. The throughput line already shows the worker
count. This example labels the first of three separate runs on GTi13.

```bash
make manifest RUN="$RUN" BENCH_CONFIG="$BENCH" MODEL_CONFIG="$MODEL" TRIALS=1 \
  TELEGRAM_LABEL='DeepSWE-mini · Qwen4 UD3.5 high · GTi13 · 1/3'
```

The equivalent `build-manifest --telegram-label` option saves the same free text
as `telegram_label` in `run.json`. The round is display text only. It does not
schedule runs or change the trial count. Without a saved label, the observer
generates one from the run metadata. `notify-telegram --label` overrides either
label for that invocation.

A local preview shows the latest trial alert or completed replay summary
and needs no credentials.

```bash
uv run --locked agent-evals notify-telegram "runs/$RUN" --preview
```

The bold headline shows the latest verdict, completed attempts, running counts
and pass percentage. The summary identifies the run and task, wall time,
engine, worker count (`C3` means three workers), active decode speed and
queue share of trial wall time when available. Expand the quote for the
following details. Fields without supporting telemetry are omitted.

- Engine version, slots, workers, agent and verification times, generated tokens
  and timed requests. Decode speed uses active decode time. Effective speed
  uses the whole trial, including tools, queuing and verification.
- Prefill and queue times, peak input relative to the context window, cache
  reuse across input tokens, compactions and accepted draft token percentage.
  Gufo and Halogen report their prompt clock as `Prompt`. Crucible needs
  matched native prefill times because its prompt clock includes queue time.
- New and regression tests passed when the verifier reports counts.
- Elapsed time since the first dispatch, active and remaining attempts, and
  estimated finish time in local time. Live alerts estimate each remaining
  task's output from the median measured output of completed agents in sibling
  runs with matching dataset revision, model, effort and agent. Engines and
  slot counts can differ. Tasks without history use the median of those task
  medians. Verifier failures count toward the estimate when the agent finished.
  Interrupted agents, reused trials and replays are excluded.
  The observer estimates each worker's speed from the median of completed
  trials' output tokens per wall second in this run, including queue, tool
  and verification time. It multiplies that rate by the smaller of the worker
  count and the number of remaining trials. Live endpoint counters estimate
  output already generated for active trials, assuming a dedicated endpoint.
  If any finished trial has unknown output, the observer credits no output
  to active trials. The ETA requires some matching history, a measured trial
  speed and usable endpoint counters.
- Endpoint output tokens per second across all clients since the baseline
  capture, averaged over run time. Single-slot engines with cumulative
  prompt and decode clocks also show estimated busy time. This measures
  inference time, distinct from GPU utilization.

For the newest live alert, the observer reads `/metrics` once with a two-second
timeout if a baseline exists. A failed lookup leaves the alert usable.
The plain-text preview separates the details with a blank line, shows progress
as of the last recorded completion and uses only saved endpoint snapshots.

If an attempt is unscored but Harbor saved a binary
verifier reward, Telegram shows the pass or fail and includes it in the
running total. Without a usable verdict it shows `infra`.
This display rule leaves benchmark scores and review requirements unchanged.

When local Strata, Crucible or Gufo telemetry uniquely
matches every recorded request for the trial, alerts show total queue time,
its share of wall time and p95.

When workers outnumber slots and complete native timings are missing,
Basalt (including Basalt-Ada) and Strata mark
both the queue share and the detailed queue line with `(est.)`. The estimate subtracts
prefill and decode time from the interval between the last tool result and
the next reply. It includes client and network overhead and skips the first
request and intervals with missing or inconsistent timings.

For independent verification, run one source set at a time in separate run
directories. A wave with `"agent": "recovery_agents:ExactReplayAgent"` in
`run.json` sends one comparison when the last manifest task finishes.
The in-run column uses `source_reward` from `inputs.json` and falls back to
the source trial's saved verifier reward. The replay column uses accepted
replay verdicts. Expand the comparison to see pass → fail and fail → pass tasks.
Tasks missing either verdict appear separately and never count as flips.

After fixing credentials, restart delivery with the same settings file and
checkpoint. Stop any existing observer first.

```bash
uv run --locked agent-evals notify-telegram "runs/$RUN" \
  --settings "${TELEGRAM_SETTINGS:-$HOME/.local/state/agent-evals/telegram/default.json}"
```

The notifier watches `attempts.jsonl`. It saves the byte offset in
`runs/$RUN/telegram-progress.json` after Telegram acknowledges each alert.
Pass `--state` to resume from a different checkpoint. Without a checkpoint
the notifier starts from the first attempt.

For older frozen harnesses that still launch their own notifier, the following
one-time setup from the repository root directs `hard51-*-tg.service` units
to this checkout. systemd expands `%j` to the last dash-separated component,
so only the `tg` suffix has an environment override.

```bash
mkdir -p ~/.config/{agent-evals/observers,systemd/user/hard51-.service.d}
printf 'PYTHONPATH=%s/src\nPYTHONSAFEPATH=1\n' "$PWD" > ~/.config/agent-evals/observers/tg.env
printf '[Service]\nEnvironmentFile=-%%h/.config/agent-evals/observers/%%j.env\n' \
  > ~/.config/systemd/user/hard51-.service.d/telegram.conf
systemctl --user daemon-reload
```

A `unit` in `run.json`, or an explicit `--unit`, lets the notifier report an
early runner exit. An `invocation_id` in the settings pins that launch of the
unit. The automatic foreground observer follows its parent process. A manual
observer without a unit finishes when `results.json` appears.

## Develop locally

`src/agent_evals/` contains the package and CLI commands. The original
`benchlib/` imports and `scripts/*.py` entry points work from the checkout.
When copying a harness for a detached run, include `src/` with `scripts/` and
`benchlib/`.

`make test` runs the offline `unittest` suite with bundled fixtures and
`make pytest` uses the locked development dependencies. The built package
runs as `agent-evals` or `python -m agent_evals` outside the checkout.
Pass run directories and configs as command arguments. Recovery defaults to
`configs/` in the working directory and also accepts `--model-config` and
`--bench-config`.
