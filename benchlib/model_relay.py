"""Compatibility import for agent_evals.model_relay."""

import sys

from agent_evals import model_relay as _module

sys.modules[__name__] = _module
