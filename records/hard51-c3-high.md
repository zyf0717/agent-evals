# Detached HARD-51 plan for Qwen4 high on GTi13

Run one fresh pass in manifest order with three Harbor workers sharing one
Strata 0.1.77 slot. Keep Qwen4-35B-A3B UD-IQ4_XS at revision `3260a77`,
suffix lookup and DFlash2, the C2 task limits, and the pinned Docker relay.
Use Harbor 0.27.0, mini-swe-agent 2.4.6 and LiteLLM 1.108.18.

The [C2 high baseline](../benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-12-qwen4-35b-a3b-strata/)
passed 36/51 in 20,463.9 seconds, or 6.33 passes/hour. It recorded 8.97
trials/hour, 55.17% slot occupancy and 8.02 s p95 queue wait. A FIFO replay
of its 2,828 requests estimates 4.44 hours at C3 with unchanged service
times and tool gaps. Budget about five hours, plus time for contention.

The C2 trajectories attest only `reasoning_effort=high`. The updated harness
sends all eight requested settings. Treat the historical comparison as
descriptive. For a worker-count comparison, repeat C2 with this same snapshot.

## Prepare without launching

From the repository root in Bash, check the [runner setup](../docs/runner-setup.md)
and confirm that the pinned task tree is clean, the registry is available,
and the user manager has lingering enabled. Avoid competing inference traffic.

```bash
set -euo pipefail
base=hard51-qwen4-high-strata-0177-dflash2-c2-20261212T004534Z
run=hard51-qwen4-high-strata-0177-dflash2-c3-$(date -u +%Y%m%dT%H%M%SZ)
dir="$PWD/runs/$run"
mkdir "$dir"
mkdir -p "$dir/harness"/{scripts,src/agent_evals,benchlib}
cp scripts/*.py "$dir/harness/scripts/"
cp src/agent_evals/*.py "$dir/harness/src/agent_evals/"
cp benchlib/*.py "$dir/harness/benchlib/"
cp "runs/$base"/{bench.json,model.json,endpoint-model.json,model-compose.json,run-with-model.sh} "$dir/"
sed -i "s|$base|$run|g" "$dir/bench.json" "$dir/model-compose.json"
git rev-parse HEAD > "$dir/base-commit"
(cd "$dir/harness" && sha256sum scripts/*.py src/agent_evals/*.py benchlib/*.py) > "$dir/harness.sha256"
export PYTHONPATH="$dir/harness/src"
python3 -m agent_evals receipt --config "$dir/endpoint-model.json" --out "$dir/receipt.json"
python3 -m agent_evals build-manifest --run-id "$run" --trials 1 --tasks tasks/hard51.json \
  --model-config "$dir/model.json" --bench-config "$dir/bench.json"
python3 -m agent_evals render-commands --manifest "$dir/manifest.jsonl" --receipt "$dir/receipt.json" \
  --model-config "$dir/model.json" --bench-config "$dir/bench.json" --out "$dir/run_commands.sh"
printf 'exec /usr/bin/python3 -B -m agent_evals run-wave %q --concurrency 3 --image-registry 127.0.0.1:5000\n' \
  "$dir" > "$dir/wave.sh"
```

Review the 51 commands, including the relay mount, high effort, sampling
options and 8 GiB Element override. Verify that the command paths point
into this snapshot and the receipt resolves `qwen4-35b-a3b-ud-iq4_xs` with
sampling fingerprint `cce2b34d24602782`. Compare `/metrics` engine settings
against the baseline's `run.json` and check `/v1/telemetry` for one idle
slot and an empty queue immediately before dispatch. The Strata health
response omits the engine version.

## Launch and monitor

Only the following step starts the wave. Run it once in the same shell.

```bash
endpoint=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["base_url"].removesuffix("/v1"))' "$dir/receipt.json")
engine_log="$HOME/.local/share/strata/Strata-data/model-revisions/3260a77/engine.log"
systemd-run --user --unit="$run" --working-directory="$dir/harness" \
  --setenv="PATH=$PATH" --setenv="PYTHONPATH=$PYTHONPATH" \
  /usr/bin/python3 -B -m agent_evals capture-strata --endpoint "$endpoint" \
  --engine-log "$engine_log" "$dir" -- bash "$dir/run-with-model.sh" "$dir/wave.sh"
```

Check `systemctl --user status "$run"`, `$dir/runner.log` and
`python3 -m agent_evals metrics "$dir" --live`. Inspect the first completed
trials for sampling mismatches, event gaps, queue waits and infrastructure
errors. Monitor swap activity and memory pressure on the host. Preserve
partial artifacts and follow [recovery](../docs/recovery.md) after interruption.

After completion, require 51 scored tasks for a full comparison. Check
telemetry coverage and all eight client settings, then compare passes/hour,
paired wins and losses, p95 queue wait, slot occupancy and KV reuse.

```bash
python3 -m agent_evals aggregate-hard51 "$run" runs --baseline "$base" --wave-metrics > "$dir/comparison.json"
```
