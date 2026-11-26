#!/usr/bin/env bash
# SWE-bench Pro v2 task images vary in whether they pre-bake the mini-swe-agent
# toolchain (curl + uv). Harbor's agent setup fetches missing pieces at runtime,
# but agent-phase egress allows only the model endpoint -> deterministic
# "Agent setup failed" ~60s after trial start. Fix: overlay layer built with
# host network, retagged onto the task's OWN ghcr ref (never cross-tag: bases
# differ per instance). Those ghcr tags have no upstream manifest, so nothing
# can re-pull over a retag.
# Usage:
#   fix-agent-toolchain.sh scan                    # starved/OK for local task images
#   fix-agent-toolchain.sh fix <id-fragment>...    # overlay+retag each matching image
set -uo pipefail
STAGE="$HOME/repos/agent-evals/runs/_toolchain-overlay"
mkdir -p "$STAGE"
cat > "$STAGE/Containerfile.tmpl" <<'EOF'
FROM base
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates && rm -rf /var/lib/apt/lists/*
RUN curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
RUN uv python install 3.12 && uv tool install --python 3.12 mini-swe-agent==2.4.6 --with 'litellm[mcp]' --with orjson --with fastapi
EOF
healthy() { podman run --rm --network=none --user root "$1" bash -lc 'command -v curl >/dev/null && { command -v uv >/dev/null || [ -x "$HOME/.local/bin/uv" ]; }' 2>/dev/null; }
case "${1:-}" in
  scan)
    for img in $(podman images --format '{{.Repository}}:{{.Tag}}' | grep 'swe-bench_pro-v2'); do
      if healthy "$img"; then echo "OK      $img"; else echo "STARVED $img"; fi
    done ;;
  fix)
    shift
    for frag in "$@"; do
      img=$(podman images --format '{{.Repository}}:{{.Tag}}' | grep "swe-bench_pro-v2.*$frag" | head -1)
      [ -z "$img" ] && { echo "$frag: no local image (fix after first attempt pulls it)"; continue; }
      if healthy "$img"; then echo "$frag: already healthy, skip"; continue; fi
      d="$STAGE/$frag"; mkdir -p "$d"
      sed "s|^FROM base|FROM $img|" "$STAGE/Containerfile.tmpl" > "$d/Containerfile"
      if podman build -f "$d/Containerfile" -t "fixed-$frag:latest" "$d" >/dev/null 2>&1; then
        podman tag "fixed-$frag:latest" "$img" && echo "$frag: overlaid+retagged"
      else echo "$frag: build FAILED"; fi
    done ;;
  *) echo "usage: $0 scan | fix <id-fragment>..."; exit 2 ;;
esac
