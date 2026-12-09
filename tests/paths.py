"""Repository-root resolution for the test suite.

``Path(__file__).resolve().parents[1]`` is only correct while every test module
is directly under ``tests/``. Test tiering adds a directory level, so path math
must come from one helper that finds the root by repository markers instead of
by the caller's depth.

The module is importable both ways the suite is run:

* ``python -m unittest tests.<module>`` imports it as ``tests.paths``;
* ``python -m unittest discover -s tests`` puts ``tests/`` on ``sys.path`` and
  imports it as ``paths``.
"""

from __future__ import annotations

from pathlib import Path

_ROOT_FILES = ("pyproject.toml", "policies/change-harness.policy.json")
_ROOT_DIRS = ("src", "tests")


def repo_root(start: str | Path | None = None) -> Path:
    """Return the repository root containing ``start``.

    ``start`` defaults to this file. The nearest ancestor that carries the
    packaging, policy, source, and test markers wins. Raising instead of
    falling back keeps a relocated test from silently scanning the wrong tree.
    """

    candidate = Path(start) if start is not None else Path(__file__)
    candidate = candidate.resolve()
    if candidate.is_file() or not candidate.exists():
        candidate = candidate.parent
    for parent in (candidate, *candidate.parents):
        files = all((parent / name).is_file() for name in _ROOT_FILES)
        dirs = all((parent / name).is_dir() for name in _ROOT_DIRS)
        if files and dirs:
            return parent
    raise RuntimeError(f"repository root markers not found above: {candidate}")


REPO_ROOT = repo_root()
TESTS_ROOT = REPO_ROOT / "tests"


def repo_path(*parts: str) -> Path:
    """Return ``parts`` joined under the repository root."""

    return REPO_ROOT.joinpath(*parts)
