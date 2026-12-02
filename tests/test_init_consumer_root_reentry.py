"""Re-entry after ``ch onboard --apply``: the refusal text, and ``--force`` honesty."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "init_consumer_root.py"


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)


class ScaffoldReentryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out = Path(self._tmp.name) / "consumer"
        self.out.mkdir()

    def seed_root(self) -> None:
        root = self.out / "root"
        root.mkdir()
        for name, text in (
            ("trustees.yaml", "REPLACE_WITH_YOUR_TRUSTEE_ID\n"),
            ("apps.yaml", "REPLACE_WITH_YOUR_ADJUDICATOR_SLUG\n"),
            ("authority.yaml", "REPLACE_WITH_YOUR_AUTHOR\n"),
            ("lightweight-policy.json", '{"root": "REPLACE_WITH_ROOT_FINGERPRINT"}\n'),
        ):
            (root / name).write_text(text, encoding="utf-8")

    def test_refusal_names_force_and_the_step_that_still_must_run(self) -> None:
        """`ch onboard --apply` then this step is our own pipeline, not misuse.

        The plain run exits 1 either way; what a consumer needs is the flag and
        the reason, so the refusal text is the behaviour under test.
        """
        self.seed_root()
        result = run("--out", str(self.out), "--mode", "lightweight")
        self.assertNotEqual(result.returncode, 0)
        message = json.loads(result.stderr)["error"]
        self.assertIn("refusing to overwrite", message)
        self.assertIn("--force", message)
        self.assertIn("root/lightweight-policy.json", message)

    def test_force_replaces_placeholder_scaffold(self) -> None:
        self.seed_root()
        result = run("--out", str(self.out), "--mode", "lightweight", "--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertIn("root/lightweight-policy.json", payload["created"])
        self.assertTrue((self.out / "root/lightweight-policy.json").is_file())
        self.assertTrue(
            any(
                "root/trustees.yaml" in step and "--force" in step
                for step in payload["next_steps"]
            ),
            payload["next_steps"],
        )


if __name__ == "__main__":
    unittest.main()
