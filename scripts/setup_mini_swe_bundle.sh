#!/usr/bin/env bash
# Run as the trial user. Only the agent launcher belongs on the task's PATH.
set -eu
cd /opt/mini-swe
test ! -w .
echo "$MINI_SWE_LOCK_SHA256  requirements.txt" | sha256sum -c -
libc=glibc
if [ -e /lib/ld-musl-x86_64.so.1 ]; then
    libc=musl
fi
mkdir -p "$HOME/.local/bin"
ln -s "$PWD/$libc/venv" "$HOME/.local/mini-swe-venv"
ln -s "$HOME/.local/mini-swe-venv/bin/mini-swe-agent" "$HOME/.local/bin/mini-swe-agent"
"$HOME/.local/bin/mini-swe-agent" --help >/dev/null
