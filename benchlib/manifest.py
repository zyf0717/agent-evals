"""Compatibility import for agent_evals.manifest."""

import sys

from agent_evals import manifest as _module

sys.modules[__name__] = _module
