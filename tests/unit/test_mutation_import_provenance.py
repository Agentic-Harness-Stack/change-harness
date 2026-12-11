"""Prove the selected module is imported from the tree under test.

A mutation run is worthless when the tests exercise the checkout (or an
installed wheel) instead of the generated ``mutants/`` tree: every mutant then
looks like a survivor. This guard ties the import to the test file's own tree,
so a copied ``mutants/tests`` suite must import ``mutants/src``.

The environment check closes the other half of the gap: a run that keeps the
original tests and points ``CHANGE_HARNESS_MUTATION_ROOT`` at ``mutants/`` must
still import the module from that root, not from the repository.
"""

from __future__ import annotations

import os
import unittest
from pathlib import Path

from change_harness.local_ui import workspace

MUTATION_ROOT_ENV = "CHANGE_HARNESS_MUTATION_ROOT"
WORKSPACE_MODULE = Path("src/change_harness/local_ui/workspace.py")


class MutationImportProvenanceTests(unittest.TestCase):
    def test_selected_module_imports_from_the_mutated_tree(self) -> None:
        expected = Path(__file__).resolve().parents[2] / WORKSPACE_MODULE
        imported = Path(workspace.__file__).resolve()

        declared_root = os.environ.get(MUTATION_ROOT_ENV)
        if declared_root:
            self.assertTrue(
                imported.is_relative_to(Path(declared_root).resolve()),
                f"{imported} is outside the declared mutation root {declared_root}",
            )

        self.assertEqual(
            imported,
            expected,
            "workspace tests must import the source beside the test file "
            f"({expected}), not {imported}",
        )


if __name__ == "__main__":
    unittest.main()
