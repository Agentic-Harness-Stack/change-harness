"""``python -m change_harness.cli`` entry point.

The console script declared in ``pyproject.toml``, the native entry module, and
this module entry all call the same ``change_harness.cli.main`` implementation,
so a checkout, an installed wheel, and a native bundle expose one command.
"""

from __future__ import annotations

from .main import main

if __name__ == "__main__":
    raise SystemExit(main())
