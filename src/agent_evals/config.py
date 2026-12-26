"""Config loading and validation. JSON configs, stdlib only."""

import hashlib
import json
import math
import os
from pathlib import Path


class ConfigError(Exception):
    pass


SAMPLING_NUMERIC_KEYS = {
    "temperature",
    "top_p",
    "top_k",
    "min_p",
    "presence_penalty",
    "repetition_penalty",
    "max_tokens",
}

# halogen endpoint accepts none|minimal|low|medium|high|xhigh|max (measured 2026-11-07)
ALLOWED_REASONING_EFFORT = {
    "none",
    "minimal",
    "low",
    "medium",
    "high",
    "xhigh",
    "max",
}

MODEL_REQUIRED_KEYS = ("base_url", "model", "sampling")
BENCH_REQUIRED_KEYS = ("dataset", "templates", "protocol")
DEFAULT_AGENT = "mini-swe-agent"
BENCH_AGENTS = (DEFAULT_AGENT, "codex")
REPLAY_DEFAULTS = {"max_workers": 4, "reserve_mib": 4096, "wait_for_local_inference": True}
SYSTEM_REPLAY_CONFIG = Path("/etc/agent-evals/replay.json")


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError as e:
            raise ConfigError(f"{path}: invalid JSON: {e}") from e


def replay_settings():
    """Read host settings at launch, including from a pinned run directory."""
    home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    settings = REPLAY_DEFAULTS.copy()
    for path in (SYSTEM_REPLAY_CONFIG, home / "agent-evals/replay.json"):
        if not path.exists():
            continue
        values = load(path)
        if not isinstance(values, dict):
            raise ConfigError(f"{path}: expected a JSON object")
        for key, value in values.items():
            if key not in REPLAY_DEFAULTS:
                raise ConfigError(f"{path}: unknown replay setting {key!r}")
            if type(value) is not type(REPLAY_DEFAULTS[key]):
                raise ConfigError(f"{path}: invalid type for {key}")
            if key == "max_workers" and not 1 <= value <= 4:
                raise ConfigError(f"{path}: max_workers must be between 1 and 4")
            if key == "reserve_mib" and value < 0:
                raise ConfigError(f"{path}: reserve_mib must be nonnegative")
            settings[key] = value
    return settings


def validate_model_config(cfg):
    """Raise ConfigError unless cfg is a usable model config."""
    if not isinstance(cfg, dict):
        raise ConfigError("model config must be a JSON object")
    missing = [k for k in MODEL_REQUIRED_KEYS if k not in cfg]
    if missing:
        raise ConfigError(f"model config missing keys: {missing}")
    if not cfg["base_url"].startswith(("http://", "https://")):
        raise ConfigError("base_url must start with http(s)://")
    sampling = cfg["sampling"]
    if not isinstance(sampling, dict):
        raise ConfigError("sampling must be a JSON object")
    for key, val in sampling.items():
        if key == "reasoning_effort":
            if val not in ALLOWED_REASONING_EFFORT:
                raise ConfigError(
                    f"reasoning_effort {val!r} not in {sorted(ALLOWED_REASONING_EFFORT)}"
                )
            continue
        if key == "preserve_thinking":
            if not isinstance(val, bool):
                raise ConfigError("preserve_thinking must be a bool")
            continue
        if key not in SAMPLING_NUMERIC_KEYS:
            raise ConfigError(f"unknown sampling key {key!r}")
        if type(val) not in (int, float) or not math.isfinite(val):
            raise ConfigError(f"sampling.{key} must be a finite number")
        if key in ("top_k", "max_tokens") and type(val) is not int:
            raise ConfigError(f"sampling.{key} must be an integer")
        if key == "max_tokens" and val < 1:
            raise ConfigError("sampling.max_tokens must be positive")
    return cfg


def sampling_fingerprint(sampling):
    """Stable hash of the sampling block for receipts/comparisons."""
    canonical = json.dumps(sampling, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def resolve_model_id(cfg, served_models):
    """Return concrete model id; 'auto' picks the single served model."""
    if cfg["model"] != "auto":
        return cfg["model"]
    if not served_models:
        raise ConfigError("model=auto but endpoint served no models")
    return served_models[0]


def harbor_version(protocol):
    pin = protocol.get("harness_version", "")
    if pin.startswith("harbor=="):
        return pin.removeprefix("harbor==")


def benchmark_source(cfg):
    return {
        "dataset": cfg["dataset"],
        "dataset_revision": cfg.get("dataset_revision"),
        "official_repo_sha": cfg["protocol"].get("official_repo_sha"),
        "harbor_version": harbor_version(cfg["protocol"]),
    }


def validate_bench_config(cfg):
    if not isinstance(cfg, dict):
        raise ConfigError("benchmark config must be a JSON object")
    missing = [k for k in BENCH_REQUIRED_KEYS if k not in cfg]
    if missing:
        raise ConfigError(f"benchmark config missing keys: {missing}")
    proto = cfg["protocol"]
    if proto.get("agent", DEFAULT_AGENT) not in BENCH_AGENTS:
        raise ConfigError(f"protocol.agent must be one of {', '.join(BENCH_AGENTS)}")
    if not isinstance(proto.get("trials"), int) or proto["trials"] <= 0:
        raise ConfigError("protocol.trials must be a positive int")
    task_memory = proto.get("task_memory_mb", {})
    if not isinstance(task_memory, dict) or any(
        type(memory) is not int or memory <= 0 for memory in task_memory.values()
    ):
        raise ConfigError("protocol.task_memory_mb must map task IDs to positive integers")
    tpls = cfg["templates"]
    for name in ("task_image",):
        if name not in tpls or not isinstance(tpls[name], str):
            raise ConfigError(f"templates.{name} required")
    return cfg
