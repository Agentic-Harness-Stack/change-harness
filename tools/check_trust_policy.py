#!/usr/bin/env python3
"""Run scripts/check_trust_policy.py from a source checkout.

The gate script imports ``change_harness`` from ``src``; this wrapper adds the
source paths without requiring a ``PYTHONPATH`` assignment in the Makefile. An
installed deployment still uses the gate script directly.
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for entry in (REPO / "scripts", REPO / "src"):
    text = str(entry)
    if text not in sys.path:
        sys.path.insert(0, text)

TARGET = REPO / "scripts" / "check_trust_policy.py"
sys.argv = [str(TARGET), *sys.argv[1:]]
runpy.run_path(str(TARGET), run_name="__main__")
