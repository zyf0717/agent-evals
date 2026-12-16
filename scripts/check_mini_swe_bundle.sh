#!/usr/bin/env bash
# Smoke-test the bundle in a task image without inference or network access.
set -euo pipefail
if [[ $# != 2 ]]; then
    echo "Usage: $0 BUNDLE_DIRECTORY LOCAL_IMAGE" >&2
    exit 2
fi
bundle=$(realpath -e "$1")
digest=$(sha256sum "$bundle/requirements.txt")
docker run --rm --pull never --network none --entrypoint bash \
    --mount "type=bind,src=$bundle,dst=/opt/mini-swe,readonly" \
    -e "MINI_SWE_LOCK_SHA256=${digest%% *}" -e LITELLM_LOCAL_MODEL_COST_MAP=True "$2" -ec '
    bash /opt/mini-swe/setup.sh
    command -v git >/dev/null
    "$HOME/.local/mini-swe-venv/bin/python" -c "
import minisweagent, litellm, orjson, fastapi, mcp, pyarrow, cryptography.hazmat.bindings._rust
print(minisweagent.__version__)
"
'
