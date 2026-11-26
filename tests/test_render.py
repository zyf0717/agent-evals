import unittest

import _bootstrap  # noqa: F401

from benchlib import config, render


def shipped_bench():
    return config.load(str(_bootstrap.ROOT / "configs/swe-bench-pro-v2.json"))


class TestRender(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(render.render("a {x} b", {"x": 1}), "a 1 b")

    def test_prefix_ordering(self):
        # {task} must not clobber {task_image}
        out = render.render("{task}|{task_image}", {"task": "T", "task_image": "TI"})
        self.assertEqual(out, "T|TI")

    def test_missing_var(self):
        with self.assertRaises(render.RenderError):
            render.render("{a}{b}", {"a": "1"})

    def test_surviving_placeholder(self):
        with self.assertRaises(render.RenderError):
            render.render("{a}", {"a": "{ghost}"})

    def test_extra_vars_ok(self):
        self.assertEqual(render.render("{a}", {"a": 1, "zz": 2}), "1")

    def test_doubled_braces_pass_through(self):
        # doubled braces are not placeholders and are NOT rewritten — a template
        # containing literal {{...}} (e.g. shell/JSON fragments) survives intact
        self.assertEqual(render.render("{{literal}} {a}", {"a": "X"}), "{{literal}} X")


    def test_task_image_annotation(self):
        bench = shipped_bench()
        img = render.render(bench["templates"]["task_image"],
                            {"instance_id": "flipt__i1"})
        self.assertEqual(img, "ghcr.io/scaleapi/swe-bench_pro-v2:flipt__i1")


if __name__ == "__main__":
    unittest.main()
