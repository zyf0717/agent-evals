import logging
from pathlib import Path
import runpy
import shlex
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import _bootstrap


class MiniSweAgentStub:
    async def exec_as_root(self, environment, command):
        script = command.replace("/etc/apt/", shlex.quote(str(environment)) + "/")
        subprocess.run(["sh", "-c", script], check=True)

    async def install(self, environment):
        self.sources_at_install = {p.name: p.read_text() for p in environment.rglob("*") if p.is_file()}

    async def run(self, instruction, environment, context):
        context()


class LocalEnvironment:
    def __init__(self, repo, logs):
        self.repo = repo
        self.logs = logs

    async def exec(self, command, *, timeout_sec):
        for remote, local in (
            ("/app", self.repo), ("/testbed", self.repo),
            ("/logs/agent", self.logs), ("/tmp/recovery.patch", self.logs / "recovery.patch"),
        ):
            command = command.replace(remote, shlex.quote(str(local)))
        process = subprocess.run(["bash", "-c", command], text=True, capture_output=True,
                                 timeout=timeout_sec)
        return SimpleNamespace(stdout=process.stdout, stderr=process.stderr,
                               return_code=process.returncode)

    async def upload_file(self, source_path, target_path):
        shutil.copyfile(source_path, self.logs / Path(target_path).name)


@unittest.skipUnless(shutil.which("git") and shutil.which("bash"), "requires Git and Bash")
class PatchCaptureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        harbor_modules = {
            "harbor.agents.base": SimpleNamespace(BaseAgent=object),
            "harbor.agents.options": SimpleNamespace(AgentOptions=object),
            "harbor.agents.installed.mini_swe_agent": SimpleNamespace(
                MiniSweAgent=MiniSweAgentStub, MiniSweAgentOptions=object,
            ),
        }
        with patch.dict("sys.modules", harbor_modules):
            self.agents = runpy.run_path(str(_bootstrap.ROOT / "scripts/recovery_agents.py"))

    async def test_ubuntu_archive_before_install(self):
        with tempfile.TemporaryDirectory() as directory:
            apt = Path(directory)
            sources = apt / "sources.list.d"
            sources.mkdir()
            mirror = "us-west-2.ec2.archive.ubuntu.com"
            (apt / "sources.list").write_text(f"deb http://{mirror}/ubuntu jammy main\n")
            (sources / "updates.list").write_text(f"deb https://{mirror}/ubuntu jammy-updates main\n")
            (sources / "ubuntu.sources").write_text(
                f"URIs: http://{mirror}/ubuntu/ http://security.ubuntu.com/ubuntu/\n"
                "Signed-By: /etc/apt/keyrings/ubuntu.gpg\n"
            )
            (sources / "old.list.save").write_text(f"deb http://{mirror}/ubuntu focal main\n")
            agent = self.agents["PatchCapturingMiniSweAgent"]()
            await agent.install(apt)
            self.assertEqual(agent.sources_at_install, {
                "sources.list": "deb http://archive.ubuntu.com/ubuntu jammy main\n",
                "updates.list": "deb https://archive.ubuntu.com/ubuntu jammy-updates main\n",
                "ubuntu.sources": "URIs: http://archive.ubuntu.com/ubuntu/ http://security.ubuntu.com/ubuntu/\n"
                                  "Signed-By: /etc/apt/keyrings/ubuntu.gpg\n",
                "old.list.save": f"deb http://{mirror}/ubuntu focal main\n",
            })

    async def test_capture_and_replay_after_agent_failure_preserves_the_index(self):
        with tempfile.TemporaryDirectory() as directory:
            repo, clean, logs = (Path(directory) / name for name in ("repo", "clean", "logs"))
            repo.mkdir()
            logs.mkdir()

            def git(*args):
                subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)

            git("init", "-q")
            (repo / "tracked").write_text("initial\n")
            git("add", "tracked")
            git("-c", "user.name=fixture", "-c", "user.email=fixture@example.test",
                "commit", "--no-gpg-sign", "-qm", "initial")
            git("clone", "-q", str(repo), str(clean))

            index = repo / ".git/index"
            staged_index = None

            def edit_worktree():
                nonlocal staged_index
                (repo / "tracked").write_text("staged\n")
                git("add", "tracked")
                staged_index = index.read_bytes()
                (repo / "tracked").write_text("final\n")
                (repo / "new.bin").write_bytes(b"\x00\x01\xff")
                raise RuntimeError("agent stopped")

            capture = self.agents["PatchCapturingMiniSweAgent"]()
            capture.logger = logging.getLogger(__name__)
            with self.assertRaisesRegex(RuntimeError, "agent stopped"):
                await capture.run("fixture", LocalEnvironment(repo, logs), edit_worktree)
            self.assertEqual(index.read_bytes(), staged_index)

            replay = self.agents["ExactReplayAgent"]()
            replay.options = SimpleNamespace(patch_path=logs / "model.patch")
            await replay.run("fixture", LocalEnvironment(clean, logs), None)
            for name in ("tracked", "new.bin"):
                self.assertEqual((clean / name).read_bytes(), (repo / name).read_bytes())
