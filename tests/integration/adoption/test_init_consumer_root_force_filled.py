"""``--force`` preserves real root documents; ``--force-filled`` is the opt-in.

``--force`` used to replace every existing root file with the placeholder
template and say nothing about the values it destroyed. A consumer who had
filled in one trustee entry -- or who moved a document aside, ran the scaffold,
and moved it back -- lost real content with no warning. This module pins the
new rule:

* existing file still carries ``REPLACE_WITH_`` -> a template, ``--force``
  replaces it (the historical behaviour four contract tests lock);
* existing file carries no marker at all -> somebody's document, ``--force``
  skips it and names it, ``--force-filled`` replaces it and says so;
* a half-filled document (one real entry next to a marker) counts as filled.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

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


def load_script_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("init_consumer_root_force_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


init_consumer_root = load_script_module()

PLACEHOLDER_TRUSTEES = "trustees:\n  - id: REPLACE_WITH_YOUR_TRUSTEE_ID\n"
FILLED_TRUSTEES = "trustees:\n  - id: alice-real-id\n    key_id: key-alice\n"
HALF_FILLED_TRUSTEES = (
    "trustees:\n"
    "  - id: alice-real-id\n"
    "  - id: REPLACE_WITH_YOUR_TRUSTEE_ID\n"
)


class ForcePreservesFilledTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.out = self.base / "consumer"
        self.out.mkdir()
        (self.out / "root").mkdir()

    def seed(self, text: str, name: str = "trustees.yaml") -> Path:
        target = self.out / "root" / name
        target.write_text(text, encoding="utf-8", newline="\n")
        return target

    def scaffold(self, *extra: str) -> dict:
        result = run("--out", str(self.out), "--mode", "lightweight", *extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    # --- case 1: every template is a marker-carrying skeleton ---------------

    def test_all_templates_are_fully_replaced_by_force(self) -> None:
        seeded = [
            self.seed(PLACEHOLDER_TRUSTEES),
            self.seed("apps: [REPLACE_WITH_YOUR_ADJUDICATOR_SLUG]\n", "apps.yaml"),
            self.seed("author: REPLACE_WITH_YOUR_AUTHOR\n", "authority.yaml"),
            self.seed('{"root": "REPLACE_WITH_ROOT_FINGERPRINT"}\n', "lightweight-policy.json"),
        ]
        payload = self.scaffold("--force")
        self.assertEqual(payload["skipped_filled"], [])
        for target in seeded:
            relative = target.relative_to(self.out).as_posix()
            with self.subTest(relative=relative):
                self.assertIn(relative, payload["created"])
                self.assertEqual(
                    target.read_bytes(),
                    (
                        init_consumer_root.TEMPLATE_DIR
                        / {
                            "root/trustees.yaml": "trustees.example.yaml",
                            "root/apps.yaml": "apps.example.yaml",
                            "root/authority.yaml": "authority.example.yaml",
                            "root/lightweight-policy.json": "lightweight-policy.example.json",
                        }[relative]
                    ).read_bytes(),
                )

    # --- case 2: every file is filled -> nothing is copied -----------------

    def test_all_filled_files_are_left_alone_by_force(self) -> None:
        seeded = [
            self.seed(FILLED_TRUSTEES),
            self.seed("apps: [adjudicator-real]\n", "apps.yaml"),
            self.seed("author: alice\n", "authority.yaml"),
            self.seed('{"root": "sha256:real"}\n', "lightweight-policy.json"),
        ]
        before = {target: target.read_bytes() for target in seeded}
        payload = self.scaffold("--force")
        for target in seeded:
            relative = target.relative_to(self.out).as_posix()
            with self.subTest(relative=relative):
                self.assertEqual(target.read_bytes(), before[target])
                self.assertNotIn(relative, payload["created"])
                self.assertIn(relative, payload["skipped_filled"])
                self.assertTrue(
                    any(
                        relative in step and "Did NOT overwrite" in step
                        for step in payload["next_steps"]
                    ),
                    payload["next_steps"],
                )

    # --- case 3: half-filled counts as filled ------------------------------

    def test_half_filled_file_is_not_overwritten(self) -> None:
        target = self.seed(HALF_FILLED_TRUSTEES)
        before = target.read_bytes()
        payload = self.scaffold("--force")
        self.assertEqual(target.read_bytes(), before)
        self.assertIn("root/trustees.yaml", payload["skipped_filled"])
        self.assertNotIn("root/trustees.yaml", payload["created"])

    # --- case 4: --force-filled is the explicit way past -------------------

    def test_force_filled_replaces_real_content_and_says_so(self) -> None:
        target = self.seed(FILLED_TRUSTEES)
        payload = self.scaffold("--force-filled")
        self.assertEqual(
            target.read_bytes(),
            (init_consumer_root.TEMPLATE_DIR / "trustees.example.yaml").read_bytes(),
        )
        self.assertIn("root/trustees.yaml", payload["created"])
        self.assertEqual(payload["skipped_filled"], [])
        self.assertTrue(
            any(
                "root/trustees.yaml" in step
                and "--force-filled" in step
                and "gone" in step
                for step in payload["next_steps"]
            ),
            payload["next_steps"],
        )

    def test_force_filled_also_replaces_a_half_filled_file(self) -> None:
        target = self.seed(HALF_FILLED_TRUSTEES)
        self.scaffold("--force-filled")
        self.assertEqual(
            target.read_bytes(),
            (init_consumer_root.TEMPLATE_DIR / "trustees.example.yaml").read_bytes(),
        )

    # --- the verification profile follows the same rule -------------------

    def seed_usable_profile(self) -> Path:
        target = self.out / "profiles" / "change-harness.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(
                {
                    "schema": init_consumer_root.PROFILE_SCHEMA,
                    "project": "widgets",
                    "phases": {
                        "static": {"command": "ruff check .", "timeout": 300},
                        "tests": {"command": "python -m unittest", "timeout": 900},
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return target

    def test_force_keeps_a_usable_profile(self) -> None:
        """A working profile is somebody's work: no flag may reset it.

        Before the profile followed the usability-only rule, --force replaced
        a verifiable config with the placeholder skeleton and reported success
        -- the exact silent destruction this module exists to prevent.
        """
        target = self.seed_usable_profile()
        before = target.read_bytes()
        payload = self.scaffold("--force")
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(payload["profile_action"], "skip")
        self.assertNotIn("profiles/change-harness.json", payload["created"])
        self.assertTrue(
            any(
                "profiles/change-harness.json" in step and "Kept" in step
                for step in payload["next_steps"]
            ),
            payload["next_steps"],
        )

    def test_force_filled_also_keeps_a_usable_profile(self) -> None:
        """--force-filled governs the root documents, not a verifiable config."""
        target = self.seed_usable_profile()
        before = target.read_bytes()
        payload = self.scaffold("--force-filled")
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(payload["profile_action"], "skip")
        self.assertNotIn("profiles/change-harness.json", payload["created"])

    def test_plan_profile_usability_decides_regardless_of_flags(self) -> None:
        """Usable -> keep under every flag combination; unusable -> repair."""
        usable = self.seed_usable_profile()
        broken = self.out / "profiles" / "broken.json"
        broken.write_text("not json\n", encoding="utf-8", newline="\n")
        for force, force_filled in ((False, False), (True, False), (False, True), (True, True)):
            with self.subTest(force=force, force_filled=force_filled):
                action, _ = init_consumer_root._plan_profile(
                    self.out,
                    "profiles/change-harness.json",
                    force=force,
                    force_filled=force_filled,
                )
                self.assertEqual(action, "skip")
        action, _ = init_consumer_root._plan_profile(
            self.out, "profiles/broken.json", force=False, force_filled=False
        )
        self.assertEqual(action, "update")
        self.assertTrue(init_consumer_root._is_usable_profile(usable))

    # --- planning helper, asserted directly --------------------------------

    def test_classify_targets_splits_template_and_filled(self) -> None:
        template = self.seed(PLACEHOLDER_TRUSTEES)
        filled = self.seed(FILLED_TRUSTEES, "apps.yaml")
        plan = init_consumer_root.plan_files(self.out, "lightweight")
        copy_now, skipped, replaced = init_consumer_root.classify_targets(
            plan, force=True, force_filled=False
        )
        targets = {target for _, target in copy_now}
        self.assertIn(template, targets)
        self.assertNotIn(filled, targets)
        self.assertEqual(skipped, [filled.as_posix()])
        self.assertEqual(replaced, [])

    def test_classify_targets_force_filled_replaces_everything(self) -> None:
        template = self.seed(PLACEHOLDER_TRUSTEES)
        filled = self.seed(FILLED_TRUSTEES, "apps.yaml")
        plan = init_consumer_root.plan_files(self.out, "lightweight")
        copy_now, skipped, replaced = init_consumer_root.classify_targets(
            plan, force=False, force_filled=True
        )
        targets = {target for _, target in copy_now}
        self.assertIn(template, targets)
        self.assertIn(filled, targets)
        self.assertEqual(skipped, [])
        self.assertEqual(replaced, [filled.as_posix()])

    # --- the refusal without either flag stays fail-closed ----------------

    def test_no_flag_still_refuses(self) -> None:
        self.seed(PLACEHOLDER_TRUSTEES)
        self.seed(FILLED_TRUSTEES, "apps.yaml")
        result = run("--out", str(self.out), "--mode", "lightweight")
        self.assertEqual(result.returncode, 1)
        self.assertIn("refusing to overwrite", json.loads(result.stderr)["error"])


if __name__ == "__main__":
    unittest.main()
