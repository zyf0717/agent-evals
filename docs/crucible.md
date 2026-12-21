# Mistral 5 Nano on EVO-X2

This HARD-51 setup runs [Crucible v0.51.4](https://github.com/jaedync/crucible-strix-halo/releases/tag/v0.51.4)
on Strix Halo. Four workers use the [high-effort model config](../configs/crucible-mistral-5-nano.json).
The [user service](../configs/crucible.service) reads
`~/.config/crucible/.env` at each start.

| Setting | EVO-X2 value |
| --- | --- |
| Server streams | 8 sharing a dynamic KV pool |
| Context per request | 524,288 tokens including output |
| Default output budget | 32,768 tokens |
| Host memory reserve | 32 GiB |
| Conversation cache | 4 GiB |
| Persistent SSD cache | 64 GiB, 300 GiB daily write cap, 73 °C thermal limit |
| Thinking answer room | Automatic |
| Session replay, slot resume and tool-tail extension | Enabled |
| Idle KV shrink | Disabled, with reclamation under memory pressure |
| Speculation | W4 MTP draft overlay and suffix lookup 7 |
| Sampling | Temperature 1, top-p 1, top-k 0, min-p 0.005 |

The [image build](../configs/crucible.Dockerfile) keeps the release server
and builds the Nano plugin from the matching commit with
`NEMOCHONK_REUSE_REPLY=ON`. Reusing decoded state can change rounding
compared with recomputing the same tokens during prefill. The SSD cache can
persist reused prefixes and checkpoints even with free RAM. Record the
initial cache state for comparisons, since restarting clears RAM but leaves
the SSD cache available.

The target uses the catalog weights. The optional `full-k54` EXL3 trunk
requires a separate calibrated pack and is disabled here.

For a byte-identical rerun, use `docker image save` and `docker image load`
to transfer the original image. The build pins the runtime and plugin
source, but the compiled GPU code can differ. The EVO-X2 deployment used
SHA-256 `bbe1e1454119de129914de80aa67264742221b4dbe4273679ab1fddea6918940`
for `/opt/crucible/lib/crucible/libcrucible_nemochonk.so`.

## Build and stage

Run these commands from the repository root in Bash on a Linux x86-64
host with Docker BuildKit, AMD GPU access, Tailscale and the Hugging Face
CLI (`hf`). Review the [model license](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview/blob/main/LICENSE.md)
and [draft overlay source](https://huggingface.co/abliter8-ai/Mistral-NanoChonk-95B-A7B-GSQ-RCO-cruc/tree/853790222bffeaa5bb56f7bcc342f8c89c887f40/drafters).
Only the draft file comes from the overlay repository. The four target
shards use the [Crucible catalog revision](https://github.com/jaedync/crucible-strix-halo/blob/v0.51.4/rust/crucible-server/src/cli/catalog.rs).

```bash
set -euo pipefail
docker build -t crucible-nano:0.51.4-reply-reuse - < configs/crucible.Dockerfile

root="$HOME/crucible-models"
model=mistralai/NemoChonk-Nano-95B-A7B-Preview
rev=9cd610c3f4de49ebdaed5ca745acee74757713d6
install -d -m 700 "$root/nemochonk" "$root/drafters"
hf download "$model" --revision "$rev" --local-dir "$root/nemochonk"
hf cache verify "$model" --revision "$rev" --local-dir "$root/nemochonk" --fail-on-missing-files
hf download abliter8-ai/Mistral-NanoChonk-95B-A7B-GSQ-RCO-cruc \
  drafters/w4-mtp-d5-s135.safetensors --revision 853790222bffeaa5bb56f7bcc342f8c89c887f40 \
  --local-dir "$root"
```

## Install the service

The following replaces the local environment file. Preserve any host
overrides before rerunning it. Crucible checks the draft SHA-256 from the
[environment template](../configs/crucible.env) when it loads the file.
Keep the state directory private because it contains cached request data.

```bash
set -euo pipefail
state="$HOME/.local/state/crucible/nemochonk"
install -d -m 700 "$state" "$HOME/.config/crucible"
mkdir -p "$HOME/.config/systemd/user"
ip=$(tailscale ip -4)
video=$(getent group video | cut -d: -f3)
render=$(getent group render | cut -d: -f3)
envfile="$HOME/.config/crucible/.env"
install -m 600 configs/crucible.env "$envfile"
cat >> "$envfile" <<SETTINGS
TAILNET_IP=$ip
VIDEO_GID=$video
RENDER_GID=$render
CRUCIBLE_MODEL_DIR=$HOME/crucible-models/nemochonk
CRUCIBLE_DRAFT_DIR=$HOME/crucible-models/drafters
CRUCIBLE_STATE_DIR=$state
SETTINGS
install -m 644 configs/crucible.service "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
```

## Switch and verify

The API is keyless on loopback and the host's Tailscale IPv4 address.
Restrict tailnet access to port 1234. Starting Crucible stops conflicting
Halogen or Gufo services. Wait for any active evaluation to finish before
switching. Disable the previous service if it starts at boot.

```bash
set -euo pipefail
systemctl --user restart crucible
export MODEL_CONFIG=configs/crucible-mistral-5-nano.json
python3 scripts/receipt.py --config "$MODEL_CONFIG" --expect-version 0.51.4
make smoke MODEL_CONFIG="$MODEL_CONFIG"
systemctl --user enable crucible
```

The receipt reads the engine version from `/v1/models`. Check
`health.sessions` (8), `health.context` (524288) and
`prompt_cache.spill.enabled` (true). For generated requests, confirm
`max_tokens` in the server's `crucible_turn` logs. Use
`journalctl --user -u crucible` to inspect startup and request logs.

For a benchmark, pass `MODEL_CONFIG="$MODEL_CONFIG"` on the command line to
each [quick start](../README.md#quick-start) Make target. The Makefile
defaults to Qwen4. The [local Docker relay](runner-setup.md) uses loopback.
For a remote runner, copy the JSON into `configs/local/` and change
`base_url` to the server's Tailscale endpoint.

User services need lingering for unattended boot. To roll back, run
`systemctl --user disable --now crucible`, then re-enable the previous
service and verify `/v1/models`.
