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

import subprocess
from pathlib import Path
from typing import Sequence

# ``change-harness.yaml`` is the adopter's own config and names the repository
# directly; ``.git`` is the checkout marker every clone and worktree carries.
# In a linked worktree ``.git`` is a *file* (a gitdir pointer), so the test is
# "this name exists", never "this is a directory".
CONFIG_MARKER = "change-harness.yaml"
GIT_MARKER = ".git"
MARKERS: tuple[str, ...] = (CONFIG_MARKER, GIT_MARKER)


class RepoRootError(RuntimeError):
    """No repository root could be resolved."""


def _has_marker(directory: Path) -> bool:
    return any((directory / marker).exists() for marker in MARKERS)



def git_toplevel(root: Path | str) -> Path | None:
    """The toplevel git records for ``root``, or ``None`` when it is not a work tree.

    "The repository" that a nested module belongs to is a single fact, and git
    already stores it: a linked worktree's own "top" is the module directory
    while its toplevel is the repository that owns it. Reading it here keeps
    that fact in one place for the drafter. No git, or no work tree, means there
    is no second opinion and this returns ``None``.
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    out = proc.stdout.strip() if proc.returncode == 0 else ""
    if not out:
        return None
    return Path(out).resolve()


def drafter_scope(root: Path | str) -> tuple[Path, Path | None]:
    """Split a resolved root into (flag scope, draft identity).

    ``ch root policy`` must be *started* at the repository, so ``--root`` is
    judged against the resolved directory. The draft's identity is the toplevel
    that git records for it, so the tiers do not change with the directory the
    command was invoked from. The CLI and the equality test both call this, so
    the test cannot drift away from the code it guards.
    """
    resolved = Path(root).resolve()
    identity = git_toplevel(resolved)
    if identity is None or identity == resolved or not _has_marker(identity):
        return resolved, None
    return resolved, identity



NESTED_MODULE_DIRS = ("modules", "libs", "packages", "services", "apps", "crates")


def nested_module_root(resolved: Path, explicit: Path | str | None) -> Path | None:
    """The module repository a linked worktree belongs to, or ``None``.

    A linked worktree has its own ".git", so walking up stops at it and an
    inside-the-module command is correctly scoped there. Outside the module the
    only names for it are the ones its host uses, so a directory such as
    host/modules/payments is read as the module when it holds the marker and the
    host's layout puts it under a container directory. Nothing is guessed
    otherwise: an unrecognised layout returns ``None`` and the resolved root
    stands.
    """
    if explicit is not None:
        return None
    if resolved.parent.name not in NESTED_MODULE_DIRS:
        return None
    if not _has_marker(resolved):
        return None
    return resolved


def sole_nested_module(host: Path | str) -> Path | None:
    """The one module repository laid out under a container directory, if any.

    ``host/modules/payments`` is a name the host gives a module, so a command
    started at the host has no way to reach the module by walking. When exactly
    one such directory holds a repository marker the answer is unambiguous and
    is returned; two or more is a choice this code must not make, and is left to
    ``--root``.
    """
    base = Path(host)
    found: list[Path] = []
    for name in NESTED_MODULE_DIRS:
        container = base / name
        if not container.is_dir():
            continue
        for child in sorted(container.iterdir()):
            if child.is_dir() and _has_marker(child):
                found.append(child)
    return found[0] if len(found) == 1 else None


def resolve_root(
    start: Path | str | None = None,
    *,
    explicit: Path | str | None = None,
    required_for: str = "this command",
    markers: Sequence[str] = MARKERS,
) -> Path:
    """Return the resolved, absolute root directory for a command.

    ``explicit`` (from ``--root``) is honoured verbatim when it is a directory.
    The marker rule belongs to the *implicit* case: it exists so that ``cd`` into
    some unrelated directory does not silently become the repository. A path the
    user typed is already an instruction, and refusing it for lacking a marker
    would only make ``--root`` unusable in tests and in trees that are not check
    outs yet. Without ``explicit``, ``start`` (default: the current directory)
    and its ancestors are searched upward for a marker; none found is an error,
    never a silent fallback to ``start``.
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

def draft_identity(root: Path | str) -> Path | None:
    """The directory the drafter reads to decide scope, or `None`.

    A nested module's draft must not depend on which directory the drafter was
    *started* from: `root policy` reads its directory listing, so the scope of
    a module repo is defined by the toplevel marker git records, the same one
    `git rev-parse --show-toplevel` reports. When a root is not a git work
    tree (or git is missing) there is no second opinion and this returns
    `None`; callers then keep the behaviour they already run under.
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    out = proc.stdout.strip()
    if not out:
        return None
    return Path(out).resolve()
