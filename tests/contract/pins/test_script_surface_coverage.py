"""Every tracked scripts/ and tools/ Python entrypoint stays classified and test-linked.

Why
---
``scripts/`` and ``tools/`` are executable surface. ``GATE_SCRIPT_FILES`` pins
the gate-critical set (a change moves ``root/gates.lock``), ``GATE_UNPINNED_DEV``
lists the explicitly reviewed development-only utilities, and
``GATE_R2_ALLOWLIST`` holds the ordinary non-gate source set. A new entrypoint
that joins none of them is unclassified: nobody decided whether changing it is
C0 by composition or routine work.

Classification alone is not coverage. A development-only entrypoint can rot
without a test noticing, so every tracked entrypoint must also be named by a
test (repository path, basename, or import) or be listed in
``REFERENCE_EXCEPTIONS`` with the reason it is not. The exception set is exact
and every entry must still be unreferenced, so it cannot grow silently or hide
a script that tests now cover.

The guard itself lives under ``tests/contract/pins/``, a real collected tier;
``tests/contract/test_test_tree_policy.py`` keeps the flat-tree baseline at
zero.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import unittest
from pathlib import Path

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
TESTS = REPO / "tests"
GATE = REPO / "scripts" / "check_trust_policy.py"
GIT = ("git", "-c", "core.autocrlf=false")
ENTRYPOINT_PATTERNS = (
    "scripts/*.py",
    "scripts/**/*.py",
    "tools/*.py",
    "tools/**/*.py",
)
CLASSIFICATION_SETS = (
    "GATE_SCRIPT_FILES",
    "GATE_R2_ALLOWLIST",
    "GATE_UNPINNED_DEV",
)

# Pre-existing gaps, not a general allowlist. Each entry names a tracked
# entrypoint that no test references directly today and records why. Adding an
# entry here requires the same review as weakening any other guard; removing it
# is required as soon as a test names the file.
REFERENCE_EXCEPTIONS = {
    "scripts/shadow.py": (
        "Pre-existing gap: a thin CLI wrapper over "
        "change_harness.policy.evaluate_git that no test invokes directly. "
        "The evaluator it delegates to is covered, but this entrypoint is not."
    ),
    "tools/preflight.py": (
        "Pre-existing gap: a developer pre-push runner that itself runs "
        "unittest discovery; invoking it from the suite would recursively run "
        "the suite."
    ),
}


def load_gate_module():
    """Load ``scripts/check_trust_policy.py`` without writing bytecode."""

    spec = importlib.util.spec_from_file_location(
        "check_trust_policy_script_surface", GATE
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load gate module from {GATE}")
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def tracked_entrypoints() -> list[str]:
    """Return tracked Python files under ``scripts/`` and ``tools/``.

    Git is the source of truth because only tracked files can be merged and
    executed by CI. A copied tree without git history falls back to a
    fail-closed glob over the same patterns.
    """

    try:
        result = subprocess.run(
            [*GIT, "-C", str(REPO), "ls-files", "-z", "--", *ENTRYPOINT_PATTERNS],
            capture_output=True,
            check=False,
        )
    except OSError:
        result = None
    if result is not None and result.returncode == 0:
        return sorted(
            item
            for item in result.stdout.decode("utf-8", "surrogateescape").split("\0")
            if item
        )
    return sorted(
        {
            path.relative_to(REPO).as_posix()
            for pattern in ENTRYPOINT_PATTERNS
            for path in REPO.glob(pattern)
            if path.is_file()
        }
    )


def reference_corpus() -> dict[Path, str]:
    """Return test-tree sources that can name an entrypoint.

    This module is excluded: its exception ledger names the exact paths it
    documents, and counting those strings as test references would let the
    exceptions satisfy the rule they document. The service test tree is
    included because it is also a test consumer of repository surface.
    """

    excluded = Path(__file__).resolve()
    corpus: dict[Path, str] = {}
    for root in (TESTS, REPO / "services" / "control-plane" / "tests"):
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.py")):
            if path.resolve() == excluded:
                continue
            corpus[path] = path.read_text(encoding="utf-8", errors="replace")
    return corpus


def names_entrypoint(relative: str, corpus: dict[Path, str]) -> bool:
    """Whether a test source directly names an entrypoint.

    A direct reference is the repository path, the ``.py`` basename, or an
    import of the module stem. Substring matches inside a different filename
    are rejected (``opa_shadow.py`` does not name ``shadow.py``).
    """

    basename = relative.rsplit("/", 1)[-1]
    stem = basename[: -len(".py")]
    path_pattern = re.compile(
        rf"(?<![\w./-]){re.escape(relative)}(?![\w./-])"
    )
    name_pattern = re.compile(rf"(?<![\w.-]){re.escape(basename)}(?![\w.-])")
    import_pattern = re.compile(
        rf"^[ \t]*(?:from[ \t]+{re.escape(stem)}[ \t]+import\b"
        rf"|import[ \t]+{re.escape(stem)}\b)",
        re.MULTILINE,
    )
    return any(
        path_pattern.search(text)
        or name_pattern.search(text)
        or import_pattern.search(text)
        for text in corpus.values()
    )


class ScriptSurfaceCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.module = load_gate_module()
        cls.entrypoints = tracked_entrypoints()
        cls.corpus = reference_corpus()
        cls.classified = {
            name: set(getattr(cls.module, name)) for name in CLASSIFICATION_SETS
        }

    def owners(self, relative: str) -> list[str]:
        return [
            name for name, values in self.classified.items() if relative in values
        ]

    def test_every_tracked_entrypoint_is_classified_exactly_once(self) -> None:
        self.assertTrue(
            self.entrypoints,
            "no tracked Python entrypoints under scripts/ or tools/ were found",
        )
        unclassified: list[str] = []
        ambiguous: list[str] = []
        for relative in self.entrypoints:
            owners = self.owners(relative)
            if not owners:
                unclassified.append(relative)
            elif len(owners) > 1:
                ambiguous.append(f"{relative}: {', '.join(owners)}")
        self.assertEqual(
            unclassified,
            [],
            "tracked entrypoints are in none of GATE_SCRIPT_FILES, "
            "GATE_R2_ALLOWLIST, or GATE_UNPINNED_DEV: "
            + ", ".join(unclassified),
        )
        self.assertEqual(
            ambiguous,
            [],
            "tracked entrypoints are classified in more than one reviewed set: "
            + "; ".join(ambiguous),
        )

    def test_every_tracked_entrypoint_is_test_linked_or_documented(self) -> None:
        missing: list[str] = []
        for relative in self.entrypoints:
            if names_entrypoint(relative, self.corpus):
                continue
            if REFERENCE_EXCEPTIONS.get(relative, "").strip():
                continue
            missing.append(relative)
        self.assertEqual(
            missing,
            [],
            "tracked entrypoints have no direct test reference (repository "
            "path, basename, or import) and no documented exception: "
            + ", ".join(missing),
        )

    def test_documented_exceptions_are_narrow_and_not_stale(self) -> None:
        self.assertTrue(
            REFERENCE_EXCEPTIONS,
            "the exception ledger is documented, not an implicit bypass",
        )
        for relative, reason in REFERENCE_EXCEPTIONS.items():
            with self.subTest(relative=relative):
                self.assertIn(
                    relative,
                    self.entrypoints,
                    "an exception must name a tracked scripts/ or tools/ "
                    "Python entrypoint",
                )
                self.assertTrue(reason.strip(), "an exception needs a reason")
                self.assertEqual(
                    len(self.owners(relative)),
                    1,
                    "an excepted entrypoint must still be classified exactly once",
                )
                self.assertFalse(
                    names_entrypoint(relative, self.corpus),
                    "stale exception: a test now references this entrypoint; "
                    "remove the exception instead of hiding the reference",
                )


class GuardPlacementTests(unittest.TestCase):
    def test_guard_is_tiered_and_adds_no_flat_test(self) -> None:
        path = Path(__file__).resolve()
        relative = path.relative_to(REPO)
        self.assertEqual(
            relative.parts[:3],
            ("tests", "contract", "pins"),
            "the guard must live in a collected test tier",
        )
        self.assertTrue(
            (path.parent / "__init__.py").is_file(),
            "the guard's tier must be an importable test package",
        )
        self.assertFalse(
            (TESTS / path.name).exists(),
            "the guard must not also exist as a flat tests/ module",
        )


if __name__ == "__main__":
    unittest.main()
