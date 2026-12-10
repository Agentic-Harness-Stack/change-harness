from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import importlib.util
import io
import json
import stat
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "tools" / "oss_landscape.py"
TODAY = date(2026, 12, 7)


def load_module():
    spec = importlib.util.spec_from_file_location("oss_landscape_under_test", SCRIPT)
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


def candidate(**overrides):
    item = {
        "id": "example-tool",
        "repo": "example/tool",
        "category": "policy",
        "seam": "PolicyEnginePort",
        "decision": "adopt",
        "priority": "P0",
        "phase": "M1",
        "trusted_path": True,
        "pin_required": True,
        "expected_license": "Apache-2.0",
        "why": "example",
        "exit": "example exit",
    }
    item.update(overrides)
    return item


def document(*candidates, **overrides):
    value = {
        "schema": "change-harness/oss-candidates/v0.1",
        "updated_at": "2026-12-07",
        "license_policy": {
            "allow": ["Apache-2.0", "MIT"],
            "review": ["AGPL-3.0", "NOASSERTION"],
            "block": ["SSPL-1.0"],
        },
        "candidates": list(candidates) or [candidate()],
    }
    value.update(overrides)
    return value


def metadata(**overrides):
    value = {
        "stargazers_count": 10,
        "license": {"spdx_id": "MIT"},
        "archived": False,
        "pushed_at": "2026-12-01T00:00:00Z",
        "description": "example",
    }
    value.update(overrides)
    return value


class CandidateParsingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_valid_document(self) -> None:
        parsed = self.module.parse_candidates(document())
        self.assertEqual(parsed.updated_at, "2026-12-07")
        self.assertEqual(len(parsed.candidates), 1)
        self.assertEqual(parsed.candidates[0].repo, "example/tool")

    def test_duplicate_id_is_rejected(self) -> None:
        with self.assertRaises(self.module.CandidateError):
            self.module.parse_candidates(
                document(candidate(), candidate(repo="example/other"))
            )

    def test_duplicate_repo_is_rejected(self) -> None:
        with self.assertRaises(self.module.CandidateError):
            self.module.parse_candidates(
                document(candidate(), candidate(id="other-tool"))
            )

    def test_bad_repo_is_rejected(self) -> None:
        with self.assertRaises(self.module.CandidateError):
            self.module.parse_candidates(document(candidate(repo="not-a-repo")))

    def test_unknown_field_is_rejected(self) -> None:
        item = candidate()
        item["surprise"] = True
        with self.assertRaises(self.module.CandidateError):
            self.module.parse_candidates(document(item))

    def test_unknown_category_is_rejected(self) -> None:
        with self.assertRaises(self.module.CandidateError):
            self.module.parse_candidates(document(candidate(category="nope")))

    def test_blocked_expected_license_is_rejected(self) -> None:
        with self.assertRaises(self.module.CandidateError):
            self.module.parse_candidates(
                document(candidate(expected_license="SSPL-1.0"))
            )

    def test_unclassified_expected_license_is_rejected(self) -> None:
        with self.assertRaises(self.module.CandidateError):
            self.module.parse_candidates(
                document(candidate(expected_license="CC-BY-4.0"))
            )

    def test_policy_overlap_is_rejected(self) -> None:
        bad = document()
        bad["license_policy"]["review"] = ["MIT"]
        with self.assertRaises(self.module.CandidateError):
            self.module.parse_candidates(bad)


class MetadataTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_parse_mapping(self) -> None:
        parsed = self.module.parse_metadata({"example/tool": metadata()})
        self.assertEqual(parsed["example/tool"].stars, 10)
        self.assertEqual(parsed["example/tool"].license, "MIT")

    def test_parse_repos_wrapper(self) -> None:
        parsed = self.module.parse_metadata({"repos": {"example/tool": metadata()}})
        self.assertIn("example/tool", parsed)

    def test_error_entry(self) -> None:
        parsed = self.module.parse_metadata(
            {"example/tool": metadata(stargazers_count=0, error="not found")}
        )
        self.assertEqual(parsed["example/tool"].error, "not found")

    def test_fetch_metadata_with_fake_gh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "gh"
            fake.write_text(
                "#!/bin/sh\n"
                "cat <<'JSON'\n"
                '{"full_name":"example/tool","stargazers_count":7,'
                '"license":{"spdx_id":"MIT"},"archived":false,'
                '"pushed_at":"2026-12-01T00:00:00Z","description":"fake"}\n'
                "JSON\n",
                encoding="utf-8",
            )
            fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
            candidate_set = self.module.parse_candidates(document())
            result = self.module.fetch_metadata(
                candidate_set.candidates, gh=str(fake)
            )
        self.assertEqual(result["example/tool"].stars, 7)
        self.assertEqual(result["example/tool"].license, "MIT")


class ReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self.candidate_set = self.module.parse_candidates(document())

    def test_flags_license_review_archived_stale(self) -> None:
        rows = self.module.build_rows(
            self.candidate_set,
            {
                "example/tool": self.module.RepoMetadata(
                    repo="example/tool",
                    stars=3,
                    license="AGPL-3.0",
                    archived=True,
                    pushed_at="2024-01-01T00:00:00Z",
                )
            },
            TODAY,
            stale_days=365,
        )
        flags = rows[0].flags
        self.assertIn("license-review", flags)
        self.assertIn("archived", flags)
        self.assertIn("stale", flags)

    def test_flags_license_blocked(self) -> None:
        rows = self.module.build_rows(
            self.candidate_set,
            {
                "example/tool": self.module.RepoMetadata(
                    repo="example/tool",
                    stars=3,
                    license="SSPL-1.0",
                    archived=False,
                    pushed_at="2026-12-01T00:00:00Z",
                )
            },
            TODAY,
        )
        self.assertIn("license-blocked", rows[0].flags)

    def test_missing_metadata(self) -> None:
        rows = self.module.build_rows(self.candidate_set, {}, TODAY)
        self.assertIn("missing-metadata", rows[0].flags)
        self.assertIsNone(rows[0].stars)

    def test_summary_and_markdown(self) -> None:
        rows = self.module.build_rows(
            self.candidate_set,
            {"example/tool": self.module.RepoMetadata(
                repo="example/tool",
                stars=7,
                license="MIT",
                archived=False,
                pushed_at="2026-12-01T00:00:00Z",
            )},
            TODAY,
        )
        summary = self.module.summarise(rows)
        self.assertEqual(summary["by_decision"]["adopt"], 1)
        self.assertEqual(summary["p0_active"], 1)
        markdown = self.module.render_markdown(rows, summary, TODAY, "test")
        self.assertIn("# OSS landscape", markdown)
        self.assertIn("example/tool", markdown)
        self.assertIn("## adopt", markdown)

    def test_json_report_shape(self) -> None:
        rows = self.module.build_rows(self.candidate_set, {}, TODAY)
        report = self.module.report_json(
            rows, self.module.summarise(rows), TODAY, "test"
        )
        self.assertEqual(report["schema"], "change-harness/oss-landscape-report/v0.1")
        self.assertEqual(report["rows"][0]["id"], "example-tool")

    def test_main_with_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidates = root / "candidates.json"
            candidates.write_text(json.dumps(document()), encoding="utf-8")
            snapshot = root / "metadata.json"
            snapshot.write_text(
                json.dumps({"repos": {"example/tool": metadata()}}), encoding="utf-8"
            )
            out = root / "report.md"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = self.module.main(
                    [
                        "--candidates",
                        str(candidates),
                        "--metadata",
                        str(snapshot),
                        "--today",
                        "2026-12-07",
                        "--out",
                        str(out),
                    ]
                )
            self.assertEqual(code, 0)
            self.assertIn("example/tool", out.read_text(encoding="utf-8"))

    def test_main_rejects_bad_registry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{", encoding="utf-8")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = self.module.main(["--candidates", str(bad)])
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
