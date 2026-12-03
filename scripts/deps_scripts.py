"""Where an isolated dependency prefix puts its executables.

The evidence run and the verdict run must hand the child the same PATH entries,
or the same test skips in one and runs in the other. That is exactly what
happened: `ci_evidence.py` prepended `<deps>/bin` and `<deps>/Scripts` and cited
`trusted_tests.py` as doing the same, while `trusted_tests.py` prepends nothing.
Both call this instead, so the two cannot drift apart again.

Two shapes have to be answered, and only one of them is a layout question:

* `pip install --target` records console scripts in the target's own
  `bin/` (POSIX) or `Scripts/` (Windows) - but only when those directories are
  freshly created. A self-hosted runner keeps its temp directory between runs,
  so a stale empty `bin/` from an earlier install survives, pip reports
  "target directory already exists", and the new script lands at the target
  root instead. `is_dir()` alone therefore answers "did a directory exist",
  not "is the tool here".
* The same runner may also carry a `bin/` that exists but holds none of the
  tools this install produced.

So the answer is the set of directories that actually contain an executable,
in the order they should be searched, with the target root last: a root-level
script is the stale-directory symptom, not the normal case.
"""

from __future__ import annotations

from pathlib import Path

# Directories `pip --target` uses for console scripts, per platform.
_SCRIPT_DIRS = ("bin", "Scripts")


def script_dirs_for(deps_dir: Path) -> list[str]:
    """Return the deps directories that hold at least one executable.

    The target root is included only when a script landed there, which happens
    when a stale ``bin/``/``Scripts/`` made pip bail on the normal location.
    An empty list means the prefix holds no runnable tool at all: a library-only
    dependency set. Callers still put the prefix on PYTHONPATH and simply leave
    PATH alone; a tool a test needs and cannot find then shows up as a skip,
    which the zero-skip rule fails by name.
    """

    if not deps_dir.is_dir():
        return []

    found: list[str] = []
    root_has_script = False
    for child in sorted(deps_dir.iterdir()):
        if not child.is_dir() or child.name.startswith((".", "_")):
            continue
        if child.name in _SCRIPT_DIRS:
            if _has_executable(child):
                found.append(str(child))
        elif child.name.endswith(".dist-info"):
            continue
    # A root-level script is a file (POSIX) or an .exe (Windows); anything else
    # at the root is a package directory and never a PATH entry.
    for child in deps_dir.iterdir():
        if child.is_file() and _looks_executable(child):
            root_has_script = True
            break
    if root_has_script:
        found.append(str(deps_dir))
    return found


def _has_executable(directory: Path) -> bool:
    for child in directory.iterdir():
        if child.is_file() and _looks_executable(child):
            return True
    return False


def _looks_executable(path: Path) -> bool:
    return path.suffix.lower() in {".exe", ".bat", ".cmd"} or path.suffix == ""
