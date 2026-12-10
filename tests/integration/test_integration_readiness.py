from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "tools" / "integration_readiness.py"


def load_module():
    spec = importlib.util.spec_from_file_location("integration_readiness_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
        sys.modules.pop(spec.name, None)
    return module


def candidates_document():
    return {
        "schema": "change-harness/oss-candidates/v0.1",
        "updated_at": "2026-12-07",
        "license_policy": {
            "allow": ["Apache-2.0", "MIT"],
            "review": ["NOASSERTION"],
            "block": ["SSPL-1.0"],
        },
        "candidates": [
            {
                "id": "tool-a",
                "repo": "example/tool-a",
                "category": "policy",
                "seam": "PolicyEnginePort",
                "decision": "adopt",
                "priority": "P0",
                "phase": "M1",
                "trusted_path": True,
                "pin_required": True,
                "expected_license": "Apache-2.0",
                "why": "example A",
                "exit": "example exit A",
            },
            {
                "id": "tool-b",
                "repo": "example/tool-b",
                "category": "sbom",
                "seam": "SupplyChainPort",
                "decision": "adapt",
                "priority": "P0",
                "phase": "M2",
                "trusted_path": True,
                "pin_required": False,
                "expected_license": "MIT",
                "why": "example B",
                "exit": "example exit B",
            },
            {
                "id": "tool-c",
                "repo": "example/tool-c",
                "category": "policy",
                "seam": "PolicyEnginePort",
                "decision": "adopt",
                "priority": "P1",
                "phase": "M2",
                "trusted_path": True,
                "pin_required": True,
                "expected_license": "Apache-2.0",
                "why": "example C",
                "exit": "example exit C",
            },
        ],
    }


def make_repo(root: Path, *, clean: bool = False):
    (root / "tools").mkdir(parents=True)
    (root / "tools" / "oss_candidates.json").write_text(
        json.dumps(candidates_document()), encoding="utf-8"
    )
    (root / ".github" / "workflows").mkdir(parents=True)
    if clean:
        workflow = (
            "on: pull_request\n"
            "permissions:\n"
            "  contents: read\n"
            "jobs:\n"
            "  a:\n"
            "    steps:\n"
            "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n"
        )
    else:
        workflow = (
            "on: pull_request_target\n"
            "permissions:\n"
            "  contents: read\n"
            "jobs:\n"
            "  a:\n"
            "    steps:\n"
            "      - uses: actions/checkout@v4\n"
            "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n"
            "      - uses: docker://alpine:3.20\n"
            "      - uses: ${{ matrix.action }}\n"
        )
    (root / ".github" / "workflows" / "a.yml").write_text(workflow, encoding="utf-8")
    (root / "upstream").mkdir()
    (root / "upstream" / "pins.yaml").write_text(
        "version: 1\nupstreams:\n  - id: tool-a\n    repo: example/tool-a\n",
        encoding="utf-8",
    )
    (root / "integrations").mkdir()
    (root / "integrations" / "tool-a.json").write_text(
        json.dumps(
            {
                "schema": "change-harness/integration/v0.1",
                "id": "tool-a",
                "upstream": {"repo": "example/tool-a"},
                "authority": "none",
                "conformance": "spec/integrations/tool-a",
            }
        ),
        encoding="utf-8",
    )
    (root / "spec" / "integrations" / "tool-a").mkdir(parents=True)
    (root / "spec" / "integrations" / "tool-a" / "README.md").write_text(
        "# tool-a conformance\n", encoding="utf-8"
    )


class WorkflowScanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_flags_mutable_and_dynamic_refs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root)
            findings = self.module.scan_workflows(root)
        kinds = {finding.kind for finding in findings}
        self.assertIn("pull-request-target", kinds)
        self.assertIn("mutable-action", kinds)
        self.assertIn("mutable-image", kinds)
        self.assertIn("dynamic-action", kinds)

    def test_pinned_sha_is_not_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root, clean=True)
            findings = self.module.scan_workflows(root)
        self.assertEqual(findings, [])

    def test_missing_permissions_is_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root, clean=True)
            (root / ".github" / "workflows" / "a.yml").write_text(
                "on: pull_request\njobs:\n  a:\n    steps: []\n", encoding="utf-8"
            )
            findings = self.module.scan_workflows(root)
        self.assertIn("missing-permissions", {finding.kind for finding in findings})


class IntegrationGapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_tool_with_pin_manifest_conformance_has_no_gap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root)
            candidates = self.module._load_p0_candidates(
                root / "tools" / "oss_candidates.json"
            )
            gaps = self.module.integration_gaps(root, candidates)
        self.assertEqual([gap.id for gap in gaps], ["tool-b"])
        self.assertEqual(gaps[0].missing, ("manifest", "conformance"))

    def test_missing_conformance_is_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root)
            (root / "spec" / "integrations" / "tool-a" / "README.md").unlink()
            (root / "spec" / "integrations" / "tool-a").rmdir()
            candidates = self.module._load_p0_candidates(
                root / "tools" / "oss_candidates.json"
            )
            gaps = self.module.integration_gaps(root, candidates)
        tool_a = next(gap for gap in gaps if gap.id == "tool-a")
        self.assertIn("conformance", tool_a.missing)


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_json_report_and_fail_on_p0(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root)
            out = root / "report.json"
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = self.module.main(
                    ["--root", str(root), "--json", "--out", str(out), "--fail-on-p0"]
                )
            report = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(code, 1)
        self.assertEqual(report["schema"], "change-harness/integration-readiness/v0.1")
        self.assertEqual(report["summary"]["p0_candidates"], 2)
        self.assertEqual(report["p0_gaps"][0]["id"], "tool-b")

    def test_clean_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root, clean=True)
            (root / "integrations" / "tool-b.json").write_text(
                json.dumps(
                    {
                        "id": "tool-b",
                        "upstream": {"repo": "example/tool-b"},
                        "conformance": "spec/integrations/tool-b",
                    }
                ),
                encoding="utf-8",
            )
            (root / "spec" / "integrations" / "tool-b").mkdir(parents=True)
            code = self.module.main(["--root", str(root), "--fail-on-p0", "--out", str(root / "r.md")])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()


class WorkflowOnlyGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_fail_on_workflow_rejects_mutable_action(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
                code = self.module.main(["--root", str(root), "--fail-on-workflow"])
        self.assertEqual(code, 1)
        self.assertIn("blocking workflow pin findings", stderr.getvalue())

    def test_fail_on_workflow_ignores_p0_gaps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root, clean=True)
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = self.module.main(["--root", str(root), "--fail-on-workflow"])
        self.assertEqual(code, 0)
