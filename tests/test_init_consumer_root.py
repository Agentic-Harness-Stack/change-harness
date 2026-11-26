from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "init_consumer_root.py"

LIVE_ARTIFACTS = (
    "root/trust-policy.json",
    "root/trust-policy.bundle",
    "root/trusted-evidence.pub",
    "root/trusted-permit.pub",
    "root/trustees.public.pem",
    "root/self-hosted.json",
)


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)


class InitConsumerRootTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.out = self.root / "consumer"
        self.out.mkdir()

    def scaffold(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return run("--out", str(self.out), *extra)

    def test_scaffold_creates_placeholder_templates(self) -> None:
        result = self.scaffold()
        self.assertEqual(result.returncode, 0, result.stderr)
        for relative in (
            "root/trustees.yaml",
            "root/apps.yaml",
            "root/authority.yaml",
            "root/gates.lock",
            "root/seat-registry.example.json",
            "root/standing-grants.example.json",
        ):
            with self.subTest(relative=relative):
                self.assertTrue((self.out / relative).is_file(), relative)
        self.assertIn("REPLACE_WITH_YOUR_TRUSTEE_ID", (self.out / "root/trustees.yaml").read_text(encoding="utf-8"))
        self.assertIn("REPLACE_WITH_YOUR_ROOT_PRINCIPAL", (self.out / "root/authority.yaml").read_text(encoding="utf-8"))
        self.assertIn("REPLACE_WITH_COMPUTED_DIGEST", (self.out / "root/gates.lock").read_text(encoding="utf-8"))

    def test_scaffold_does_not_copy_live_artifacts(self) -> None:
        self.assertEqual(self.scaffold().returncode, 0)
        for relative in LIVE_ARTIFACTS:
            with self.subTest(relative=relative):
                self.assertFalse((self.out / relative).exists(), relative)

    def test_scaffold_writes_no_key_material(self) -> None:
        self.assertEqual(self.scaffold().returncode, 0)
        for path in (self.out / "root").rglob("*"):
            if path.is_file():
                with self.subTest(path=path.name):
                    self.assertNotIn(path.suffix, {".pem", ".key", ".p12", ".pfx"})
                    self.assertNotIn("PRIVATE KEY", path.read_text(encoding="utf-8"))

    def test_refuses_existing_files_without_force(self) -> None:
        (self.out / "root").mkdir()
        (self.out / "root/trustees.yaml").write_text("mine\n", encoding="utf-8")
        result = self.scaffold()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("refusing to overwrite", result.stderr)
        self.assertEqual((self.out / "root/trustees.yaml").read_text(encoding="utf-8"), "mine\n")

    def test_force_overwrites_existing_files(self) -> None:
        (self.out / "root").mkdir()
        (self.out / "root/trustees.yaml").write_text("mine\n", encoding="utf-8")
        result = self.scaffold("--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("REPLACE_WITH_YOUR_TRUSTEE_ID", (self.out / "root/trustees.yaml").read_text(encoding="utf-8"))

    def test_refuses_self_hosted_tree(self) -> None:
        (self.out / "root").mkdir()
        (self.out / "root/self-hosted.json").write_text("{}\n", encoding="utf-8")
        result = self.scaffold("--force")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("deployment instance", result.stderr)

    def test_refuses_this_repository(self) -> None:
        result = run("--out", str(REPO), "--force")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("deployment instance", result.stderr)

    def test_requires_existing_out(self) -> None:
        result = run("--out", str(self.root / "missing"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing directory", result.stderr)

    def test_output_lists_next_steps(self) -> None:
        result = self.scaffold()
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertIn("root/trustees.yaml", payload["created"])
        self.assertTrue(any("root_ceremony" in step for step in payload["next_steps"]))

    def test_lightweight_scaffold_creates_lightweight_policy(self) -> None:
        result = self.scaffold("--mode", "lightweight")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["mode"], "lightweight")
        for relative in (
            "root/trustees.yaml",
            "root/apps.yaml",
            "root/authority.yaml",
            "root/lightweight-policy.json",
        ):
            with self.subTest(relative=relative):
                self.assertTrue((self.out / relative).is_file(), relative)
        policy_text = (self.out / "root/lightweight-policy.json").read_text(encoding="utf-8")
        self.assertIn("change-harness/lightweight-policy/v0.1", policy_text)
        self.assertIn("REPLACE_WITH_ROOT_FINGERPRINT", policy_text)

    def test_lightweight_scaffold_omits_gates_lock_and_r1_templates(self) -> None:
        self.assertEqual(self.scaffold("--mode", "lightweight").returncode, 0)
        for relative in (
            "root/gates.lock",
            "root/seat-registry.example.json",
            "root/standing-grants.example.json",
        ):
            with self.subTest(relative=relative):
                self.assertFalse((self.out / relative).exists(), relative)


if __name__ == "__main__":
    unittest.main()
