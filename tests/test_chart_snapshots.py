from contextlib import chdir
from pathlib import Path
from subprocess import check_call
from tempfile import TemporaryDirectory
import unittest

import _bootstrap
from scripts.hard51_charts.snapshots import FILES, MINI_CHARTS, stage_snapshots


class ChartSnapshotsTests(unittest.TestCase):
    def test_only_eligible_tags_supply_their_own_files(self):
        def git(*args):
            check_call(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args])

        with TemporaryDirectory() as root, chdir(root):
            git("init", "-q")
            git("commit", "-qm", "before embeds", "--allow-empty")
            git("tag", "hard51-old")
            for version in ("first", "second", "live"):
                for path in FILES:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(f"{version} {path.name}")
                if version != "first":
                    MINI_CHARTS.mkdir(parents=True, exist_ok=True)
                    for name in ("cumulative.csv", "cumulative-runs.csv"):
                        (MINI_CHARTS / name).write_text(version)
                git("add", ".")
                git("commit", "-qm", version)
                if version != "live":
                    git("tag", "-a", f"hard51-{version}", "-m", version)
                if version == "second":
                    git("tag", "deepswe-mini-first")
            git("tag", "unrelated")

            output = Path("snapshots")
            stage_snapshots(output, first="hard51-first")
            self.assertEqual(sorted(p.name for p in output.iterdir()),
                             ["deepswe-mini-first", "hard51-first", "hard51-second"])
            self.assertFalse((output / "hard51-first/deepswe-mini").exists())
            for tag in ("deepswe-mini-first", "hard51-second"):
                for name in ("cumulative.csv", "cumulative-runs.csv"):
                    self.assertEqual((output / tag / "deepswe-mini" / name).read_text(), "second")
            for version in ("first", "second"):
                for path in FILES:
                    saved = output / f"hard51-{version}" / path.name
                    self.assertEqual(saved.read_text(), f"{version} {path.name}")
