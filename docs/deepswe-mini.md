# DeepSWE-mini

[LocalLLaMA's selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini)
contains [16 task IDs](../tasks/deepswe-mini.json) from
[DeepSWE v1.1](https://github.com/datacurve-ai/deep-swe). Report these as
independent **DeepSWE-mini** results. The subset was selected to approximate
model rankings. Its pass rate is specific to these 16 tasks.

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

Use Harbor 0.27.0 and Docker with mini-swe-agent 2.4.6. This local setup
uses Harbor's native separate verifier. Upstream uses Pier. The locked
Codex adapter depends on Scale's tooling and is unavailable here.

To check grading without a model, run the reference solution and empty
submission. Expect binary `reward` values of 1 and 0 respectively. These
commands may download Docker images.

```sh
task=build/deep-swe/tasks/aiomonitor-task-snapshots-diff
harbor run -p "$task" -e docker -a oracle -n 1 --jobs-dir build/mini-controls/oracle
harbor run -p "$task" -e docker -a nop -n 1 --jobs-dir build/mini-controls/nop
```

## Cache for offline use

On GTi13, keep the [local registry](runner-setup.md#gti13-task-image-registry)
running. Seed it while online using the [16 image digests](../tasks/deepswe-mini-images.tsv).
The seeder skips matching digests. Confirm `16/16 images cached` before disconnecting.

```sh
bash scripts/seed_image_registry.sh tasks/deepswe-mini-images.tsv
```

Set `protocol.mini_swe_bundle` in the local config to the absolute path of the
[offline agent bundle](runner-setup.md#offline-mini-swe-agent). Run the controls
above while online to cache Harbor's network sidecar and kernel probe. Keep
the pinned checkout. Each verifier builds from its task image and local
`tests/` files. The runner removes task image tags after their last trial,
so use the local registry on every wave. A cache miss falls back to the
upstream registry.

## Prepare a wave

Copy the template to `configs/local/deepswe-mini.json` and follow
[runner setup](runner-setup.md) steps 2–4. Use the DeepSWE checkout above
in place of the Scale checkout. Each `task.toml` supplies the Docker image
and a three-hour agent timeout. The default multiplier is 1.0.

```sh
RUN="deepswe-mini-$(date -u +%Y%m%dT%H%M%SZ)"
BENCH=configs/local/deepswe-mini.json
make manifest RUN="$RUN" BENCH_CONFIG="$BENCH"
```

Manifest generation is offline. The default is three attempts per task
(48 trials). Add `TRIALS=1` for a single pass. To pilot fewer tasks, pass
`T_TASKS` with a file listing the selected IDs and label the run as a pilot.

Once the endpoint is ready, capture its settings and review the commands.
Use the same `MODEL_CONFIG` for all three Make targets.

```sh
make receipt RUN="$RUN" &&
  make render RUN="$RUN" BENCH_CONFIG="$BENCH" &&
  cat "runs/$RUN/run_commands.sh"
```

Only launch the reviewed wave when ready for inference. For an offline
wave on GTi13, the configured model endpoint must still be reachable.

```sh
HARBOR_TELEMETRY=0 LITELLM_LOCAL_MODEL_COST_MAP=True \
  python3 scripts/run_wave.py "runs/$RUN" --image-registry 127.0.0.1:5000 --no-telegram
make collect RUN="$RUN"
```

## Interpret results

The task's collect hook extracts the diff from the base commit to `HEAD`.
The separate verifier grades this **committed patch** in a fresh container.
Harbor saves it at `artifacts/logs/artifacts/model.patch` in the trial.
The runner's `agent/model.patch` also includes uncommitted edits and is
useful for debugging. Scale's patch replay and HARD-51 publication tools
are specific to that benchmark.

Use `summary.resolved_rate_scored` in `results.json` for the pass rate.
Only the binary `reward` determines success. Each trial's `verifier_metrics`
retains the fail-to-pass and pass-to-pass counts, fractions and partial
score when available. Report unscored attempts separately.
