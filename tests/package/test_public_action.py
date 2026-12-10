from __future__ import annotations

import codecs
import importlib.util
import json
import os
import shutil
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
SCRIPT = REPO / "scripts" / "ops" / "public_action.py"

if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

CLEAN_WORKFLOW = """\
name: change-harness-pr
on: pull_request
jobs:
  pr:
    uses: public-org/change-harness/.github/workflows/change-harness-pr.yml@0123456789abcdef0123456789abcdef01234567
"""
PRIVATE_SOURCE_WORKFLOW = CLEAN_WORKFLOW.replace(
    "public-org/change-harness", "Agentic-Harness-Stack/change-harness"
)
TOKEN_WORKFLOW = CLEAN_WORKFLOW + """\
env:
  MECHANISM_TOKEN: ${{ secrets.MECHANISM_TOKEN }}
  FALLBACK: ${{ secrets.mechanism_token }}
"""
# A short base64 body: build_action_bundle's stricter block regex needs 16+
# characters per body line, so this passes staging and proves the gate's own
# private-key scan runs.
SHORT_PEM_BLOCK = "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n"


def load_module():
    spec = importlib.util.spec_from_file_location(
        "public_action_under_test", SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


public_action = load_module()


def write(path: Path, value: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, bytes):
        path.write_bytes(value)
    else:
        path.write_text(value, encoding="utf-8", newline="\n")


BOM_ENCODINGS = {
    "utf-16-le": codecs.BOM_UTF16_LE,
    "utf-16-be": codecs.BOM_UTF16_BE,
    "utf-32-le": codecs.BOM_UTF32_LE,
    "utf-32-be": codecs.BOM_UTF32_BE,
}


def write_bom(path: Path, text: str, encoding: str) -> None:
    write(path, BOM_ENCODINGS[encoding] + text.encode(encoding))


def build_source(root: Path) -> None:
    write(root / ".github/workflows/change-harness-pr.yml", CLEAN_WORKFLOW)
    write(root / "src/change_harness/__init__.py", "__version__ = 'test'\n")
    write(
        root / "root/authority.example.yaml",
        "schema: change-harness/authority/v0.1\n",
    )
    write(root / "README.md", "# Public fixture\n")


class PublicActionFixture(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary.cleanup)
        self.temp = Path(self._temporary.name)
        self.source = self.temp / "checkout"
        self.out = self.temp / "bundle"

    def stage(self, *, source=None, output=None, allow_private_token=False):
        return public_action.stage_public_bundle(
            self.source if source is None else source,
            self.out if output is None else output,
            allow_private_token=allow_private_token,
        )


class CleanBundleTests(PublicActionFixture):
    def setUp(self) -> None:
        super().setUp()
        build_source(self.source)

    def test_clean_synthetic_public_bundle_passes(self) -> None:
        report = self.stage()
        self.assertTrue(report["public"])
        self.assertEqual(report["violations"], [])
        self.assertEqual(report["allowed_private_token_references"], [])
        self.assertEqual(report["checked_files"], sorted(report["checked_files"]))
        self.assertIn(
            ".github/workflows/change-harness-pr.yml", report["checked_files"]
        )
        self.assertIn("distribution-manifest.json", report["checked_files"])
        self.assertEqual(report["checked_count"], len(report["checked_files"]))
        self.assertIsNotNone(report["manifest_digest"])
        self.assertTrue((self.out / "distribution-manifest.json").is_file())
        self.assertFalse(any(path.is_symlink() for path in self.out.rglob("*")))

    def test_report_is_deterministic(self) -> None:
        first = self.stage(output=self.temp / "first")
        second = self.stage(output=self.temp / "second")
        self.assertEqual(first, second)

    def test_staging_uses_no_network(self) -> None:
        with mock.patch.object(
            socket, "socket", side_effect=AssertionError("network used")
        ):
            with mock.patch(
                "urllib.request.urlopen", side_effect=AssertionError("network used")
            ):
                report = self.stage()
        self.assertTrue(report["public"])


class OutputSafetyTests(PublicActionFixture):
    def setUp(self) -> None:
        super().setUp()
        build_source(self.source)

    def test_refuses_output_inside_source(self) -> None:
        inside = self.source / "dist"
        with self.assertRaises(public_action.PublicBundleError) as caught:
            self.stage(output=inside)
        self.assertIn("inside the source", str(caught.exception))
        self.assertFalse(inside.exists())

    def test_refuses_output_containing_source(self) -> None:
        with self.assertRaises(public_action.PublicBundleError) as caught:
            self.stage(output=self.temp)
        self.assertIn("contains the source", str(caught.exception))

    def test_refuses_output_symlink(self) -> None:
        target = self.temp / "target"
        target.mkdir()
        link = self.temp / "link"
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not available on this platform")
        with self.assertRaisesRegex(public_action.PublicBundleError, "symlink"):
            self.stage(output=link)

    def test_refuses_non_empty_output(self) -> None:
        self.out.mkdir()
        (self.out / "stale.txt").write_text("stale\n", encoding="utf-8")
        with self.assertRaisesRegex(public_action.PublicBundleError, "not empty"):
            self.stage()
        self.assertTrue((self.out / "stale.txt").exists())


class DirtyBundleTests(PublicActionFixture):
    def setUp(self) -> None:
        super().setUp()
        build_source(self.source)
        self.workflow = self.source / ".github/workflows/change-harness-pr.yml"

    def test_mechanism_token_reference_fails_by_default(self) -> None:
        write(self.workflow, TOKEN_WORKFLOW)
        with self.assertRaises(public_action.PublicBundleError) as caught:
            self.stage()
        report = caught.exception.report
        self.assertFalse(report["public"])
        self.assertEqual(
            [item["code"] for item in report["violations"]],
            ["mechanism-token"],
        )
        violation = report["violations"][0]
        self.assertEqual(
            violation["path"], ".github/workflows/change-harness-pr.yml"
        )
        self.assertEqual(violation["count"], 3)
        self.assertGreater(report["checked_count"], 0)
        self.assertFalse(self.out.exists())
        self.assertIn("mechanism-token", str(caught.exception))

    def test_allow_private_token_marks_bundle_non_public(self) -> None:
        write(self.workflow, TOKEN_WORKFLOW)
        report = self.stage(allow_private_token=True)
        self.assertFalse(report["public"])
        self.assertTrue(report["allow_private_token"])
        self.assertEqual(report["violations"], [])
        self.assertEqual(
            [item["path"] for item in report["allowed_private_token_references"]],
            [".github/workflows/change-harness-pr.yml"],
        )
        self.assertTrue(
            any(
                "not public" in reason
                for reason in report["non_public_reasons"]
            )
        )
        self.assertTrue((self.out / "distribution-manifest.json").is_file())

    def test_mechanism_token_outside_workflows_fails(self) -> None:
        write(
            self.source / "scripts" / "notes.txt",
            "token = secrets.mechanism_token\n",
        )
        with self.assertRaises(public_action.PublicBundleError) as caught:
            self.stage()
        violations = caught.exception.report["violations"]
        self.assertEqual([item["code"] for item in violations], ["mechanism-token"])
        self.assertEqual(violations[0]["path"], "scripts/notes.txt")
        self.assertFalse(self.out.exists())

    def test_allow_private_token_permits_non_workflow_reference(self) -> None:
        write(
            self.source / "scripts" / "notes.txt",
            "token = secrets.mechanism_token\n",
        )
        report = self.stage(allow_private_token=True)
        self.assertFalse(report["public"])
        self.assertEqual(
            [item["path"] for item in report["allowed_private_token_references"]],
            ["scripts/notes.txt"],
        )

    def test_private_source_outside_workflows_fails(self) -> None:
        write(
            self.source / "README.md",
            "See Agentic-Harness-Stack/change-harness for details.\n",
        )
        with self.assertRaises(public_action.PublicBundleError) as caught:
            self.stage()
        violations = caught.exception.report["violations"]
        self.assertEqual([item["code"] for item in violations], ["private-source"])
        self.assertEqual(violations[0]["path"], "README.md")
        self.assertFalse(self.out.exists())

    def test_allow_private_token_does_not_allow_private_source(self) -> None:
        write(self.workflow, TOKEN_WORKFLOW + PRIVATE_SOURCE_WORKFLOW)
        with self.assertRaises(public_action.PublicBundleError) as caught:
            self.stage(allow_private_token=True)
        report = caught.exception.report
        self.assertFalse(report["public"])
        self.assertEqual(
            [item["code"] for item in report["violations"]],
            ["private-source"],
        )
        self.assertEqual(len(report["allowed_private_token_references"]), 1)
        self.assertFalse(self.out.exists())

    def test_private_source_reference_fails(self) -> None:
        write(self.workflow, PRIVATE_SOURCE_WORKFLOW)
        with self.assertRaises(public_action.PublicBundleError) as caught:
            self.stage()
        self.assertEqual(
            [item["code"] for item in caught.exception.report["violations"]],
            ["private-source"],
        )
        self.assertFalse(self.out.exists())

    def test_absolute_local_path_fails(self) -> None:
        write(
            self.source / "scripts/leak.py",
            "CHECKOUT = '/home/example/private/change-harness'\n",
        )
        with self.assertRaises(public_action.PublicBundleError) as caught:
            self.stage()
        self.assertEqual(
            [item["code"] for item in caught.exception.report["violations"]],
            ["absolute-path"],
        )
        self.assertFalse(self.out.exists())

    def test_full_fake_credentials_are_refused(self) -> None:
        values = {
            "github-token": "ghp_" + "a" * 36,
            "github-pat": "github_pat_" + "a" * 36,
            "aws-access-key": "AKIA" + "A" * 16,
        }
        for label, value in values.items():
            with self.subTest(label=label):
                write(
                    self.source / "scripts/leak.py",
                    f'TOKEN = "{value}"\n',
                )
                with self.assertRaises(public_action.PublicBundleError) as caught:
                    self.stage()
                self.assertIn("credential-like", str(caught.exception))
                self.assertFalse(self.out.exists())

    def test_gate_scans_credentials_staging_allows(self) -> None:
        short = {
            "github-token": "ghp_" + "a" * 16,
            "github-pat": "github_pat_" + "a" * 16,
        }
        for label, value in short.items():
            with self.subTest(label=label):
                write(
                    self.source / "scripts/leak.py",
                    f'TOKEN = "{value}"\n',
                )
                with self.assertRaises(public_action.PublicBundleError) as caught:
                    self.stage()
                violations = caught.exception.report["violations"]
                self.assertEqual([item["code"] for item in violations], ["credential"])
                self.assertEqual(violations[0]["detail"], f"{label} value")
                self.assertNotIn(value, json.dumps(caught.exception.report))
                self.assertFalse(self.out.exists())

    def test_private_key_block_fails(self) -> None:
        write(self.source / "scripts/leak.txt", SHORT_PEM_BLOCK)
        with self.assertRaises(public_action.PublicBundleError) as caught:
            self.stage()
        self.assertIn("private key material", str(caught.exception))
        self.assertFalse(self.out.exists())

    def test_escaped_private_key_block_fails(self) -> None:
        write(
            self.source / "scripts/leak.py",
            'KEY = "-----BEGIN PRIVATE KEY-----\\nMIIBVQIBADANBgkqhkiG9w0B"\n',
        )
        with self.assertRaises(public_action.PublicBundleError) as caught:
            self.stage()
        self.assertIn("private key material", str(caught.exception))
        self.assertFalse(self.out.exists())

    def test_scan_detects_escaped_private_key_block(self) -> None:
        output = self.temp / "staged"
        output.mkdir()
        write(
            output / "leak.py",
            'KEY = "-----BEGIN PRIVATE KEY-----\\\\nMIIB"\n',
        )
        report = public_action.scan_public_bundle(output)
        self.assertIn(
            "private-key", [item["code"] for item in report["violations"]]
        )

    def test_scan_detects_private_key_newline_escape_variants(self) -> None:
        forms = {
            "trailing-space-real-newline": (
                'KEY = "-----BEGIN PRIVATE KEY-----   ' + chr(10) + 'MIIB"'
            ),
            "unicode-escaped": (
                'KEY = "-----BEGIN PRIVATE KEY-----' + chr(92) + 'u000aMIIB"'
            ),
            "hex-escaped": (
                'KEY = "-----BEGIN PRIVATE KEY-----' + chr(92) + 'x0aMIIB"'
            ),
            "octal-escaped": (
                'KEY = "-----BEGIN PRIVATE KEY-----' + chr(92) + '012MIIB"'
            ),
        }
        for label, text in forms.items():
            with self.subTest(label=label):
                output = self.temp / f"staged-{label}"
                output.mkdir()
                write(output / "leak.py", text)
                report = public_action.scan_public_bundle(output)
                self.assertIn(
                    "private-key",
                    [item["code"] for item in report["violations"]],
                    text,
                )

    def test_scan_detects_mid_line_private_key_block(self) -> None:
        output = self.temp / "staged"
        output.mkdir()
        write(
            output / "leak.txt",
            'KEY = """-----BEGIN PRIVATE KEY-----\nMIIB\n"""\n',
        )
        report = public_action.scan_public_bundle(output)
        self.assertIn(
            "private-key", [item["code"] for item in report["violations"]]
        )

    def test_inline_marker_prose_is_not_a_key_block(self) -> None:
        output = self.temp / "staged"
        output.mkdir()
        write(
            output / "notes.py",
            "out of a ``-----BEGIN PRIVATE KEY-----`` block\n",
        )
        report = public_action.scan_public_bundle(output)
        self.assertTrue(report["public"])

    def test_cleanup_failure_is_reported_and_marked(self) -> None:
        write(self.workflow, TOKEN_WORKFLOW)
        with mock.patch.object(
            public_action.shutil, "rmtree", side_effect=OSError("denied")
        ):
            with self.assertRaises(public_action.PublicBundleError) as caught:
                self.stage()
        report = caught.exception.report
        self.assertTrue(report["rejected"])
        self.assertFalse(report["output_removed"])
        self.assertIn("denied", report["cleanup_error"])
        self.assertIn("cleanup failed", str(caught.exception))
        marker = self.out / public_action.REJECTED_MARKER_NAME
        self.assertTrue(marker.is_file())
        self.assertIn("REJECTED", marker.read_text(encoding="utf-8"))

    def test_live_root_key_material_fails(self) -> None:
        write(self.source / "root/live.key", "opaque key material\n")

        def fake_stage(source, output, **_kwargs):
            source_path = Path(source)
            output_path = Path(output)
            shutil.copytree(source_path, output_path)
            manifest = {
                "schema": "change-harness/distribution-manifest/v0.1",
                "source_commit": None,
                "source_dirty": False,
                "generated_at": None,
                "file_count": 1,
                "files": [],
                "manifest_digest": "sha256:" + "0" * 64,
            }
            write(
                output_path / "distribution-manifest.json",
                json.dumps(manifest),
            )
            return manifest

        with mock.patch.object(
            public_action.build_action_bundle,
            "stage_bundle",
            side_effect=fake_stage,
        ):
            with self.assertRaises(public_action.PublicBundleError) as caught:
                self.stage()
        self.assertIn(
            "live-root-key",
            [item["code"] for item in caught.exception.report["violations"]],
        )
        self.assertFalse(self.out.exists())

    def test_staged_symlink_is_refused(self) -> None:
        output = self.temp / "staged"
        output.mkdir()
        write(output / "real.txt", "ok\n")
        try:
            os.symlink(output / "real.txt", output / "link.txt")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not available on this platform")
        report = public_action.scan_public_bundle(output)
        self.assertFalse(report["public"])
        self.assertIn(
            "symlink", [item["code"] for item in report["violations"]]
        )


class BomEncodingTests(PublicActionFixture):
    def setUp(self) -> None:
        super().setUp()
        build_source(self.source)

    def test_utf16le_mechanism_token_is_a_violation(self) -> None:
        write_bom(
            self.source / "scripts" / "utf16.txt",
            "token = secrets.mechanism_token\n",
            "utf-16-le",
        )
        with self.assertRaises(public_action.PublicBundleError) as caught:
            self.stage()
        report = caught.exception.report
        self.assertFalse(report["public"])
        self.assertIn(
            "mechanism-token",
            [item["code"] for item in report["violations"]],
        )
        self.assertFalse(self.out.exists())

    def test_utf16be_private_source_is_a_violation(self) -> None:
        write_bom(
            self.source / "README.md",
            "See Agentic-Harness-Stack/change-harness for details.\n",
            "utf-16-be",
        )
        with self.assertRaises(public_action.PublicBundleError) as caught:
            self.stage()
        report = caught.exception.report
        self.assertIn(
            "private-source",
            [item["code"] for item in report["violations"]],
        )
        self.assertFalse(self.out.exists())

    def test_utf32le_private_key_is_a_violation_on_direct_scan(self) -> None:
        self.out.mkdir()
        write_bom(
            self.out / "scripts" / "key.txt",
            "-----BEGIN PRIVATE KEY-----\n"
            "MIIBVQIBADANBgkqhkiG9w0BAQEFAASCAT8wggE7AgEAAkEA0Z3VS5JJcds3xfn\n"
            "-----END PRIVATE KEY-----\n",
            "utf-32-le",
        )
        report = public_action.scan_public_bundle(self.out)
        self.assertFalse(report["public"])
        self.assertIn(
            "private-key",
            [item["code"] for item in report["violations"]],
        )

    def test_bomless_utf16_mechanism_token_is_a_violation(self) -> None:
        self.out.mkdir()
        write(
            self.out / "scripts" / "utf16-nobom.txt",
            "secrets.mechanism_token".encode("utf-16-le"),
        )
        report = public_action.scan_public_bundle(self.out)
        self.assertFalse(report["public"])
        self.assertIn(
            "mechanism-token",
            [item["code"] for item in report["violations"]],
        )

    def test_utf8_bom_with_utf16_or_utf32_body_is_a_violation(self) -> None:
        markers = {
            "private-key": (
                "-----BEGIN PRIVATE KEY-----\n"
                "MIIBVQIBADANBgkqhkiG9w0BAQEFAASCAT8wggE7AgEAAkEA0Z3VS5JJcds3xfn\n"
                "-----END PRIVATE KEY-----\n",
                "private-key",
            ),
            "mechanism-token": (
                "token = secrets.mechanism_token\n",
                "mechanism-token",
            ),
            "private-source": (
                "source = Agentic-Harness-Stack/change-harness\n",
                "private-source",
            ),
        }
        for encoding in (
            "utf-16-le",
            "utf-16-be",
            "utf-32-le",
            "utf-32-be",
        ):
            for label, (text, code) in markers.items():
                with self.subTest(encoding=encoding, marker=label):
                    output = self.temp / f"scan-{encoding}-{label}"
                    output.mkdir()
                    write(
                        output / "scripts" / "mismatch.txt",
                        codecs.BOM_UTF8 + text.encode(encoding),
                    )
                    report = public_action.scan_public_bundle(output)
                    self.assertFalse(report["public"])
                    self.assertIn(
                        code,
                        [item["code"] for item in report["violations"]],
                    )

    def test_invalid_bom_is_an_encoding_violation(self) -> None:
        self.out.mkdir()
        write(self.out / "scripts" / "bad-bom.txt", codecs.BOM_UTF16_LE + b"\x00")
        report = public_action.scan_public_bundle(self.out)
        self.assertFalse(report["public"])
        self.assertIn(
            "encoding",
            [item["code"] for item in report["violations"]],
        )


class RealCheckoutTests(unittest.TestCase):
    def test_real_bundle_is_refused_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "bundle"
            with self.assertRaises(public_action.PublicBundleError) as caught:
                public_action.stage_public_bundle(REPO, output)
            report = caught.exception.report
            self.assertFalse(report["public"])
            self.assertIn(
                "mechanism-token",
                [item["code"] for item in report["violations"]],
            )
            self.assertFalse(output.exists())

    def test_real_bundle_stays_non_public_with_private_token_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "bundle"
            with self.assertRaises(public_action.PublicBundleError) as caught:
                public_action.stage_public_bundle(
                    REPO, output, allow_private_token=True
                )
            report = caught.exception.report
            self.assertFalse(report["public"])
            self.assertNotEqual(report["violations"], [])
            self.assertNotEqual(report["allowed_private_token_references"], [])
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
