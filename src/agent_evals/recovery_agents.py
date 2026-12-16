"""Harbor adapters for capturing and independently replaying a model patch."""

import re
import shlex
from pathlib import Path

from harbor.agents.base import BaseAgent
from harbor.agents.installed.mini_swe_agent import MiniSweAgent, MiniSweAgentOptions
from harbor.agents.options import AgentOptions


_REPO = 'repo=$(git -C /app rev-parse --show-toplevel 2>/dev/null || git -C /testbed rev-parse --show-toplevel); cd "$repo"; '
_BUNDLE_PYTHON = '"$HOME/.local/mini-swe-venv/bin/python" -I -c '


class UbuntuArchiveMixin:
    """Use Ubuntu's public archive in task images pinned to the US West EC2 mirror."""

    async def install(self, environment):
        await self.exec_as_root(environment, command=r"""
set -e
for source in /etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do
    [ -f "$source" ] || continue
    if grep -Fq '://us-west-2.ec2.archive.ubuntu.com/' "$source"; then
        sed -i 's|://us-west-2\.ec2\.archive\.ubuntu\.com/|://archive.ubuntu.com/|g' "$source"
    fi
done
""")
        await super().install(environment)


class PatchCapturingMiniSweAgent(UbuntuArchiveMixin, MiniSweAgent):
    def get_version_command(self):
        if self.options.skip_install:
            # Harbor normally queries the uv tool registry. The bundle uses a venv.
            return _BUNDLE_PYTHON + shlex.quote(
                "from importlib.metadata import version; print(version('mini-swe-agent'))"
            )
        return super().get_version_command()

    async def setup(self, environment):
        if self.options.skip_install:
            await self.exec_as_agent(environment, command="bash /opt/mini-swe/setup.sh")
        await super().setup(environment)
        if self.options.skip_install and self.version() != self.options.version:
            raise RuntimeError(f"Expected mini-swe-agent {self.options.version}, found {self.version()}")

    async def run(self, instruction, environment, context):
        base = None
        try:
            start = await environment.exec(
                command="set -eu; " + _REPO + "git rev-parse HEAD", timeout_sec=15,
            )
            revision = (start.stdout or "").strip()
            if start.return_code == 0 and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision):
                base = revision
            else:
                self.logger.warning("Could not identify the agent's original Git revision")
        except Exception as error:
            self.logger.warning("Could not read the agent's original Git revision: %s", error)

        try:
            await super().run(instruction, environment, context)
        finally:
            if base is not None:
                await self._capture_patch(environment, base)

    async def _capture_patch(self, environment, base):
        # Preserve the real index, including explicitly staged ignored files.
        command = (
            "set -eu; " + _REPO +
            'work=$(mktemp -d); trap \'rm -rf "$work"\' EXIT; '
            'index=$(git rev-parse --git-path index); '
            'if [ -f "$index" ]; then cp "$index" "$work/index"; fi; '
            'export GIT_INDEX_FILE="$work/index"; git add -A; '
            "git diff --cached --binary --full-index --no-ext-diff --no-textconv --no-color "
            f"--src-prefix=a/ --dst-prefix=b/ {base} "
            "> /logs/agent/.model.patch.tmp; "
            "mv /logs/agent/.model.patch.tmp /logs/agent/model.patch"
        )
        try:
            result = await environment.exec(command=command, timeout_sec=60)
            if result.return_code:
                self.logger.warning("Patch capture exited with code %s", result.return_code)
        except Exception as error:
            self.logger.warning("Patch capture failed: %s", error)


class CaptureOptions(MiniSweAgentOptions):
    agent_budget: int


class CaptureMiniSweAgent(PatchCapturingMiniSweAgent):
    options_model = CaptureOptions

    @staticmethod
    def name():
        return "mini-swe-agent-patch-capture"

    async def setup(self, environment):
        await super().setup(environment)
        # Some task images only acquire curl during Harbor's online install.
        if self.options.skip_install:
            command = _BUNDLE_PYTHON + shlex.quote(
                "import urllib.request; urllib.request.urlopen('http://127.0.0.1:1234/health', timeout=4)"
            )
        else:
            command = ("curl -fsS --retry 3 --retry-connrefused --max-time 4 "
                       "http://127.0.0.1:1234/health >/dev/null")
        await self.exec_as_agent(environment, command=command, timeout_sec=30)

    async def exec_as_agent(self, environment, command, **kwargs):
        if "mini-swe-agent --yolo" in command:
            command = (f"timeout --kill-after=5s {self.options.agent_budget}s bash -o pipefail -c "
                       f"{shlex.quote(command)}")
        return await super().exec_as_agent(environment, command, **kwargs)


class ReplayOptions(AgentOptions):
    patch_path: Path


class ExactReplayAgent(BaseAgent):
    options_model = ReplayOptions

    @staticmethod
    def name():
        return "exact-patch-replay"

    def version(self):
        return "1.0.0"

    async def setup(self, environment):
        pass

    async def run(self, instruction, environment, context):
        patch = self.options.patch_path
        if patch.stat().st_size == 0:
            return
        await environment.upload_file(source_path=patch, target_path="/tmp/recovery.patch")
        result = await environment.exec(
            command="set -eu; " + _REPO + "git apply --check /tmp/recovery.patch; git apply /tmp/recovery.patch",
            timeout_sec=120,
        )
        if result.return_code:
            raise RuntimeError(f"exact patch application failed: {result.stderr or result.stdout}")
