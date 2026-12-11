"""Compatibility import for agent_evals.receipts."""

import sys

from agent_evals import receipts as _module

sys.modules[__name__] = _module
