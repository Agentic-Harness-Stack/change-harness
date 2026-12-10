"""Shared paths for the control-plane service tests.

The service tests live below the service package, so the flat suite's
``Path(__file__).resolve().parents[1]`` arithmetic points at the service root,
not the repository root. Resolve the repository from this fixed location and
put the core and service packages on ``sys.path`` before a test imports them.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SERVICE_ROOT = REPO_ROOT / "services" / "control-plane"
SERVICE_SRC = SERVICE_ROOT / "src"
TESTS_ROOT = SERVICE_ROOT / "tests"

for entry in (str(SERVICE_SRC), str(REPO_ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)
