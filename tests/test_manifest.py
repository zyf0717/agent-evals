import json
import tempfile
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401

from benchlib import manifest


class TestLoadTaskIds(unittest.TestCase):
    def _tmp(self, text):
        f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
        f.write(text)
        f.close()
        self.addCleanup(Path(f.name).unlink)
        return f.name

    def test_txt(self):
        ids = manifest.load_task_ids(self._tmp("b\na\n\n c \n"))
        self.assertEqual(ids, ["a", "b", "c"])  # sorted, stripped

    def test_json_list(self):
        p = self._tmp(json.dumps(["z", "a"]))
        self.assertEqual(manifest.load_task_ids(p), ["a", "z"])

    def test_dupes_rejected(self):
        with self.assertRaises(ValueError):
            manifest.load_task_ids(self._tmp("a\na\n"))

    def test_empty_rejected(self):
        with self.assertRaises(ValueError):
            manifest.load_task_ids(self._tmp("\n \n"))


class TestBuildManifest(unittest.TestCase):
    def test_grid_and_sort(self):
        entries = manifest.build_manifest(["b", "a"], 2, "R1", "m")
        self.assertEqual(len(entries), 4)
        self.assertEqual(
            [(e["task_id"], e["trial"]) for e in entries],
            [("a", 1), ("a", 2), ("b", 1), ("b", 2)],
        )

    def test_seeds_deterministic(self):
        e1 = manifest.build_manifest(["x"], 1, "R1", "m")[0]
        e2 = manifest.build_manifest(["x"], 1, "R1", "m")[0]
        self.assertEqual(e1, e2)
        self.assertEqual(e1["seed"], "R1:x:t1")

    def test_output_dir_format(self):
        e = manifest.build_manifest(["x"], 1, "R1", "qwen")[0]
        # run-relative: joined with the run's jobs root at render/collect time
        self.assertEqual(e["output_dir"], "x/t1")

    def test_trials_positive(self):
        with self.assertRaises(ValueError):
            manifest.build_manifest(["x"], 0, "R1", "m")

    def test_roundtrip(self):
        entries = manifest.build_manifest(["a", "b"], 3, "R2", "m")
        p = tempfile.mktemp(suffix=".jsonl")
        self.addCleanup(Path(p).unlink)
        manifest.write_manifest(entries, p)
        self.assertEqual(manifest.read_manifest(p), entries)

    def test_bad_line_keys(self):
        p = tempfile.mktemp(suffix=".jsonl")
        Path(p).write_text('{"task_id": "a"}\n')
        self.addCleanup(Path(p).unlink)
        with self.assertRaises(ValueError):
            manifest.read_manifest(p)

    def test_manifest_task_ids(self):
        entries = manifest.build_manifest(["a", "b"], 2, "R", "m")
        self.assertEqual(manifest.manifest_task_ids(entries), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
