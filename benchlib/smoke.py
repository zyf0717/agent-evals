"""Single canary chat request against the configured endpoint.

Verifies: API reachability, model id, sampling passthrough, thinking blocks,
reasoning_effort effect (reasoning_content present when effort != none).
Kept separate from receipts so 'read the settings' and 'spend tokens' stay
different verbs.
"""

import json
import time
import urllib.request

from .receipts import api_base_to_root

CANARY_PROMPT = "Reply with exactly the word: present"


def build_canary_payload(model, sampling, prompt=CANARY_PROMPT, max_tokens=4096):
    # Budget must outlive the thinking block: a 64-token canary at xhigh exhausts
    # max_tokens inside reasoning_content and returns empty content -- a false-
    # negative smoke, proven on strata 2026-12-05/06. 4096 clears short-thinking
    # canaries on every ladder level.
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "max_tokens": max_tokens,
    }
    for key in ("temperature", "top_p", "top_k", "min_p", "presence_penalty",
                "repetition_penalty"):
        if key in sampling:
            payload[key] = sampling[key]
    if "reasoning_effort" in sampling:
        payload["reasoning_effort"] = sampling["reasoning_effort"]
    if "preserve_thinking" in sampling:
        payload["chat_template_kwargs"] = {
            "preserve_thinking": sampling["preserve_thinking"]
        }
    return payload


def canary_chat(base_url, model, sampling, timeout=120):
    """One non-streaming chat completion. Returns dict summary or raises."""
    root = api_base_to_root(base_url)
    payload = build_canary_payload(model, sampling)
    req = urllib.request.Request(
        f"{root}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "agent-evals/0.1"},
        method="POST",
    )
    start = time.monotonic()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    elapsed = time.monotonic() - start
    choice = (body.get("choices") or [{}])[0]
    msg = choice.get("message", {})
    reasoning = msg.get("reasoning_content") or msg.get("reasoning") or ""
    return {
        "request_id": body.get("id"),
        "model": body.get("model"),
        "content": msg.get("content", ""),
        "reasoning_chars": len(reasoning),
        "finish_reason": choice.get("finish_reason"),
        "usage": body.get("usage"),
        "elapsed_s": round(elapsed, 2),
    }
