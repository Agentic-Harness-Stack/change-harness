"""``python -m change_harness`` entry point.

The console script declared in ``pyproject.toml`` and the frozen PyInstaller
bundle both use the same ``change_harness.cli.main`` callable. Keeping this
module as the module-entry alias means a checkout, an installed wheel, and a
native bundle expose the same command without a wrapper that could drift.
"""

from __future__ import annotations

from change_harness.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
