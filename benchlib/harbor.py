"""Compatibility import for agent_evals.harbor."""

import sys

from agent_evals import harbor as _module

sys.modules[__name__] = _module
