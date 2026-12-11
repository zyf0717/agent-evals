#!/usr/bin/env python3
"""Compatibility entry point for agent_evals.verify_recovery."""

import sys
from pathlib import Path

checkout = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(checkout / "src"))

from agent_evals import verify_recovery as _module

if __name__ == "__main__":
    raise SystemExit(_module.main(workspace=checkout))

sys.modules[__name__] = _module
