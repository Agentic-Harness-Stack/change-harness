"""Locate bundled data files and per-user state directories.

The same ``ch`` code runs in three layouts, and each one puts the reference
data (``policies/``, ``profiles/``, ``spec/``, ``scripts/``, ``root/``) in a
different place:

* a source checkout keeps them beside ``src/`` (``<repo>/policies``);
* an installed wheel ships them under ``<sysconfig data>/share/change-harness``;
* a frozen PyInstaller one-folder bundle keeps them beside the executable's
  runtime directory, which PyInstaller exposes as ``sys._MEIPASS``.

Resolving those paths in one module keeps every caller in agreement and makes
the frozen layout testable without building a binary. The frozen root is tried
before the checkout root because in a one-folder build ``__file__`` lives under
``_internal/change_harness``; ``parents[2]`` from there lands *above* the data
directory, not on it.

Per-user state and configuration also live here. The native packages must not
write beside the executable, so the Windows default is
``%LOCALAPPDATA%\\change-harness``; every other platform keeps the XDG
locations the local console already used (macOS native packaging is deferred).
``CHANGE_HARNESS_STATE`` and ``CHANGE_HARNESS_CONFIG`` remain explicit overrides.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Mapping

# Root of a frozen bundle's data files. PyInstaller sets both attributes; a
# hand-built launcher may set only ``frozen`` and point ``_MEIPASS`` at its
# payload directory.
DATA_ENV = "CHANGE_HARNESS_DATA"
SCRIPTS_ENV = "CHANGE_HARNESS_SCRIPTS"
STATE_ENV = "CHANGE_HARNESS_STATE"
CONFIG_ENV = "CHANGE_HARNESS_CONFIG"


def is_frozen() -> bool:
    """Whether this process is a PyInstaller bundle rather than source."""

    return bool(getattr(sys, "frozen", False))


def frozen_root() -> Path | None:
    """The runtime directory of a frozen bundle, or ``None`` in source mode."""

    if not is_frozen():
        return None
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(sys.executable).resolve().parent


def module_root(module_file: str | Path) -> Path:
    """The directory that holds ``src/`` for ``module_file``.

    Callers pass their own ``__file__`` so tests that patch it continue to
    exercise the resolver, and so a moved module follows its own layout.
    """

    return Path(module_file).resolve().parents[2]


def installed_share_root() -> Path | None:
    """``<prefix>/share/change-harness`` for an installed distribution."""

    try:
        import sysconfig

        return Path(sysconfig.get_path("data")) / "share" / "change-harness"
    except (ImportError, KeyError, TypeError):
        return None


def _dedupe(paths: list[Path]) -> tuple[Path, ...]:
    seen: set[str] = set()
    unique: list[Path] = []
    for path in paths:
        key = path.expanduser().as_posix()
        if key in seen:
            continue
        seen.add(key)
        unique.append(path.expanduser())
    return tuple(unique)


def data_roots(
    module_file: str | Path,
    environ: Mapping[str, str] | None = None,
) -> tuple[Path, ...]:
    """Candidate roots for bundled data, in priority order.

    ``CHANGE_HARNESS_DATA`` wins, then the frozen runtime, then the checkout
    beside ``module_file``, then the installed share directory. Missing
    candidates are kept: the caller's error message names every path it tried.
    """

    env = os.environ if environ is None else environ
    roots: list[Path] = []
    override = env.get(DATA_ENV)
    if override:
        roots.append(Path(override))
    frozen = frozen_root()
    if frozen is not None:
        roots.append(frozen)
    roots.append(module_root(module_file))
    share = installed_share_root()
    if share is not None:
        roots.append(share)
    return _dedupe(roots)


def locate_dir(
    name: str,
    *,
    module_file: str | Path,
    marker: str | None = None,
    environ: Mapping[str, str] | None = None,
    override: str | None = None,
) -> tuple[Path | None, list[Path]]:
    """Find a named data directory, returning the path and every candidate.

    A ``marker`` file proves the directory is the intended one (for example
    ``scripts/doctor.py``), so an unrelated directory with the same name is
    not mistaken for the payload. Without a marker any directory is accepted.
    """

    env = os.environ if environ is None else environ
    tried: list[Path] = []
    if override:
        tried.append(Path(override))
    tried.extend(root / name for root in data_roots(module_file, env))
    for candidate in tried:
        if marker is None:
            if candidate.is_dir():
                return candidate, tried
            continue
        if (candidate / marker).is_file():
            return candidate, tried
    return None, tried


def locate_file(
    relative: str,
    *,
    module_file: str | Path,
    environ: Mapping[str, str] | None = None,
) -> tuple[Path | None, list[Path]]:
    """Find a data file by its slash-separated path under a data root."""

    env = os.environ if environ is None else environ
    tried = [root / relative for root in data_roots(module_file, env)]
    for candidate in tried:
        if candidate.is_file():
            return candidate, tried
    return None, tried


def _platform(platform: str | None) -> str:
    return sys.platform if platform is None else platform


def _windows(platform: str | None) -> bool:
    return _platform(platform).startswith(("win", "cygwin", "msys"))


def state_home(
    environ: Mapping[str, str] | None = None,
    *,
    platform: str | None = None,
) -> Path:
    """Per-user state directory; native packages never write beside the exe."""

    env = os.environ if environ is None else environ
    override = env.get(STATE_ENV)
    if override:
        return Path(override).expanduser()
    if _windows(platform):
        local = env.get("LOCALAPPDATA") or env.get("APPDATA")
        if local:
            return Path(local).expanduser() / "change-harness"
        return Path.home() / "AppData" / "Local" / "change-harness"
    xdg = env.get("XDG_STATE_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "state"
    return base / "change-harness"


def config_home(
    environ: Mapping[str, str] | None = None,
    *,
    platform: str | None = None,
) -> Path:
    """Per-user configuration directory, outside the checkout and the exe."""

    env = os.environ if environ is None else environ
    override = env.get(CONFIG_ENV)
    if override:
        return Path(override).expanduser()
    if _windows(platform):
        local = env.get("LOCALAPPDATA") or env.get("APPDATA")
        if local:
            return Path(local).expanduser() / "change-harness"
        return Path.home() / "AppData" / "Local" / "change-harness"
    xdg = env.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "change-harness"


def default_store_path(
    environ: Mapping[str, str] | None = None,
) -> Path:
    """The native package's Remote UI SQLite path under the state directory."""

    return state_home(environ) / "control-plane.sqlite3"
