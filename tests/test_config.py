import unittest

import _bootstrap  # noqa: F401  (path setup)

from benchlib import config


def base_cfg(**over):
    cfg = {
        "name": "t",
        "slug": "t-model",
        "base_url": "http://127.0.0.1:9/v1",
        "model": "auto",
        "sampling": {"temperature": 1.0, "top_p": 0.95, "top_k": 20},
    }
    cfg.update(over)
    return cfg


class TestModelConfig(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(config.validate_model_config(base_cfg()), base_cfg())

    def test_missing_key(self):
        cfg = base_cfg()
        del cfg["base_url"]
        with self.assertRaises(config.ConfigError):
            config.validate_model_config(cfg)

    def test_bad_effort(self):
        cfg = base_cfg(sampling={"temperature": 1.0, "reasoning_effort": "ultra"})
        with self.assertRaises(config.ConfigError):
            config.validate_model_config(cfg)

    def test_effort_allowed(self):
        for e in ("none", "xhigh", "max"):
            config.validate_model_config(base_cfg(sampling={"reasoning_effort": e}))

    def test_unknown_sampling_key(self):
        cfg = base_cfg(sampling={"temperature": 1.0, "secret_sauce": 3})
        with self.assertRaises(config.ConfigError):
            config.validate_model_config(cfg)

    def test_bool_not_numeric(self):
        cfg = base_cfg(sampling={"temperature": True})
        with self.assertRaises(config.ConfigError):
            config.validate_model_config(cfg)

    def test_preserve_thinking_bool(self):
        config.validate_model_config(base_cfg(sampling={"preserve_thinking": True}))
        with self.assertRaises(config.ConfigError):
            config.validate_model_config(base_cfg(sampling={"preserve_thinking": 1}))

    def test_bad_base_url(self):
        with self.assertRaises(config.ConfigError):
            config.validate_model_config(base_cfg(base_url="ftp://x"))


class TestFingerprint(unittest.TestCase):
    def test_order_independent(self):
        a = config.sampling_fingerprint({"temperature": 1.0, "top_k": 20})
        b = config.sampling_fingerprint({"top_k": 20, "temperature": 1.0})
        self.assertEqual(a, b)

    def test_sensitive(self):
        a = config.sampling_fingerprint({"temperature": 1.0})
        b = config.sampling_fingerprint({"temperature": 0.7})
        self.assertNotEqual(a, b)


class TestResolveModel(unittest.TestCase):
    def test_auto(self):
        self.assertEqual(config.resolve_model_id(base_cfg(), ["served-1"]), "served-1")

    def test_explicit(self):
        self.assertEqual(
            config.resolve_model_id(base_cfg(model="mine"), ["served-1"]), "mine"
        )

    def test_auto_empty(self):
        with self.assertRaises(config.ConfigError):
            config.resolve_model_id(base_cfg(), [])


class TestBenchConfig(unittest.TestCase):
    def valid(self):
        return {
            "dataset": "d",
            "templates": {"task_image": "img:{instance_id}"},
            "protocol": {"turn_limit": 250, "trials": 3},
        }

    def test_valid(self):
        config.validate_bench_config(self.valid())

    def test_turn_limit_required_positive(self):
        cfg = self.valid()
        cfg["protocol"]["turn_limit"] = 0
        with self.assertRaises(config.ConfigError):
            config.validate_bench_config(cfg)

    def test_legacy_podman_config_is_rejected(self):
        cfg = self.valid()
        cfg["protocol"]["environment"] = "podman"
        with self.assertRaisesRegex(config.ConfigError, "environment must be docker"):
            config.validate_bench_config(cfg)

    def test_task_memory_requires_positive_integers(self):
        cfg = self.valid()
        cfg["protocol"]["task_memory_mb"] = {"task": 8192}
        config.validate_bench_config(cfg)
        for invalid in (8192, {"task": 0}, {"task": True}, {"task": "8192"}):
            with self.subTest(invalid=invalid):
                cfg["protocol"]["task_memory_mb"] = invalid
                with self.assertRaisesRegex(config.ConfigError, "task_memory_mb"):
                    config.validate_bench_config(cfg)

    def test_templates_task_image_required(self):
        cfg = self.valid()
        del cfg["templates"]["task_image"]
        with self.assertRaises(config.ConfigError):
            config.validate_bench_config(cfg)


class TestShippedConfigs(unittest.TestCase):
    """Lock the 'current loaded settings' intent that shipped in configs/."""

    def test_halogen_config(self):
        cfg = config.validate_model_config(
            config.load(str(_bootstrap.ROOT / "configs/halogen-flash-next.json"))
        )
        s = cfg["sampling"]
        self.assertEqual(s["temperature"], 1.0)
        self.assertEqual(s["top_p"], 0.95)
        self.assertEqual(s["top_k"], 20)
        self.assertEqual(s["reasoning_effort"], "xhigh")
        self.assertTrue(s["preserve_thinking"])
        self.assertTrue(cfg["slug"])
        self.assertTrue(cfg["base_url"].startswith("http://"))

    def test_bench_config(self):
        cfg = config.validate_bench_config(
            config.load(str(_bootstrap.ROOT / "configs/swe-bench-pro-v2.json"))
        )
        self.assertEqual(cfg["protocol"]["turn_limit"], 250)
        self.assertGreaterEqual(cfg["protocol"]["trials"], 3)
        # harbor pivot: pinned official tree + agent version, harbor invocation
        p = cfg["protocol"]
        self.assertEqual(p["agent_version"], "2.4.6")
        self.assertEqual(p["official_repo_sha"], "66f92766bba642462d4bbe5479e83f91f9211862")
        self.assertTrue(p["tasks_root"].endswith("v2/tasks"))
        # harbor builder inputs live in protocol (single command-building path)
        self.assertTrue(p["env_file"])
        self.assertTrue(p["allow_agent_host"])
        # 3-way batch stretch ~2.2x measured; spec clocks sized uncontended
        self.assertEqual(p["agent_timeout_multiplier"], 2.5)


if __name__ == "__main__":
    unittest.main()
