"""Command template rendering. Generation only — never executes anything.

Placeholders are {snake_case}. Rendering fails loudly on unknown or missing
placeholders so a stale template can never silently produce a broken command.
"""

import re

PLACEHOLDER_RE = re.compile(r"(?<!\{)\{([a-zA-Z_][a-zA-Z0-9_]*)\}(?!\})")


class RenderError(Exception):
    pass


def placeholders(tmpl):
    return sorted(set(PLACEHOLDER_RE.findall(tmpl)))


def render(tmpl, variables):
    """Substitute {var} for exactly the provided keys; error otherwise."""
    phs = set(placeholders(tmpl))
    keys = set(variables)
    missing = phs - keys
    if missing:
        raise RenderError(f"template placeholders missing vars: {sorted(missing)}")
    out = tmpl
    for key in sorted(keys, key=len, reverse=True):  # longest first: no prefix clobber
        out = out.replace("{" + key + "}", str(variables[key]))
    leftover = placeholders(out)
    if leftover:
        raise RenderError(f"placeholders survived rendering: {leftover}")
    return out


def render_entry(task_image_tmpl, run_tmpl, entry, model_cfg, bench_cfg):
    """Render (task_image, command) for one manifest entry."""
    resolved = model_cfg.get("resolved_model") or model_cfg["model"]
    if resolved == "auto":
        raise RenderError(
            "model not resolved — pass the settings receipt to the renderer "
            "(scripts/render_commands.py --receipt) so commands pin the exact "
            "served model id, not 'auto'"
        )
    effort = model_cfg.get("sampling", {}).get("reasoning_effort")
    if not effort:
        raise RenderError("model config lacks sampling.reasoning_effort")
    variables = {
        "base_url": model_cfg["base_url"],
        "model": resolved,
        "effort": effort,
        "api_key_env": model_cfg.get("api_key_env", "HALOGEN_API_KEY"),
        "instance_id": entry["task_id"],
        "output_dir": entry["output_dir"],
        "seed": entry["seed"],
        "turn_limit": bench_cfg["protocol"]["turn_limit"],
        "task_image_pattern_note": "set via TASK_IMAGE env",
    }
    task_image = render(task_image_tmpl, {"instance_id": entry["task_id"]})
    variables["task_image"] = task_image
    extra = bench_cfg.get("template_vars", {})
    for k, v in extra.items():
        variables[k] = v
    command = render(run_tmpl, variables)
    return task_image, command
