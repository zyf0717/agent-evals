import unittest

import _bootstrap  # noqa: F401

from benchlib import config, render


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


def shipped_bench():
    return config.load(str(_bootstrap.ROOT / "configs/swe-bench-pro-v2.json"))


def shipped_model():
    cfg = config.load(str(_bootstrap.ROOT / "configs/halogen-flash-next.json"))
    cfg["resolved_model"] = "qwen3.8-flash-next-served"
    return cfg


class TestRenderEntry(unittest.TestCase):
    def entry(self):
        return {
            "task_id": "flipt__i1",
            "trial": 1,
            "seed": "R1:flipt__i1:t1",
            "output_dir": "qwen/R1/flipt__i1/t1",
        }

    def test_task_image(self):
        bench = shipped_bench()
        img, _ = render.render_entry(
            bench["templates"]["task_image"], bench["templates"]["run"],
            self.entry(), shipped_model(), bench,
        )
        self.assertEqual(img, "ghcr.io/scaleapi/swe-bench_pro-v2:flipt__i1")

    def test_run_fully_substituted(self):
        bench = shipped_bench()
        _, cmd = render.render_entry(
            bench["templates"]["task_image"], bench["templates"]["run"],
            self.entry(), shipped_model(), bench,
        )
        self.assertEqual(render.placeholders(cmd), [])
        self.assertIn("openai/qwen3.8-flash-next-served", cmd)

    def test_harbor_invocation(self):
        bench = shipped_bench()
        _, cmd = render.render_entry(
            bench["templates"]["task_image"], bench["templates"]["run"],
            self.entry(), shipped_model(), bench,
        )
        self.assertTrue(cmd.startswith("harbor run"))
        self.assertIn("-e podman", cmd)
        self.assertIn("-a mini-swe-agent", cmd)
        self.assertIn("--ak version=2.4.6", cmd)
        self.assertIn("--effort xhigh", cmd)
        self.assertIn("--allow-agent-host 100.87.239.118", cmd)
        self.assertIn("--env-file /home/yifei/repos/agent-evals/runs/mini-swe.env", cmd)

    def test_auto_model_refused(self):
        bench = shipped_bench()
        cfg = shipped_model()
        del cfg["resolved_model"]
        cfg["model"] = "auto"
        with self.assertRaises(render.RenderError):
            render.render_entry(
                bench["templates"]["task_image"], bench["templates"]["run"],
                self.entry(), cfg, bench,
            )


if __name__ == "__main__":
    unittest.main()
