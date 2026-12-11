"""Compatibility import for agent_evals.smoke_probe."""

import sys

from agent_evals import smoke_probe as _module

sys.modules[__name__] = _module
