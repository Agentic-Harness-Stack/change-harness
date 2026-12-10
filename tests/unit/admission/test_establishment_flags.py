"""The CLI flags that enable the establishment path, and their safety property.

Wiring the classifier was inert on purpose: the caller never supplied a head tree
or an owner, so it declined to judge and every verdict stayed unchanged. These
flags are what turn it on, which makes one property load-bearing:

    absent flags must leave every existing outcome byte-identical.

A defaulted head tree would be worse than no feature. If `--head-tree` fell back
to the base tree, the classifier would compare a change against itself, find no
difference, and classify almost anything as a no-op admission.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from change_harness import cli  # noqa: E402

C0 = {"risk_class": "C0"}
R1 = {"risk_class": "R1"}


def arguments(**over):
    base = dict(
        root_approval=None,
        root_approval_bundle=None,
        base_tree=None,
        root_key_id=None,
        root_public_key=Path("root/trustees.public.pem"),
        root_public_key_digest=None,
        root_approval_paths=[],
        root_approval_pr=None,
        root_approval_policy=None,
        root_approval_schema=None,
        lightweight_policy=None,
        gates=Path("root/gates.lock"),
        head_tree=None,
        establishment_owner=None,
        cosign="cosign",
    )
    base.update(over)
    return cli.argparse.Namespace(**base)


class EstablishmentFlagsTest(unittest.TestCase):
    def test_absent_flags_supply_none_for_a_c0_permit(self) -> None:
        inputs = cli._root_approval_inputs(arguments(), C0)

        self.assertIsNone(inputs["head_tree"],
                          "a default head tree would compare a change to itself")
        self.assertIsNone(inputs["establishment_owner"],
                          "a default owner would admit without an actor")

    def test_present_flags_arrive_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            head = Path(tmp) / "head"
            head.mkdir()

            inputs = cli._root_approval_inputs(
                arguments(head_tree=head, establishment_owner="owner"), C0)

        self.assertEqual(inputs["head_tree"], head)
        self.assertEqual(inputs["establishment_owner"], "owner")

    def test_a_non_c0_permit_carries_no_establishment_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            head = Path(tmp) / "head"
            head.mkdir()

            inputs = cli._root_approval_inputs(
                arguments(head_tree=head, establishment_owner="owner"), R1)

        self.assertEqual(inputs, {},
                         "a non-C0 permit must not carry establishment inputs")

    def test_the_parser_exposes_both_flags(self) -> None:
        import contextlib
        import io

        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            with self.assertRaises(SystemExit):
                cli.main(["consume"])

        usage = buffer.getvalue()
        self.assertIn("--head-tree", usage)
        self.assertIn("--establishment-owner", usage)


if __name__ == "__main__":
    unittest.main()
