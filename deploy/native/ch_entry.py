"""PyInstaller entry point for the native ``ch`` executable.

The console script in ``pyproject.toml`` and this file call the same
``change_harness.cli.main``. ``multiprocessing.freeze_support()`` is required on
Windows when a frozen process starts a child interpreter; it is harmless on
Linux and macOS.
"""

from __future__ import annotations

import multiprocessing

from change_harness.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
