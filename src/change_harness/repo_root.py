"""Locate the module root a command must operate on.

``ch onboard`` and ``ch root policy`` both read "the repository" from disk.
Letting each one answer that question with ``Path.cwd()`` makes "run from this
directory" mean "this directory *is* the repository", which is false the
moment the tree is a module inside a larger repo (``repo/scripts``,
``repo/src``...). The consequence is not cosmetic: ``root policy`` turns the
directory listing it reads into the adopter's risk tiers, so a draft taken from
``scripts/`` drops ``deploy/**`` and ``docs/**`` and demotes deploy changes to
``default_risk``.

So the root is resolved once, here, by one rule:

1. an explicit ``--root`` wins (it must still contain a marker, so a typo is
   refused instead of scanned);
2. otherwise walk up from the starting directory to the nearest ancestor that
   contains a repository marker — ``change-harness.yaml`` (the adopter's own
   config, preferred) or ``.git`` (a plain checkout);
3. if none is found, refuse. The caller prints the refusal and exits non-zero.

Treating the cwd as the root is exactly the failure this module exists to
prevent, so it is never a fallback.
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

# ``change-harness.yaml`` is the adopter's own config and names the repository
# directly; ``.git`` is the checkout marker every clone carries. Either is
# enough to call a directory a repository root.
CONFIG_MARKER = "change-harness.yaml"
GIT_MARKER = ".git"
MARKERS: tuple[str, ...] = (CONFIG_MARKER, GIT_MARKER)


class RepoRootError(RuntimeError):
    """No repository root could be resolved."""


def _has_marker(directory: Path) -> bool:
    return any((directory / marker).exists() for marker in MARKERS)


def resolve_root(
    start: Path | str | None = None,
    *,
    explicit: Path | str | None = None,
    required_for: str = "this command",
    markers: Sequence[str] = MARKERS,
) -> Path:
    """Return the resolved, absolute root directory for a command.

    ``explicit`` (from ``--root``) is honoured verbatim when it is a directory
    containing a marker. Without it, ``start`` (default: the current directory)
    and its ancestors are searched upward for one. Raises :class:`RepoRootError`
    naming what is missing rather than falling back to ``start``.
    """
    if explicit is not None:
        candidate = Path(explicit).expanduser()
        try:
            resolved = candidate.resolve(strict=True)
        except OSError as exc:
            raise RepoRootError(
                f"--root {explicit} does not exist or is not accessible: {exc}"
            ) from exc
        if not resolved.is_dir():
            raise RepoRootError(f"--root {explicit} is not a directory")
        if not any((resolved / marker).exists() for marker in markers):
            joined = " or ".join(markers)
            raise RepoRootError(
                f"--root {explicit} is not a repository root: no {joined} there"
            )
        return resolved

    origin = Path(start) if start is not None else Path.cwd()
    try:
        current = origin.resolve(strict=True)
    except OSError as exc:
        raise RepoRootError(
            f"cannot resolve {origin}: {exc}"
        ) from exc
    if not current.is_dir():
        raise RepoRootError(f"{origin} is not a directory")

    for directory in (current, *current.parents):
        if any((directory / marker).exists() for marker in markers):
            return directory

    joined = " or ".join(markers)
    raise RepoRootError(
        f"no repository root found above {current} (looked for {joined} in "
        f"{current} and its parents); {required_for} needs one — run it inside "
        "the repository or pass --root <dir>"
    )
