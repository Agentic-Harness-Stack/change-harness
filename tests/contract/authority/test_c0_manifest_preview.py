from __future__ import annotations

import importlib.util
import unittest

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
TOOL = REPO / "tests" / "contract" / "authority" / "c0_manifest_preview.py"


def _load():
    spec = importlib.util.spec_from_file_location("_c0_manifest_preview_test", TOOL)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {TOOL}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class C0ManifestPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.preview = _load().build_preview(REPO)

    def test_preview_is_not_authority(self) -> None:
        self.assertEqual(
            self.preview["schema"], "change-harness/c0-manifest-preview/v0.1"
        )
        self.assertIn("not root-signed", " ".join(self.preview["notes"]))
        self.assertEqual(self.preview["overlap"], [])
        self.assertEqual(self.preview["missing"], [])

    def test_core_authority_paths_are_c0_c_candidates(self) -> None:
        paths = {item["path"] for item in self.preview["c0_c"]}
        for path in (
            "root/trust-policy.json",
            ".github/workflows/verdict.yml",
            "gate/github/check_run.mjs",
            "src/change_harness/verification/verify.py",
        ):
            with self.subTest(path=path):
                self.assertIn(path, paths)

    def test_policy_and_spec_are_c0_s_candidates(self) -> None:
        c0_s = {item["path"] for item in self.preview["c0_s"]}
        for path in (
            "policies/change-harness.policy.json",
            "spec/admission/schemas/root-approval.schema.json",
        ):
            with self.subTest(path=path):
                self.assertIn(path, c0_s)

    def test_product_and_service_paths_are_not_c0_c(self) -> None:
        c0_c = {item["path"] for item in self.preview["c0_c"]}
        for path in (
            "root/README.md",
            "root/trust-policy.example.json",
            ".github/workflows/ci.yml",
            "gate/github/tests/check_run_direction.test.mjs",
            "services/control-plane/README.md",
            "deploy/control-plane/Dockerfile",
            "examples/community/workbuddy/workbuddy_bridge.py",
            "templates/hosts/github/base-ref.yml",
            "docs/adr/README.md",
        ):
            with self.subTest(path=path):
                self.assertNotIn(path, c0_c)


if __name__ == "__main__":
    unittest.main()
