#!/usr/bin/env bash
# Build at the container mount point so Python symlinks and shebangs stay valid.
set -euo pipefail
if [[ $# -lt 1 || $# -gt 2 ]]; then
    echo "Usage: $0 NEW_BUNDLE_DIRECTORY [LOCK_FILE]" >&2
    exit 2
fi

lock=${2:-"$(dirname "$0")/../configs/mini-swe-agent-linux-x86_64.txt"}
builder=python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
mkdir -p "$(dirname "$1")"
output=$(realpath "$1")
if [[ -e "$output" ]]; then
    echo "Refusing to overwrite $output" >&2
    exit 1
fi
stage=$(mktemp -d "$output.tmp.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT

# The musllinux uv binary is static and works on both base images.
curl -fsSL --retry 3 -o "$stage/uv.whl" \
    https://files.pythonhosted.org/packages/3d/08/9bed467944f31a403820258310274c872c6755daf8610387761160416235/uv-0.13.16-py3-none-musllinux_1_1_x86_64.whl
echo "0b417cfbc9099a8fdbbeea760cee96704f4b0c4361c01f9b863d09a1be05632d  $stage/uv.whl" | sha256sum -c -
unzip -p "$stage/uv.whl" '*/scripts/uv' > "$stage/uv"
chmod +x "$stage/uv"
cp "$lock" "$stage/requirements.txt"
cp "$(dirname "$0")/setup_mini_swe_bundle.sh" "$stage/setup.sh"

build_runtime() {
    local libc=$1 image=$2 platform=$3
    docker run --rm -i --user "$(id -u):$(id -g)" -e HOME=/tmp/home \
        --mount "type=bind,src=$stage,dst=/opt/mini-swe" \
        -w /opt/mini-swe "$image" sh -eu -s -- "$libc" "$platform" <<'BUILD'
export PATH="$PWD:$PATH" UV_LINK_MODE=copy UV_PYTHON_INSTALL_DIR="$PWD/$1/python"
uv venv --managed-python --python 3.12.16 "$1/venv"
uv pip sync --python "$1/venv/bin/python" --python-platform "$2" \
    --only-binary :all: --require-hashes --compile-bytecode requirements.txt
uv pip check --python "$1/venv/bin/python"
"$1/venv/bin/mini-swe-agent" --help >/dev/null
BUILD
}

build_runtime glibc "$builder" x86_64-manylinux_2_28
build_runtime musl alpine@sha256:5b10f432ef3da1b8d4c7eb6c487f2f5a8f096bc91145e68878dd4a5019afde11 x86_64-unknown-linux-musl
rm "$stage/uv" "$stage/uv.whl"
chmod 755 "$stage"
chmod 644 "$stage/requirements.txt" "$stage/setup.sh"
mv -T "$stage" "$output"
echo "Built $output"
