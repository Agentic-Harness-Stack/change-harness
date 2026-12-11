"""The sentences a document rests on must be asserted, not trusted.

Why this exists (#562)
----------------------
Merging #561 rewrote the ``externally_satisfied`` block of
``docs/design/verification/verification-profile.md``.  Before the merge the block said, in
plain words, *why* ``docs`` is declared external:

    Here ``docs`` is declared because ``verdict.yml`` never runs
    ``make validate`` (grep: 0 occurrences); ...

After the merge that sentence had become:

    Here ``docs`` is declared because ``verdict.yml`` never runs ``make
    validate`` ...

with the reason's second half moved onto a line that began ``**It excuses a
missing result, and only a missing result.**`` -- so an indented block, a
quote or a bullet that rests on that sentence could be lifted away without
noticing.  Every test stayed green, because the tests exercised the mechanism,
not the prose that says why the mechanism exists.

These tests are deliberately small and line-addressable: each one asserts the
specific claim, reading the document as text.  They are not a prose linter --
they are the handful of facts whose loss would make the surrounding section
wrong.

If a rewrite legitimately moves one, update both the assertion and the claim.
Do not delete the test to make the document pass.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import re
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
DOC = REPO_ROOT / "docs" / "design" / "verification" / "verification-profile.md"


def _text() -> str:
    return DOC.read_text(encoding="utf-8")


def _reflowed() -> str:
    """The document with line wraps removed, so a paragraph is one string."""
    return re.sub(r"\s+", " ", _text())


class TheDocsPhaseParagraphStillNamesItsSources(unittest.TestCase):
    """The paragraph after the example block: the four facts the example rests on."""

    def test_it_says_why_docs_is_declared_external(self):
        text = _reflowed()
        self.assertIn(
            "Here `docs` is declared because `verdict.yml` never runs `make validate`",
            text,
            "The docs phase is declared external because verdict.yml never runs make validate. "
            "Without that sentence a reader cannot tell why docs is exempt, and the declaration "
            "looks arbitrary.",
        )

    def test_it_names_the_ci_step_that_actually_runs_the_tests(self):
        text = _reflowed()
        self.assertIn("`Schema tests` step", text)
        self.assertIn("discover -s tests -v", text)
        self.assertIn("`tests.contract.schemas.test_schemas`", text)

    def test_it_names_the_phase_that_is_declared(self):
        text = _text()
        self.assertIn('"externally_satisfied": ["docs"]', text)
        self.assertIn("lists `docs` under `externally_satisfied`", _reflowed())


class TheRaisedErrorsAreQuotedVerbatim(unittest.TestCase):
    """Two refusals the loader really produces, quoted in full."""

    def test_the_tests_refusal_is_the_exact_message_the_loader_raises(self):
        self.assertIn(
            "phase 'tests' can never be externally satisfied: "
            "tests are the merge authority",
            _reflowed(),
        )

    def test_the_empty_authority_refusal_is_the_exact_message_the_loader_raises(self):
        self.assertIn(
            "ValueError: risk R0 requires only externally_satisfied phases "
            "['docs', 'static']: nothing would be verified",
            _reflowed(),
        )


class TheByteLockParagraphStillSaysWhatItLocks(unittest.TestCase):
    """The two digest lists, and the sentence that narrows the claim."""

    def test_it_names_both_digest_lists(self):
        text = _reflowed()
        self.assertIn("gate_scripts_digest", text)
        self.assertIn("gate_workflows_digest", text)

    def test_it_says_which_file_is_in_which_list(self):
        text = _reflowed()
        self.assertIn(
            "`profiles/change-harness.json` is in `GATE_SCRIPT_FILES`",
            text,
            "The paragraph must say which file is pinned by which digest.",
        )
        self.assertIn(
            "`.github/workflows/ci.yml` is in `GATE_WORKFLOW_FILES`",
            text,
            "The paragraph must say which file is pinned by which digest.",
        )

    def test_it_still_says_the_lock_is_weaker_than_a_relationship_lock(self):
        text = _reflowed()
        self.assertIn(
            "That is a **byte** lock, not a supply-relationship lock",
            text,
        )
