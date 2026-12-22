import unittest
from unittest.mock import patch

import _bootstrap  # noqa: F401

from benchlib import receipts, smoke


class TestApiBase(unittest.TestCase):
    def test_strip_v1(self):
        self.assertEqual(receipts.api_base_to_root("http://h:1/v1"), "http://h:1")

    def test_no_v1(self):
        self.assertEqual(receipts.api_base_to_root("http://h:1/"), "http://h:1")


class TestCheckReceipt(unittest.TestCase):
    def good(self):
        return {
            "health": {"version": {"engine": "0.20.7"}},
            "health_error": None,
            "served_models": ["m1"],
            "models_error": None,
            "prompt_cache": {"enabled": True},
            "cache_error": None,
        }

    def test_clean(self):
        self.assertEqual(receipts.check_receipt(self.good()), [])

    def test_health_down(self):
        r = self.good()
        r["health_error"] = "timeout"
        r["health"] = None
        problems = receipts.check_receipt(r)
        self.assertTrue(any("health" in p for p in problems))

    def test_no_models(self):
        r = self.good()
        r["served_models"] = []
        self.assertTrue(any("model" in p.lower() for p in receipts.check_receipt(r)))

    def test_version_mismatch(self):
        problems = receipts.check_receipt(self.good(), expect_version="9.9.9")
        self.assertTrue(any("version" in p for p in problems))

    def test_version_match(self):
        self.assertEqual(
            receipts.check_receipt(self.good(), expect_version="0.20.7"), []
        )

    def test_cache_error_flagged(self):
        r = self.good()
        r["cache_error"] = "404"
        self.assertTrue(receipts.check_receipt(r))


class TestMetricsReceipt(unittest.TestCase):
    def probe(self, health, metrics):
        with patch.object(receipts, "http_get_json", side_effect=[
            health, {"data": [{"id": "qwen"}]}, metrics,
        ]) as fetch:
            receipt = receipts.build_receipt({
                "base_url": "http://host:1234/v1", "model": "auto", "sampling": {},
            })

        fetch.assert_called_with("http://host:1234/metrics", timeout=10)
        return receipt

    def test_strata_conversation_cache(self):
        counters = {"enabled": True, "reused_tokens": 42}
        receipt = self.probe({"service": "strata"}, {"conversation_cache": counters})
        self.assertEqual(receipt["prompt_cache"], counters)
        self.assertEqual(receipts.check_receipt(receipt), [])

    def test_basalt_build_version(self):
        receipt = self.probe({"service": "basalt"}, {
            "build": {"version": "0.10.0", "commit": "4503d9a78a"},
            "engine": {"model": "qwen"},
            "conversation": {},
        })
        self.assertEqual(receipts.check_receipt(receipt, expect_version="0.10.0"), [])

    def test_basalt_legacy_version_and_context(self):
        counters = {"reused_tokens": 42}
        health = {"service": "basalt", "max_context": 262144}
        receipt = self.probe(health, {"conversation": counters, "engine": {"version": "0.10.0"}})
        self.assertEqual(receipt["prompt_cache"], counters)
        self.assertEqual(receipts.check_receipt(receipt, expect_version="0.10.0"), [])
        live = receipt | {"health": health | {"max_context": 131072}}
        self.assertEqual(receipts.check_recovery_receipt(live, receipt),
                         ["live max_context differs from the original run"])

    def test_wrong_service_counters(self):
        for service, key in (("strata", "conversation"), ("basalt", "conversation_cache")):
            with self.subTest(service=service):
                receipt = self.probe({"service": service}, {key: {}})
                self.assertTrue(receipt["cache_error"])


class TestCrucibleReceipt(unittest.TestCase):
    def probe(self, pool, model="nano"):
        with patch.object(receipts, "http_get_json", side_effect=[
            {"status": "ok", "sessions": 8, "context": 524288, "sampling_defaults": {"min_p": 0.005}},
            {"crucible_version": "0.51.2", "data": [{"id": "nano"}]}, pool,
        ]) as fetch:
            receipt = receipts.build_receipt({
                "base_url": "http://host:1234/v1", "model": model, "sampling": {},
            })
        fetch.assert_called_with("http://host:1234/v1/crucible/kv-pool", timeout=10)
        return receipt

    def test_version_and_pool(self):
        pool = {"supported": True, "pages": {"total_pages": 2048}}
        receipt = self.probe(pool)
        self.assertEqual(receipt["prompt_cache"], pool)
        self.assertEqual(receipts.check_receipt(receipt, expect_version="0.51.2"), [])

    def test_recovery_rejects_changed_server_defaults(self):
        original = self.probe({"supported": True, "pages": {"total_pages": 2048}})
        live = original | {"health": original["health"] | {"sampling_defaults": {"min_p": 0.1}}}
        self.assertEqual(receipts.check_recovery_receipt(live, original),
                         ["live sampling_defaults differs from the original run"])

    def test_unsupported_pool(self):
        receipt = self.probe({"supported": False})
        self.assertTrue(receipt["cache_error"])

    def test_wrong_model_on_shared_port(self):
        receipt = self.probe({"supported": True, "pages": {"total_pages": 2048}}, "other")
        self.assertIn("configured model is not served by the live endpoint",
                      receipts.check_receipt(receipt))


class TestCanaryPayload(unittest.TestCase):
    def test_sampling_passthrough(self):
        p = smoke.build_canary_payload(
            "m", {"temperature": 1.0, "top_p": 0.95, "reasoning_effort": "xhigh"}
        )
        self.assertEqual(p["temperature"], 1.0)
        self.assertEqual(p["top_p"], 0.95)
        self.assertEqual(p["reasoning_effort"], "xhigh")
        self.assertIs(p["stream"], False)

    def test_preserve_thinking_to_chat_template_kwargs(self):
        p = smoke.build_canary_payload("m", {"preserve_thinking": True})
        self.assertEqual(p["chat_template_kwargs"], {"preserve_thinking": True})
        self.assertNotIn("preserve_thinking", p)

    def test_unknown_keys_dropped(self):
        p = smoke.build_canary_payload("m", {"bogus": 1})
        self.assertNotIn("bogus", p)


class TestFixtureReceipt(unittest.TestCase):
    """Sanity: a receipt-shaped fixture parses the version the way health.json does."""

    def test_health_version_shape(self):
        self.assertEqual(receipts.health_version({"health": {"version": {"engine": "0.20.7"}}}), "0.20.7")


if __name__ == "__main__":
    unittest.main()
