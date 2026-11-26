"""Command template rendering for annotations only.

Harbor command construction lives in benchlib/harbor.py (single path); this
module only substitutes {snake_case} placeholders in small annotation
templates (task_image). Rendering fails loudly on unknown or missing
placeholders so a stale template can never silently produce a broken string.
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
