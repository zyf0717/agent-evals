# Runner setup

Use Python 3.12 or newer, Docker Engine, and Docker Compose on the runner host.
Install HARD-51's Harbor in its own environment. [DeepSWE-mini](deepswe-mini.md)
uses a separate installation. Existing `uv tool` installs can stay on `PATH`.

```sh
runtime="$HOME/.local/share/agent-evals/harbor-0.27.0"
uv venv --python 3.14 "$runtime"
uv pip install --python "$runtime/bin/python" 'harbor==0.27.0'
```

The renderer selects `~/.local/share/agent-evals/harbor-<version>/bin/harbor`
from `protocol.harness_version`. For another location, set `protocol.harbor_bin`
to the absolute path to that version's `harbor` executable. The wave checks
the installed version before starting trials.

Copy the model and benchmark templates into the ignored `configs/local/`
directory before editing them.

1. Check out `scaleapi/SWE-bench_Pro-os` at `protocol.official_repo_sha`. Point
   `protocol.tasks_root` at `v2/tasks` in that checkout. Both settings are in
   the [benchmark config](../configs/swe-bench-pro-v2.json).
2. Set `protocol.env_file` to an env file with `MSWEA_API_KEY` for the endpoint.
   For a keyless endpoint, use a distinctive placeholder such as
   `MSWEA_API_KEY=agent-evals-keyless-7c2e91a4` in `runs/mini-swe.env`.
   Harbor redacts every occurrence of the key in saved artifacts. Common
   words such as `dummy` can corrupt patch context and prevent replay.
