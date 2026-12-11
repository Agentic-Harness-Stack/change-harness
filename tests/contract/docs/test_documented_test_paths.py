"""Documented ``unittest`` targets must name modules that exist.

A test module that moves between tiers leaves every document that spelled out
its old dotted path silently wrong. Nothing else notices: the prose still
reads correctly, the file still exists under the new name, and the reader only
finds out when the pasted command dies with ``ModuleNotFoundError``. That is
what happened to the merger and publisher READMEs when the service tests moved
under ``tests/unit/services``.

This contract closes the loop from the other side. It looks for the two shapes
a reader can paste and expects to work:

* an invocation, ``python -m unittest <target>...``, including the multi-line
  form that continues with a trailing backslash;
* a backticked module name inside a Markdown table row, which is how the
  layout table names the test that covers a directory. Prose backticks are not
  scanned: design documents quote old module names while arguing about them.

It complements ``tests/contract/test_workflow_test_paths.py``, which guards
``.github/workflows/*.yml`` and ``profiles/*.json``. That check covers config;
this one covers the documentation a contributor copies from.

Each target is reduced to its module part -- ``module.Class.method`` still
imports ``module`` -- and that part must exist as a file or as a package
directory. ``discover`` is skipped: it takes a directory, so its ``-s tests``
argument is not a module.

Documents under ``FROZEN_PREFIXES`` record what was true on a date and are not
checked; see the comment on that constant. The residual this cannot close: a
page that carries a date and a status section freely claims to be a record, and
no mechanical check can tell a real one from a page written to pass. The
exemption raises the cost of the shortcut and makes it visible in review; it
does not make it impossible.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:  # pragma: no cover - flat discovery imports this module top-level
    from paths import repo_root  # type: ignore[no-redef]

import re
import unittest
from pathlib import Path

REPO = repo_root()

# ``python -m unittest tests.foo -v`` or ``python -m unittest \\\n tests.foo``.
# The trailing backslash is consumed so a continued command stays one match;
# without it the target list ends at the newline and the real targets on the
# following lines are never seen.
_INVOCATION = re.compile(r"-m\s+unittest\s+(?P<targets>(?:[^\n`|\\]|\\\s*\n)*)")

# ``| ... | `tests.foo` (what it covers) |`` in a Markdown table row. Scoped to
# rows only: a prose paragraph that backticks ``tests.foo`` while *discussing*
# the module is not a command the reader will paste, and design documents do
# that a lot (they argue about which test supplies a phase). Matching any
# backticked name anywhere would turn those arguments into false failures.
_TABLE_ROW = re.compile(r"^\s*\|.*$", re.MULTILINE)
_BACKTICKED_MODULE = re.compile(r"`(?P<module>tests(?:\.[A-Za-z_][A-Za-z0-9_]*)+)`")

_DOTTED = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")

# unittest flags that never take a value. Anything else starting with ``-`` is
# assumed to consume the next token (``-k pattern``, ``-s dir``, ``-t dir``), so
# a value that happens to look like a module is not mistaken for a target.
_VALUELESS_FLAGS = frozenset(
    {
        "-v",
        "--verbose",
        "-q",
        "--quiet",
        "-f",
        "--failfast",
        "-c",
        "--catch",
        "-b",
        "--buffer",
        "--locals",
        "--durations",
    }
)

# Directories whose Markdown is user-facing instructions. ``docs/`` carries the
# operations pages, ``services/`` the per-service READMEs, and the rest hold the
# notes a contributor is pointed at.
_SCAN_DIRS = (
    "docs",
    "services",
    "tools",
    "scripts",
    "spec",
    "examples",
    "gate",
    "templates",
    "integrations",
    "tests",
)
_SCAN_ROOT_FILES = ("README.md", "README.zh-CN.md", "CONTRIBUTING.md", "AGENTS.md")

# Records of what was true on a date. An audit run quotes the command it
# executed, and an ADR quotes the commands of its decision; rewriting either to
# today's paths would misrepresent the evidence rather than fix it.
#
# The exemption is by prefix because these directories are append-only
# archives: a new ADR or audit report is expected to be added, and each is
# dated evidence for the day it was written. Editing an archived record to keep
# this check green would be the actual defect.
#
# Prefix alone would be an escape hatch -- drop a new page into ``docs/adr/``
# and skip the check. ``FROZEN_DECLARES`` closes that: every document under a
# frozen prefix must carry the marker that makes it a record, so a page added
# only to dodge the check fails on the record test instead.
FROZEN_PREFIXES = (
    "docs/adr/",
    "docs/reviews/archive/",
    "docs/reports/audits/",
)

# What marks a document as a record of a point in time. The date is often only
# in the filename (``owner-c0-2026-12-10.md``), and the oldest ADRs carry no
# date at all -- they were written before the convention -- but every ADR does
# state its status. Both are accepted; what is rejected is a page with no date,
# no baseline and no status, which is what a page added only to dodge this
# check would look like.
_RECORD_MARKER = re.compile(
    r"\b(?:19|20)\d{2}-\d{2}-\d{2}\b"  # a date, in the body or the filename
    r"|Baseline:"  # the commit a measurement was taken against
    r"|^\s*##?\s*Status\b",  # an ADR-style status section
    re.MULTILINE,
)


def documents() -> list[Path]:
    found: list[Path] = []
    for name in _SCAN_ROOT_FILES:
        candidate = REPO / name
        if candidate.is_file():
            found.append(candidate)
    for directory in _SCAN_DIRS:
        root = REPO / directory
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.md")):
            if path.is_file():
                found.append(path)
    return found


def is_frozen(relative: str) -> bool:
    return any(relative.startswith(prefix) for prefix in FROZEN_PREFIXES)


def live_documents() -> list[Path]:
    """Documents whose commands are meant to still work today."""
    return [path for path in documents() if not is_frozen(path.relative_to(REPO).as_posix())]


def module_of(target: str) -> str | None:
    """The importable module part of a unittest target, or ``None``.

    ``tests.unit.foo.TestBar.test_baz`` imports ``tests.unit.foo``; the class
    and method are attributes, not path segments. Returning the full dotted
    string would look for a ``TestBar/`` directory and report a working command
    as broken.

    The split point is not decided by what happens to exist -- falling back to
    the longest resolving prefix would let every stale ``tests.x`` reduce to
    the ``tests`` package and pass. It is decided by what the target *claims*:
    a path segment is a package when the directory holds an ``__init__.py``, so
    the module is the last prefix whose next segment is not a package. A target
    whose second segment is already missing therefore keeps its full name and
    is reported.
    """
    parts = target.split(".")
    if len(parts) < 2 or parts[0] != "tests":
        return None
    if not (REPO / parts[0] / "__init__.py").is_file():
        return target
    # Walk package by package. A segment extends the module when it resolves to
    # a package directory (``__init__.py``) or a module file (``.py``). The
    # first segment that resolves to neither ends the importable part, and from
    # there on the target names attributes -- a class, then a method.
    module_end = 1
    for index in range(1, len(parts)):
        segment = REPO.joinpath(*parts[: index + 1])
        is_package = (segment / "__init__.py").is_file()
        is_module = segment.with_suffix(".py").is_file()
        if is_package or is_module:
            module_end = index + 1
            continue
        # The miss is either a stale module name or an attribute of the module
        # found so far. A module is a file, so the last segment that matched
        # must be a file for the miss to be an attribute; if the walk stopped on
        # a package directory the document is naming ``<package>.<missing>``,
        # which is exactly the moved-module case this check exists for.
        last = REPO.joinpath(*parts[:module_end]).with_suffix(".py")
        return ".".join(parts[:module_end]) if last.is_file() else ".".join(parts)
    return ".".join(parts[:module_end])


def _tokens(targets: str) -> list[str]:
    """Split a target list, dropping flags and the values they consume."""
    tokens: list[str] = []
    skip_next = False
    for token in targets.replace("\\\n", " ").split():
        if token == "\\":
            continue
        if skip_next:
            skip_next = False
            continue
        if token.startswith("-"):
            if token not in _VALUELESS_FLAGS:
                skip_next = True
            continue
        tokens.append(token)
    return tokens


def documented_targets(text: str) -> list[str]:
    """Return the modules a pasted command or table cell would import."""
    targets: list[str] = []
    for match in _INVOCATION.finditer(text):
        tokens = _tokens(match.group("targets"))
        if "discover" in tokens:
            continue
        for token in tokens:
            if _DOTTED.match(token) and token.split(".")[0] == "tests":
                targets.append(token)
    for row in _TABLE_ROW.findall(text):
        for match in _BACKTICKED_MODULE.finditer(row):
            targets.append(match.group("module"))
    return targets


def resolves(target: str) -> bool:
    """True when ``target`` names a module or package in the source tree."""
    base = REPO.joinpath(*target.split("."))
    if base.with_suffix(".py").is_file():
        return True
    return base.is_dir() and (base / "__init__.py").is_file()


def unresolved(document: Path) -> list[str]:
    """Targets in ``document`` whose module cannot be imported from the tree."""
    broken: list[str] = []
    for target in documented_targets(document.read_text(encoding="utf-8")):
        module = module_of(target)
        if module is None or resolves(module):
            continue
        broken.append(f"{document.relative_to(REPO).as_posix()}: {module}")
    return broken


class DocumentedTestPathTests(unittest.TestCase):
    def test_scan_finds_documents(self) -> None:
        # A guard on the scanner itself: a glob that silently matched nothing
        # would make every assertion below vacuously pass.
        self.assertGreater(len(documents()), 50)

    def test_frozen_prefixes_match_something(self) -> None:
        # An exemption that matches nothing has outlived its reason and should
        # be removed; keeping it would quietly widen the exclusion over time.
        for prefix in FROZEN_PREFIXES:
            with self.subTest(prefix=prefix):
                matched = [
                    path
                    for path in documents()
                    if path.relative_to(REPO).as_posix().startswith(prefix)
                ]
                self.assertTrue(matched, f"frozen prefix matched no document: {prefix}")

    def test_frozen_documents_are_actual_records(self) -> None:
        # The escape hatch this closes: adding a page under a frozen prefix to
        # keep its commands out of the check. A real record states the date or
        # baseline it was written against, so a page without one is not a
        # record and must not be exempt.
        offenders: list[str] = []
        for path in documents():
            relative = path.relative_to(REPO).as_posix()
            if not is_frozen(relative) or path.name == "README.md":
                continue
            # The date is frequently in the filename or in the dated audit
            # directory that owns the page, so both are searched with the body.
            relative = path.relative_to(REPO).as_posix()
            haystack = relative + "\n" + path.name + "\n" + path.read_text(encoding="utf-8")
            if not _RECORD_MARKER.search(haystack):
                offenders.append(relative)
        self.assertEqual(
            offenders,
            [],
            "documents under a frozen prefix must state a date or baseline",
        )

    def test_every_live_document_names_an_existing_module(self) -> None:
        broken: list[str] = []
        seen = 0
        for document in live_documents():
            found = documented_targets(document.read_text(encoding="utf-8"))
            seen += len(found)
            broken.extend(unresolved(document))
        self.assertGreater(seen, 0, "no unittest targets were found to check")
        self.assertEqual(
            broken,
            [],
            "these documents name a test module that no longer exists:\n  "
            + "\n  ".join(sorted(set(broken))),
        )

    def test_multi_line_invocation_is_fully_scanned(self) -> None:
        # The regression this guards: a continued command used to end at the
        # backslash, so its real targets were never looked at.
        text = "python3 -m unittest \\\n  tests.unit.gone \\\n  tests.contract.gone2 -q\n"
        self.assertEqual(documented_targets(text), ["tests.unit.gone", "tests.contract.gone2"])

    def test_table_cell_module_is_scanned(self) -> None:
        text = "| `spec/` | yes | `tests.test_gone` (covers it) |\n"
        self.assertEqual(documented_targets(text), ["tests.test_gone"])

    def test_class_and_method_targets_reduce_to_their_module(self) -> None:
        # Both of these are legal and run the whole module or one case.
        module = "tests.contract.docs.test_readme_contract"
        for target in (f"{module}.ReadmeContractTest", f"{module}.ReadmeContractTest.test_x"):
            with self.subTest(target=target):
                self.assertEqual(module_of(target), module)
                self.assertTrue(resolves(module_of(target) or ""))

    def test_flag_values_are_not_targets(self) -> None:
        text = "python3 -m unittest tests.unit.admission.test_verify -k tests.some_pattern -q\n"
        self.assertEqual(documented_targets(text), ["tests.unit.admission.test_verify"])

    def test_discover_is_skipped(self) -> None:
        text = "python3 -m unittest discover -s tests -t tests -v\n"
        self.assertEqual(documented_targets(text), [])

    def test_resolves_accepts_modules_and_packages(self) -> None:
        self.assertTrue(resolves("tests.contract.docs.test_readme_contract"))
        self.assertTrue(resolves("tests.contract.docs"))
        self.assertFalse(resolves("tests.test_readme_contract"))
        self.assertFalse(resolves("tests.no_such_module"))

    def test_a_stale_target_is_reported(self) -> None:
        # Negative control for the whole pipeline: a document that names a
        # module which does not exist must produce a report naming that module,
        # so a green run cannot mean "the scanner found nothing to check".
        document = REPO / "docs/operations/gate/launch-gates.md"
        original = document.read_text(encoding="utf-8")
        self.assertEqual(unresolved(document), [])
        try:
            document.write_text(
                original + "\n```sh\npython3 -m unittest tests.test_gone_forever -q\n```\n",
                encoding="utf-8",
            )
            self.assertEqual(
                unresolved(document),
                ["docs/operations/gate/launch-gates.md: tests.test_gone_forever"],
            )
        finally:
            document.write_text(original, encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
