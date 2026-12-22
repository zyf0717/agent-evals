"""Endpoint receipts: snapshot live settings before a run. GET-only here;
the smoke chat call lives in smoke_probe.py so receipts stay side-effect-free
(apart from read requests)."""

import json
import urllib.error
import urllib.request

from . import config as config_mod

USER_AGENT = "agent-evals/0.1 (+local)"


def http_get_json(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def api_base_to_root(base_url):
    """http://host:1234/v1 -> http://host:1234"""
    base = base_url.rstrip("/")
    if base.endswith("/v1"):
        base = base[: -len("/v1")]
    return base


def tolerant_get(url, timeout=10):
    try:
        return http_get_json(url, timeout=timeout), None
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError,
            json.JSONDecodeError, ValueError) as e:
        return None, f"{type(e).__name__}: {e}"


def build_receipt(model_cfg, timeout=10):
    """Probe /health, /v1/models, and cache counters, recording any errors."""
    root = api_base_to_root(model_cfg["base_url"])
    health, health_err = tolerant_get(f"{root}/health", timeout)
    models, models_err = tolerant_get(f"{root}/v1/models", timeout)
    crucible_version = models.get("crucible_version") if isinstance(models, dict) else None
    basalt_version = None
    if crucible_version:
        cache_source = "/v1/crucible/kv-pool"
        cache, cache_err = tolerant_get(f"{root}{cache_source}", timeout)
        pages = cache.get("pages") if isinstance(cache, dict) and cache.get("supported") else None
        if cache_err is None and not isinstance(pages, dict):
            cache_err = "Crucible KV pool counters unavailable"
    elif isinstance(health, dict) and health.get("service") in ("strata", "basalt"):
        cache_source = "/metrics"
        metrics, cache_err = tolerant_get(f"{root}{cache_source}", timeout)
        basalt = health["service"] == "basalt"
        key = "conversation" if basalt else "conversation_cache"
        if not isinstance(metrics, dict):
            metrics = {}
        cache = metrics.get(key)
        if basalt:
            # Basalt moved the binary version out of the loaded engine after v0.10.0.
            for section in ("build", "engine"):
                info = metrics.get(section)
                if isinstance(info, dict) and info.get("version"):
                    basalt_version = info["version"]
                    break
        if cache_err is None and not isinstance(cache, dict):
            cache_err = f"/metrics missing {key} counters"
    else:
        cache_source = "/cache"
        cache, cache_err = tolerant_get(f"{root}{cache_source}", timeout)
    served = []
    if isinstance(models, dict):
        served = [m.get("id") for m in models.get("data", []) if m.get("id")]
    receipt = {
        "base_url": model_cfg["base_url"],
        "health": health,
        "health_error": health_err,
        "served_models": served,
        "models_error": models_err,
        "prompt_cache": cache,
        "cache_source": cache_source,
        "cache_error": cache_err,
        "sampling": model_cfg["sampling"],
        "sampling_fingerprint": config_mod.sampling_fingerprint(model_cfg["sampling"]),
    }
    if crucible_version:
        receipt["crucible_version"] = crucible_version
    if basalt_version:
        receipt["basalt_version"] = basalt_version
    if served:
        receipt["resolved_model"] = config_mod.resolve_model_id(model_cfg, served)
    return receipt


def health_version(receipt):
    """Read the version from Crucible models, Basalt metrics or server health."""
    if "crucible_version" in receipt:
        return receipt["crucible_version"]
    if "basalt_version" in receipt:
        return receipt["basalt_version"]
    health = receipt.get("health") or {}
    v = health.get("version")
    if isinstance(v, dict):
        return v.get("engine") or v.get("api")
    return v


def check_receipt(receipt, expect_version=None):
    """Return list of problems; empty means the endpoint looks benchmark-ready."""
    problems = []
    if receipt.get("health_error"):
        problems.append(f"health unreachable: {receipt['health_error']}")
    if receipt.get("models_error") or not receipt.get("served_models"):
        problems.append("no served models visible via /v1/models")
    elif receipt.get("resolved_model") and receipt["resolved_model"] not in receipt["served_models"]:
        problems.append("configured model is not served by the live endpoint")
    if receipt.get("cache_error"):
        problems.append("prompt-cache counters unreachable")
    if expect_version:
        got = health_version(receipt)
        if got != expect_version:
            problems.append(f"engine version {got!r} != expected {expect_version!r}")
    return problems


def check_recovery_receipt(live, original):
    """Check settings captured by both the original run and the recovery."""
    problems = check_receipt(live, health_version(original))
    for field in ("resolved_model", "sampling_fingerprint"):
        if live.get(field) != original.get(field):
            problems.append(f"{field} differs from the original run")
    for field in ("sampling", "sampling_defaults", "context", "max_context"):
        if (live.get("health") or {}).get(field) != (original.get("health") or {}).get(field):
            problems.append(f"live {field} differs from the original run")
    return problems


def write_receipt(receipt, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2, sort_keys=True)
        f.write("\n")
