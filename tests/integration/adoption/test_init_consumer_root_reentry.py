
try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

"""Re-entry after ``ch onboard --apply``: what the refusal says, and to whom."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
SCRIPT = REPO / "scripts" / "init_consumer_root.py"


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)


class ScaffoldReentryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out = Path(self._tmp.name) / "consumer"
        self.out.mkdir()

    def seed_root(self, **overrides: str) -> None:
        root = self.out / "root"
        root.mkdir()
        files = {
            "trustees.yaml": "REPLACE_WITH_YOUR_TRUSTEE_ID\n",
            "apps.yaml": "REPLACE_WITH_YOUR_ADJUDICATOR_SLUG\n",
            "authority.yaml": "REPLACE_WITH_YOUR_AUTHOR\n",
            "lightweight-policy.json": '{"root": "REPLACE_WITH_ROOT_FINGERPRINT"}\n',
        }
        files.update(overrides)
        for name, text in files.items():
            (root / name).write_text(text, encoding="utf-8")

    def refuse(self) -> str:
        result = run("--out", str(self.out), "--mode", "lightweight")
        self.assertNotEqual(result.returncode, 0)
        message = json.loads(result.stderr)["error"]
        self.assertIn("refusing to overwrite", message)
        return message

    def test_refusal_names_the_document_the_step_still_writes(self) -> None:
        """`ch onboard --apply` then this step is our own pipeline, not misuse.

        The plain run exits 1 either way; what a consumer needs is why, and
        which file the runbook step is still responsible for.
        """
        self.seed_root()
        message = self.refuse()
        self.assertIn("root/lightweight-policy.json", message)
        self.assertIn("Move those files aside", message)

    def test_refusal_never_suggests_force_over_root_files(self) -> None:
        """--force replaces whole files, so it is never the offered way past this.

        A list document with one real entry and one placeholder has both real
        content and markers; advising --force for it deletes the real entry.
        """
        cases = {
            "all_placeholders": {},
            "one_filled": {"trustees.yaml": "schema: mine\ntrustees: [alice]\n"},
            "partly_filled": {
                "trustees.yaml": (
                    "trustees:\n  - id: alice-real-id\n"
                    "  - id: REPLACE_WITH_YOUR_TRUSTEE_ID\n"
                )
            },
        }
        for name, overrides in cases.items():
            with self.subTest(case=name):
                self.setUp()
                self.seed_root(**overrides)
                self.assertNotIn("--force", self.refuse())

    def test_force_replaces_placeholder_scaffold(self) -> None:
        """Changed contract: --force still replaces placeholders, and says what it replaced.

        Old assertion looked for a step naming ``root/trustees.yaml`` *and*
        ``--force``. The step that names --force is now reserved for the
        force-filled case, so the words moved; the claim it encoded (the
        placeholder files were replaced, and the run says so) is kept and made
        stronger: ``created`` lists them and a step names them.
        """
        self.seed_root()
        result = run("--out", str(self.out), "--mode", "lightweight", "--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertIn("root/lightweight-policy.json", payload["created"])
        self.assertIn("root/trustees.yaml", payload["created"])
        self.assertTrue((self.out / "root/lightweight-policy.json").is_file())
        self.assertTrue(
            any(
                "root/trustees.yaml" in step and "Replaced" in step
                for step in payload["next_steps"]
            ),
            payload["next_steps"],
        )

    def test_force_keeps_a_filled_root_file_and_names_it(self) -> None:
        """Changed contract: --force must not wipe a document someone wrote.

        Old behaviour replaced every root file wholesale, so one real entry
        next to placeholders was deleted with no warning. With no marker in the
        file at all, --force now skips it and the output names the file and
        offers --force-filled as the explicit way past.
        """
        self.seed_root(**{"trustees.yaml": "trustees:\n  - id: alice-real-id\n"})
        before = (self.out / "root/trustees.yaml").read_bytes()
        result = run("--out", str(self.out), "--mode", "lightweight", "--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual((self.out / "root/trustees.yaml").read_bytes(), before)
        self.assertNotIn("root/trustees.yaml", payload["created"])
        self.assertIn("root/trustees.yaml", payload["skipped_filled"])
        self.assertTrue(
            any(
                "root/trustees.yaml" in step and "--force-filled" in step
                for step in payload["next_steps"]
            ),
            payload["next_steps"],
        )


if __name__ == "__main__":
    unittest.main()
