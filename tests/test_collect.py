import json
import tempfile
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401

from benchlib import collect, manifest


def entries():
    return manifest.build_manifest(["a__i", "b__i"], 2, "R1", "m")


def write_patch(runs_dir, entry, content="diff --git a/x b/x\n"):
    d = Path(runs_dir) / entry["output_dir"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "patch.diff").write_text(content, encoding="utf-8")


class TestCollect(unittest.TestCase):
    def setUp(self):
        self.runs = tempfile.mkdtemp()
        self.entries = entries()

    def test_all_present(self):
        for e in self.entries:
            write_patch(self.runs, e)
        preds, missing, empty = collect.collect_predictions(
            self.runs, self.entries, "model-x"
        )
        self.assertEqual(len(preds), 4)
        self.assertEqual(missing, [])
        self.assertEqual(empty, [])
        self.assertEqual(preds[0]["model"], "model-x")
        collect.validate_predictions(preds)

    def test_missing_trial(self):
        write_patch(self.runs, self.entries[0])
        preds, missing, empty = collect.collect_predictions(
            self.runs, self.entries, "m"
        )
        self.assertEqual(len(preds), 1)
        self.assertEqual(len(missing), 3)

    def test_empty_patch_counted(self):
        for e in self.entries:
            write_patch(self.runs, e, "   \n")
        preds, missing, empty = collect.collect_predictions(
            self.runs, self.entries, "m"
        )
        self.assertEqual(preds, [])
        self.assertEqual(len(empty), 4)

    def test_extra_detected(self):
        for e in self.entries:
            write_patch(self.runs, e)
        write_patch(self.runs, {"output_dir": "m/R1/ROGUE/t9"})
        self.assertEqual(collect.find_extra_patches(self.runs, self.entries),
                         ["m/R1/ROGUE/t9"])

    def test_validation_rejects_empty(self):
        with self.assertRaises(ValueError):
            collect.validate_predictions(
                [{"instance_id": "a", "model": "m", "trial": 1,
                  "patch": " ", "seed": "s"}]
            )

    def test_validation_rejects_bad_keys(self):
        with self.assertRaises(ValueError):
            collect.validate_predictions([{"instance_id": "a"}])

    def test_write_roundtrip(self):
        preds = [{"instance_id": "a", "model": "m", "trial": 1,
                  "patch": "p", "seed": "s"}]
        p = tempfile.mktemp(suffix=".json")
        self.addCleanup(Path(p).unlink)
        collect.write_predictions(preds, p)
        self.assertEqual(json.loads(Path(p).read_text()), preds)


if __name__ == "__main__":
    unittest.main()
