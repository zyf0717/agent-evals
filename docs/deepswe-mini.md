# DeepSWE-mini

[LocalLLaMA's selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini)
contains [16 task IDs](../tasks/deepswe-mini.json) from
[DeepSWE v1.1](https://github.com/datacurve-ai/deep-swe). Report these as
independent **DeepSWE-mini** results. The subset was selected to approximate
model rankings. Its pass rate is specific to these 16 tasks.

## Published comparisons

The [December 26 snapshot](../benchmarks/deepswe-mini/leaderboard-2026-12-26.json)
contains 92 configurations with a scored outcome on every task. Five more
are in `incomplete`, each missing one task. The `sources` object links to
the original results and records how each was scored.

The [leaderboard](https://yifei.sg/agent-evals/cumulative.html?benchmark=deepswe-mini#leaderboard)
defaults to local runs. Select all mini-swe-agent results or all agents to
include complete external configurations. Each source retains its own
agent, budget and verifier setup.

`score_percent` gives each task equal weight, following LocalLLaMA.
For [local studies](../benchmarks/deepswe-mini/), first exclude any run
without a scored trial on each of the 16 tasks after recovery. Within each
task, pool passes and scored attempts across the remaining runs. Average
those 16 rates and multiply by 100. A missing attempt carries no weight.
Two incomplete runs cannot make one eligible run.

[LocalLLaMA’s scoring script](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/blob/6d8b53d0f6fb988e77a8aaebfd91e3f388232845/build16.py)
uses Datacurve’s `included_in_score` and `passed` fields. Across the 16 tasks
in the [December snapshot’s trial source](https://deepswe.datacurve.ai/artifacts/v1.1/trials.json),
22 agent timeouts failed and one passed. Provider and verifier timeouts were
excluded. Our local collector leaves agent timeouts unscored by default.

The [27 December Basalt study](../benchmarks/deepswe-mini/studies/2026-12-27-mistral-5-nano-basalt-xhigh-v3/)
includes one explicit scoring decision. We stopped DynamoDB after 197 minutes
as the only worker on the endpoint. The agent had made no commit. The raw
scorecard leaves this trial unscored and the study counts it as a failure
without a verifier grade. Its 957 completed assistant responses contribute
549,950 output tokens and their timings to the study. The final request was still in flight
at cutoff and is excluded. Other infrastructure errors remain unscored.

On 28 December, we counted Koota as a model failure in the first two
[Qwen4 high runs](../benchmarks/deepswe-mini/studies/2026-12-28-qwen4-basalt-ada-high/)
and the [third xhigh run](../benchmarks/deepswe-mini/studies/2026-12-28-qwen4-basalt-ada-xhigh-r3/)
on Basalt-Ada. We counted the same failure in all three
[Gufo xhigh runs](../benchmarks/deepswe-mini/studies/2026-12-29-qwen4-gufo-xhigh/)
on 29–30 December. On 30 December it also affected the first
[Gufo high run](../benchmarks/deepswe-mini/studies/2026-12-30-qwen4-gufo-high/)
and the [third Basalt xhigh run](../benchmarks/deepswe-mini/studies/2026-12-30-qwen4-basalt-xhigh-r3/).
Each committed patch assigned a separate trait ID to each aspect.
In Koota’s `Added` tests, that choice exposed a pre-existing loop at mask
`2^30`. The signed shift reaches zero and never advances. We reproduced
each hang in isolation. Diagnostic changes contributed no grade or test counts.

In the [29 December Basalt run](../benchmarks/deepswe-mini/studies/2026-12-29-mistral-5-nano-basalt-xhigh-r3/),
we stopped the DynamoDB agent after 180 minutes of exclusive access.
The separate verifier graded the empty committed patch and returned zero.
The raw scorecard left the agent exit unscored. The study records the
verifier’s grade as a reviewed failure (`recovery=review`).

In the [second Qwen4 NVFP4 high run on 30 December](../benchmarks/deepswe-mini/studies/2026-12-30-qwen4-nvfp4-basalt-ada-high/),
the Prometheus agent issued a kill command whose process filter matched
its own command line. It exited with status 137 before committing. The
verifier graded the empty committed patch zero. We retained that grade
after checking all 97 test outcomes and marked the trial `recovery=review`.

`pooled_score_percent` weights each scored attempt equally, like
`100 * summary.resolved_rate_scored`. These can differ when the number of
scored attempts varies by task. The count arrays follow `task_ids` order.

On 30–31 December, three Flash-Next patches also triggered the Koota loop.
In [Basalt runs 1 and 2](../benchmarks/deepswe-mini/studies/2026-12-30-qwen3.8-flash-next-basalt-xhigh/)
the verifier hung in the `Added` test for an entity that already had all
constituents. In [Crucible run 1](../benchmarks/deepswe-mini/studies/2026-12-31-qwen3.8-flash-next-crucible-xhigh/)
it hung in the `Changed` test for a change to any constituent. We reproduced
each hang with the committed patch and counted it as a model failure without
a verifier grade. A diagnostic guard confirmed the same zero bit at mask
`2^30`. We excluded the diagnostic test results.

In Crucible run 1, the Textual agent exited with status 143 after issuing
`pkill -f` for the example it had launched. The agent left uncommitted edits.
The separate verifier graded the empty committed patch zero. All 23 new tests
failed and all 57 baseline tests passed. We retained this grade as
`recovery=review` and preserved the original unscored result.

## Prepare without inference

Run from the repo root. The [benchmark config](../configs/deepswe-mini.json)
pins the selection and the upstream task tree separately. Clone the task
tree once on the runner. The checkout under `build/` stays out of Git.

```sh
git clone https://github.com/datacurve-ai/deep-swe.git build/deep-swe
git -C build/deep-swe checkout --detach 0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea
```

The checked-in IDs are sufficient. To verify them against Hugging Face,
run `python3 scripts/fetch_tasks.py --deepswe-mini --out-dir build` and
`cmp tasks/deepswe-mini.json build/deepswe-mini.json`.

Use Docker and install Harbor 0.31.0 separately from HARD-51's Harbor
0.27.0. The renderer selects the executable below from `protocol.harness_version`. This setup uses Harbor's native separate verifier.
Upstream uses Pier. The locked Codex adapter depends on Scale's tooling.

```sh
runtime="$HOME/.local/share/agent-evals/harbor-0.31.0"
uv venv --python 3.14 "$runtime"
uv pip install --python "$runtime/bin/python" 'harbor==0.31.0' 'litellm==1.115.1'
```

To check grading without a model, run the reference solution and empty
submission. Expect binary `reward` values of 1 and 0 respectively. These
commands may download Docker images.

```sh
task=build/deep-swe/tasks/aiomonitor-task-snapshots-diff
"$runtime/bin/harbor" run -p "$task" -e docker -a oracle -n 1 --jobs-dir build/mini-controls/oracle
"$runtime/bin/harbor" run -p "$task" -e docker -a nop -n 1 --jobs-dir build/mini-controls/nop
```

## Cache for offline use

On GTi13, keep the [local registry](runner-setup.md#gti13-task-image-registry)
running. Seed it while online using the [16 image digests](../tasks/deepswe-mini-images.tsv).
The seeder skips matching digests. Confirm `16/16 images cached` before disconnecting.

```sh
bash scripts/seed_image_registry.sh tasks/deepswe-mini-images.tsv
```

Build the [offline agent bundle](runner-setup.md#offline-mini-swe-agent) once
with the [DeepSWE lock](../configs/deepswe-mini-linux-x86_64.txt). It pins
mini-swe-agent 3.1.0 and LiteLLM 1.115.1 for CPython 3.12 on glibc and musl.

```sh
bundle="$HOME/.local/share/agent-evals/mini-swe-3.1.0-linux-x86_64"
scripts/build_mini_swe_bundle.sh "$bundle" configs/deepswe-mini-linux-x86_64.txt
```

Set `protocol.mini_swe_bundle` to the absolute path of this bundle in the
local config. It takes precedence over the template's online constraints.
Run the controls above while online to cache Harbor's network sidecar and
kernel probe. Keep the pinned checkout. Each verifier builds from its task
image and local `tests/` files. The runner removes task image tags after their last trial,
so use the local registry on every wave. A cache miss falls back to the
upstream registry.

## Prepare a wave

Copy `configs/deepswe-mini.json` to `configs/local/deepswe-mini.json` on a
new runner. Configure the [agent key and endpoint](runner-setup.md) and
the bundle above. For local inference, set `agent_timeout_multiplier` to
`2.0`. Concurrent workers share inference capacity, so the local budget
allows six hours per task, twice the upstream budget. Agent execution
finished within three hours on 433 of the 441 verifier-graded trials in
the first 28 runs. All eight longer trials used Mistral 5 Nano, six on
Gufo and two on Basalt. Six passed and two failed. All eight count toward
the published score.
The wave runner allows seven hours for the entire trial, including setup
and verification. The verifier retains its 30-minute limit.

Mini-swe-agent 3 needs the served context window for local models. The
renderer reads `health.context` or `health.max_context` from the receipt.
Set a positive integer `context_window` in the model config to override
this or supply a missing value.

The following example uses the [GTi13 Qwen relay](runner-setup.md#local-docker-runner-on-gti13).
Set `protocol.allow_agent_host` to `127.0.0.1` and `protocol.extra_docker_compose`
to the absolute path of `runs/local-qwen4-runner/model-compose.json`.
Capture the host endpoint in the receipt and render with the matching
loopback model config. Both must use the same model and sampling settings.

```sh
RUN="deepswe-mini-$(date -u +%Y%m%dT%H%M%SZ)"
BENCH=configs/local/deepswe-mini.json
MODEL=configs/local/qwen4-35b-a3b-high.json
make manifest RUN="$RUN" BENCH_CONFIG="$BENCH" MODEL_CONFIG="$MODEL" TRIALS=1
make receipt RUN="$RUN" MODEL_CONFIG="$MODEL" &&
  make render RUN="$RUN" BENCH_CONFIG="$BENCH" MODEL_CONFIG=runs/local-qwen4-runner/model.json &&
  cat "runs/$RUN/run_commands.sh"
```

Manifest generation is offline. Omit `TRIALS=1` for the default three
attempts per task (48 trials). For a pilot, pass `T_TASKS` with a file
listing the selected IDs and label the run as a pilot. To customize
[Telegram alerts](running.md#telegram-trial-alerts), add
`TELEGRAM_LABEL='DeepSWE-mini · Qwen4 UD3.5 high · GTi13 · 1/3'` to `make manifest`.

After review, launch with the relay. The endpoint must remain reachable.
[Telegram alerts](running.md#telegram-trial-alerts) start automatically
when configured, just as for HARD-51. Each completed trial triggers an
alert with the running score. Pass `--no-telegram` to skip alerts for one run.

```sh
printf 'exec python3 scripts/run_wave.py "runs/%s" --image-registry 127.0.0.1:5000\n' "$RUN" > "runs/$RUN/wave.sh"
HARBOR_TELEMETRY=0 LITELLM_LOCAL_MODEL_COST_MAP=True \
  runs/local-qwen4-runner/run-with-model.sh "runs/$RUN/wave.sh"
make collect RUN="$RUN"
```

For a direct connection, omit the Compose overlay, allow the endpoint IP,
render with `MODEL_CONFIG="$MODEL"` and run `bash "runs/$RUN/wave.sh"`
with the same environment variables.

## Interpret results

The task's collect hook extracts the diff from the base commit to `HEAD`.
The separate verifier grades this **committed patch** in a fresh container.
Harbor saves it at `artifacts/logs/artifacts/model.patch` in the trial.
The runner's `agent/model.patch` also includes uncommitted edits and is
useful for debugging. The [study exporter](publication.md) checks the separate verifier’s grade,
test counts and collection status and records the committed patch hash.
The Scale patch replay workflow applies only to HARD-51.

The raw scorecard’s `summary.resolved_rate_scored` is the pooled trial rate.
Public summaries keep it as `pass_rate_scored` and add `task_pass_rate`
for the equal-task score. Both fields are fractions from zero to one.
Only the binary `reward` determines success. Each trial's `verifier_metrics`
retains the fail-to-pass and pass-to-pass counts, fractions and partial
score when available. Report unscored attempts separately.