3. Use the [offline agent bundle](#offline-mini-swe-agent) or put
   `litellm==1.108.18` in `~/pins/litellm.txt` and point
   `protocol.uv_constraint.host_path` at it. Harbor mounts that file into each
   trial to pin mini-swe-agent's LiteLLM install.
4. Set the model config's `base_url` to the endpoint. For a direct connection,
   set `protocol.allow_agent_host` to that endpoint's IP. If the Docker bridge
   cannot reach it, configure a Unix-socket relay and verify it with a pilot.

Use your host's config paths when following the [quick start](../README.md#quick-start).
The commands that use each config are listed under [run options](running.md#select-tasks-and-configs).

## Ubuntu package sources

Some task images point to `us-west-2.ec2.archive.ubuntu.com`, which can time
out during setup outside AWS US West. Before installing mini-swe-agent or
Codex, the runner replaces that host with `archive.ubuntu.com` in the trial
container's APT sources. Other mirrors, the host's APT configuration and
the original Docker image stay unchanged. No Harbor patch is needed for this.

## Offline mini-swe-agent

Build once on a Linux x86-64 Docker host with internet access, `curl` and
`unzip`. The builder needs a new output path. It installs standalone CPython
3.12.16, mini-swe-agent 2.4.6 and LiteLLM 1.108.18 for both glibc and Alpine
Linux (musl). Both runtimes use the same [locked package versions](../configs/mini-swe-agent-linux-x86_64.txt)
with separate hashes for platform-specific wheels.

Set `LOCAL_TASK_IMAGE` to an already pulled task image. The check runs the
same setup script as Harbor and imports the agent dependencies with Docker
networking disabled. It does not contact the model or run the verifier.

```sh
bundle="$HOME/.local/share/agent-evals/mini-swe-2.4.6-linux-x86_64"
scripts/build_mini_swe_bundle.sh "$bundle"
scripts/check_mini_swe_bundle.sh "$bundle" "$LOCAL_TASK_IMAGE"
```

Use the same directory for every worker count. In the benchmark config for
`make render`, add the absolute path to the existing `protocol` object.

```json
"mini_swe_bundle": "/home/yifei/.local/share/agent-evals/mini-swe-2.4.6-linux-x86_64"
```

The bundle takes precedence over `uv_constraint` for mini-swe-agent. Harbor
mounts it read-only at `/opt/mini-swe` and uses `skip_install=true`. Setup
checks the agent version and the rendered SHA-256 of `requirements.txt`,
then links only the agent CLI into `~/.local/bin`. LiteLLM uses its local
cost map. A missing or incompatible bundle fails without an online fallback.
Omit the field for Harbor's usual installation. Codex ignores it.

Use a new run ID for each wave and record the bundle lock digest when
reporting results. Skipping installation also skips Harbor's system package
installs, so tools such as `curl` may differ from online runs. Task image
pulls, the model relay and verification are separate from agent setup.

## Local Docker runner on GTi13

The GTi13 setup also uses `socat`. The machine-specific bench config in
`runs/local-qwen4-runner/` sets `protocol.extra_docker_compose` to a relay
overlay. It mounts a temporary host Unix socket into a Python relay in
Harbor's sandbox network namespace. The agent uses loopback for inference under
Harbor's agent-phase egress policy. The receipt queries Strata from the host.

Prepare a one-trial pilot using the machine-specific files.

```sh
RUN="local-qwen4-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "runs/$RUN"
python3 -c 'import json; print(json.load(open("tasks/hard51.json"))[0])' > "runs/$RUN/task.txt"
make receipt RUN="$RUN" MODEL_CONFIG=configs/local/qwen4-35b-a3b-high.json
make manifest RUN="$RUN" MODEL_CONFIG=configs/local/qwen4-35b-a3b-high.json \
  T_TASKS="runs/$RUN/task.txt" TRIALS=1
make render RUN="$RUN" MODEL_CONFIG=runs/local-qwen4-runner/model.json \
  BENCH_CONFIG=runs/local-qwen4-runner/bench.json
cat "runs/$RUN/run_commands.sh"
```

After reviewing the generated command, launch with the relay.

```bash
printf 'exec python3 scripts/run_wave.py %q\n' "runs/$RUN" > "runs/$RUN/wave.sh"
runs/local-qwen4-runner/run-with-model.sh "runs/$RUN/wave.sh"
```

## Docker task images

In serial mode the wave prefetches one upcoming image while the current trial
runs. It skips images needed only by reused trials and images already in
Docker. Prefetch makes up to three source pull attempts within 30 minutes.
Harbor can pull an image on demand if prefetch fails. The wave records each
trial before image cleanup, including on Harbor failure. If a running or stopped
container blocks image removal, the runner logs a warning and continues
without forcing removal. Other image removal errors stop new trials
while the runner records any already in progress.

### GTi13 task image registry

The `agent-evals-registry` container listens at `127.0.0.1:5000` on GTi13.
Compressed image data, the digest inventory, and the seeding log live under
`~/.local/share/agent-evals/registry/`.

```sh
docker ps --filter name=agent-evals-registry
curl -fsS http://127.0.0.1:5000/v2/_catalog
systemctl --user status agent-evals-registry-seed.service
```

Add `--image-registry 127.0.0.1:5000` to the `scripts/run_wave.py` invocation
in `wave.sh` to use the cache. The runner pulls and unpacks each image as
needed, tags it with the original task image name, and removes that tag after
its last trial. The registry retains the compressed layers. Missing cache
entries fall back to the source registry.

To resume seeding, run
`bash scripts/seed_image_registry.sh ~/.local/share/agent-evals/registry/hard51-images.tsv`.
The seeder skips tags that already match their pinned manifest digests.

## Task-specific memory

The runner gives Element task `66d0b318` 8192 MiB by default. The task hit its
upstream 4096 MiB limit and passed the November recovery at 8192 MiB.
The generated commands record the override. To set another limit, map the
full task ID to a positive integer in `protocol.task_memory_mb`.

## Harbor 0.27 model response timeout

Apply the sidecar patch when model requests go through GOST. It raises the
upstream response-header timeout from 15 seconds to 3600 seconds, matching
the mini-swe-agent request timeout.

```sh
harbor_python="$(dirname "$(readlink -f "$(command -v harbor)")")/python"
sidecar_dir=$("$harbor_python" -c 'from harbor.environments.docker import EGRESS_CONTROL_SIDECAR_CONTEXT_PATH; print(EGRESS_CONTROL_SIDECAR_CONTEXT_PATH)')
patch --forward -d "$sidecar_dir" -p0 < patches/harbor-0.27-egress-read-timeout.patch
```

Harbor builds the patched sidecar under a new context-derived image tag on the
next trial. Confirm that a trial receives a model response taking over 15
seconds before starting the full benchmark.
