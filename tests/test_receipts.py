import unittest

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
