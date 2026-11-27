"""Harbor adapters for capturing and independently replaying a recovery patch."""

import re
import shlex
from pathlib import Path

from harbor.agents.base import BaseAgent
from harbor.agents.installed.mini_swe_agent import MiniSweAgent, MiniSweAgentOptions
from harbor.agents.options import AgentOptions


_REPO = 'repo=$(git -C /app rev-parse --show-toplevel 2>/dev/null || git -C /testbed rev-parse --show-toplevel); cd "$repo"; '


class CaptureOptions(MiniSweAgentOptions):
    agent_budget: int


class CaptureMiniSweAgent(MiniSweAgent):
    options_model = CaptureOptions

    @staticmethod
    def name():
        return "mini-swe-agent-patch-capture"

    async def setup(self, environment):
        await super().setup(environment)
        await self.exec_as_agent(
            environment,
            command="curl -fsS --retry 3 --retry-connrefused --max-time 4 "
                    "http://127.0.0.1:1234/health >/dev/null",
            timeout_sec=30,
        )

    async def exec_as_agent(self, environment, command, **kwargs):
        if "mini-swe-agent --yolo" in command:
            command = (f"timeout --kill-after=5s {self.options.agent_budget}s bash -o pipefail -c "
                       f"{shlex.quote(command)}")
        return await super().exec_as_agent(environment, command, **kwargs)

    async def run(self, instruction, environment, context):
        start = await environment.exec(command="set -eu; " + _REPO + "git rev-parse HEAD")
        base = (start.stdout or "").strip()
        if start.return_code or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", base):
            raise RuntimeError("could not identify the agent's original Git revision")
        try:
            await super().run(instruction, environment, context)
        finally:
            await self._capture_patch(environment, base)

    async def _capture_patch(self, environment, base):
        # A temporary index captures committed, staged and untracked changes.
        command = (
            "set -eu; " + _REPO +
            'work=$(mktemp -d); trap \'rm -rf "$work"\' EXIT; '
            'export GIT_INDEX_FILE="$work/index"; '
            f"git read-tree {base}; git add -A; "
            f"git diff --cached --binary --full-index {base} > /logs/agent/.model.patch.tmp; "
            "mv /logs/agent/.model.patch.tmp /logs/agent/model.patch"
        )
        try:
            result = await environment.exec(command=command, timeout_sec=60)
            if result.return_code:
                self.logger.warning("Patch capture exited with code %s", result.return_code)
        except Exception as error:
            self.logger.warning("Patch capture failed: %s", error)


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
