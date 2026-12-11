"""Compatibility imports for the original benchlib package."""

import sys
from pathlib import Path

# Support the original stdlib-only checkout workflow without an install.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
