"""Prove the selected modules are imported from the tree under test.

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
from change_harness.root import c0_approval
from change_harness.verification import permit as permit_module
from change_harness.verification import receipt as receipt_module
from change_harness.policy import roles as roles_module

MUTATION_ROOT_ENV = "CHANGE_HARNESS_MUTATION_ROOT"
WORKSPACE_MODULE = Path("src/change_harness/local_ui/workspace.py")
C0_APPROVAL_MODULE = Path("src/change_harness/root/c0_approval.py")
PERMIT_MODULE = Path("src/change_harness/verification/permit.py")
RECEIPT_MODULE = Path("src/change_harness/verification/receipt.py")
ROLES_MODULE = Path("src/change_harness/policy/roles.py")


class MutationImportProvenanceTests(unittest.TestCase):
    def test_selected_module_imports_from_the_mutated_tree(self) -> None:
        declared_root = os.environ.get(MUTATION_ROOT_ENV)
        for module, relative in (
            (workspace, WORKSPACE_MODULE),
            (c0_approval, C0_APPROVAL_MODULE),
            (permit_module, PERMIT_MODULE),
            (receipt_module, RECEIPT_MODULE),
            (roles_module, ROLES_MODULE),
        ):
            expected = Path(__file__).resolve().parents[2] / relative
            imported = Path(module.__file__).resolve()
            if declared_root:
                self.assertTrue(
                    imported.is_relative_to(Path(declared_root).resolve()),
                    f"{imported} is outside the declared mutation root {declared_root}",
                )
            self.assertEqual(
                imported,
                expected,
                f"{relative} tests must import the source beside the test file "
                f"({expected}), not {imported}",
            )


if __name__ == "__main__":
    unittest.main()
