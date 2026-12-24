"""Endpoint receipts: snapshot live settings before a run. GET-only here;
the smoke chat call lives in smoke_probe.py so receipts stay side-effect-free
(apart from read requests)."""

import json
import urllib.request

from . import config as config_mod

USER_AGENT = "agent-evals/0.1 (+local)"
GLIMMER_MODEL = "muse-glimmer-1.5-30b"


def http_get_text(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


def http_get_json(url, timeout=10):
    return json.loads(http_get_text(url, timeout=timeout))


def api_base_to_root(base_url):
    """http://host:1234/v1 -> http://host:1234"""
    base = base_url.rstrip("/")
    if base.endswith("/v1"):
        base = base[: -len("/v1")]
    return base


def tolerant_get(url, timeout=10, *, fetch=None):
    try:
        return (fetch or http_get_json)(url, timeout=timeout), None
    except (OSError, ValueError) as e:
        return None, f"{type(e).__name__}: {e}"


def _gufo_settings(url, timeout):
    """Gufo's /health only reports status. Read recovery settings from /props."""
    props = http_get_json(url, timeout=timeout)
    try:
        build = props["build_info"]
        if not isinstance(build, str) or not build.strip():
            raise ValueError("Gufo /props missing build version")
        settings = props["default_generation_settings"]
        return {
            "service": "gufo",
            "version": build.split()[0],
            "build_info": build,
            "sessions": props["total_slots"],
            "context": settings["n_ctx"],
            "sampling_defaults": settings["params"],
        }
    except (KeyError, TypeError) as exc:
        raise ValueError("invalid Gufo /props") from exc


def _gufo_cache(url, timeout):
    """Read Gufo's two unlabeled token counters from Prometheus text."""
    keys = {"gufo_prefix_cache_queries_total", "gufo_prefix_cache_hits_total"}
    counters = {}
    for line in http_get_text(url, timeout=timeout).splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[0] in keys:
            counters[fields[0]] = int(fields[1])
    if counters.keys() != keys:
        raise ValueError("Gufo prefix cache counters unavailable")
    return counters


def _glimmer_cache(url, timeout):
    """Glimmer exposes its non-paged cache budget, but no pool counters."""
    identity = http_get_json(url, timeout=timeout)
    try:
        model = identity["model"]
        flags = identity["effective_runtime_flags"]
        budget = flags["conversation_cache_mib"]
        if (model["arch"] != "muse_glimmer" or model["id"] != GLIMMER_MODEL
                or flags["paged_kv_pool"] is not False or type(budget) is not int or budget < 0):
            raise ValueError("unexpected Glimmer cache configuration")
        return {"kv_pool_supported": False, "conversation_cache_mib": budget}
    except (TypeError, KeyError) as exc:
        raise ValueError("invalid Crucible identity") from exc


def build_receipt(model_cfg, timeout=10):
    """Probe /health, /v1/models, and cache counters, recording any errors."""
    root = api_base_to_root(model_cfg["base_url"])
    health, health_err = tolerant_get(f"{root}/health", timeout)
    models, models_err = tolerant_get(f"{root}/v1/models", timeout)
    entries = models.get("data", []) if isinstance(models, dict) else []
    crucible_version = models.get("crucible_version") if isinstance(models, dict) else None
    basalt_version = None
    if crucible_version:
        cache_source = "/v1/crucible/kv-pool"
        cache, cache_err = tolerant_get(f"{root}{cache_source}", timeout)
        pages = cache.get("pages") if isinstance(cache, dict) and cache.get("supported") else None
        if (model_cfg.get("model") == GLIMMER_MODEL
                and isinstance(cache, dict) and cache.get("supported") is False):
            cache_source = "/v1/identity"
            cache, cache_err = tolerant_get(f"{root}{cache_source}", timeout, fetch=_glimmer_cache)
        elif cache_err is None and not isinstance(pages, dict):
            cache_err = "Crucible KV pool counters unavailable"
    elif any(m.get("owned_by") == "gufo" for m in entries):
        settings, props_err = tolerant_get(f"{root}/props", timeout, fetch=_gufo_settings)
        health_err = health_err or props_err
        if isinstance(health, dict) and settings:
            health.update(settings)
        cache_source = "/metrics"
        cache, cache_err = tolerant_get(f"{root}{cache_source}", timeout, fetch=_gufo_cache)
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
    served = [m["id"] for m in entries if m.get("id")]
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
        problems.append(f"health probe failed: {receipt['health_error']}")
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
    if original.get("cache_source") == "/v1/identity" and live.get("prompt_cache") != original["prompt_cache"]:
        problems.append("live conversation cache differs from the original run")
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
