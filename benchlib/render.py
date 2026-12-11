"""Compatibility import for agent_evals.render."""

import sys

from agent_evals import render as _module

sys.modules[__name__] = _module
