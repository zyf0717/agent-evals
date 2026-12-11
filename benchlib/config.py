"""Compatibility import for agent_evals.config."""

import sys

from agent_evals import config as _module

sys.modules[__name__] = _module
