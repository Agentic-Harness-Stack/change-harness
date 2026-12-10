"""Regression guards for the C0 root-approval public-key digest.

Background (the bug this locks down):
``verdict.yml`` used to compute ``--root-public-key-digest`` with a
segment-blind ``awk '/^  public-key:/ {print $2}' root/gates.lock``. That
pattern matches the *first* two-space-indented ``public-key:`` line, which is
``schemas.public-key`` -- a JSON-schema digest, NOT the root signing key. The
two values coincidentally matched once, so the bug was invisible until the
schema pin changed, at which point ``cli._root_approval_inputs`` computed
``actual != public_key_digest``, dropped the verifier to ``None``, and every C0
root approval failed with "no trusted root key available" while the PR still
looked approved.

These tests make three things true:
1. The root public-key digest lives under ``root:`` as ``public_key_digest`` and
   equals the sha256 of the root signing key (single source of truth).
2. The segment-scoped reader in ``cli`` never confuses ``schemas.public-key``
   with ``root.public_key_digest``.
3. No workflow reintroduces a bare ``^  public-key:`` match.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import hashlib
import re
import sys
import textwrap
import unittest
from pathlib import Path

REPO = repo_root()
WORKFLOWS = REPO / ".github" / "workflows"
GATES = REPO / "root" / "gates.lock"

sys.path.insert(0, str(REPO / "src"))


def root_key_sha256() -> str:
    key = REPO / "root" / "trustees.public.pem"
    return "sha256:" + hashlib.sha256(
        key.read_bytes().replace(b"\r\n", b"\n")
    ).hexdigest()


class RootPublicKeyDigestPinnedTests(unittest.TestCase):
    def test_gates_lock_pins_root_public_key_digest_under_root(self) -> None:
        from change_harness import cli

        value = cli._gates_lock_section_value(GATES, "root", "public_key_digest")
        self.assertIsNotNone(value, "root.public_key_digest is missing from gates.lock")
        self.assertEqual(value, root_key_sha256())

    def test_segment_scoped_reader_ignores_schemas_public_key(self) -> None:
        from change_harness import cli
        import tempfile

        # schemas.public-key comes FIRST and differs; root.public_key_digest wins
        # because it is the only one under ``root:``.
        doc = textwrap.dedent(
            """\
            schema: change-harness/gates-lock/v0.1
            root:
              public_key: root/trustees.public.pem
              public_key_digest: sha256:ROOTVALUE
            schemas:
              public-key: sha256:SCHEMAVALUE
            """
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "gates.lock"
            path.write_text(doc, encoding="utf-8")
            value = cli._gates_lock_section_value(path, "root", "public_key_digest")
        self.assertEqual(value, "sha256:ROOTVALUE")

    def test_segment_scoped_reader_does_not_pick_schema_when_root_lacks_field(self) -> None:
        from change_harness import cli
        import tempfile

        doc = textwrap.dedent(
            """\
            root:
              public_key: root/trustees.public.pem
            schemas:
              public-key: sha256:SCHEMAVALUE
            """
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "gates.lock"
            path.write_text(doc, encoding="utf-8")
            value = cli._gates_lock_section_value(path, "root", "public_key_digest")
        # Must be None, never the schema digest: that was the original defect.
        self.assertIsNone(value)


class WorkflowAwkGuardTests(unittest.TestCase):
    """No workflow may use a segment-blind ``public-key`` match again."""

    # A two-space-indented ``public-key`` line without any section tracking.
    BARE_PUBLIC_KEY = re.compile(r"public-key:")

    def test_no_bare_public_key_awk_in_workflows(self) -> None:
        offenders: list[str] = []
        for path in WORKFLOWS.glob("*.yml"):
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if not self.BARE_PUBLIC_KEY.search(line):
                    continue
                # Ignore YAML comments: they are documentation, not commands.
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                # A safe reader must scope to ``root`` (or read the explicit
                # ``public_key_digest`` key). A raw ``awk '/public-key:/'`` is not.
                if "public_key_digest" in line or "in_root" in line:
                    continue
                if "schemas" in line:
                    continue
                offenders.append(f"{path.name}:{lineno}: {line.strip()}")
        self.assertEqual(offenders, [], "segment-blind public-key match: " + "; ".join(offenders))

    def test_verdict_reads_digest_from_root_section(self) -> None:
        text = (WORKFLOWS / "verdict.yml").read_text(encoding="utf-8")
        self.assertIn("--root-public-key-digest \"$ROOT_PUBLIC_KEY_DIGEST\"", text)
        self.assertIn("ROOT_PUBLIC_KEY_DIGEST=$(awk", text)
        # The extraction must scope to the root block, not match blindly.
        self.assertNotIn("awk '/^  public-key:/ {print $2}'", text)


if __name__ == "__main__":
    unittest.main()
