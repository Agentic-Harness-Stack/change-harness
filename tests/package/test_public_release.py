from __future__ import annotations

import codecs
import hashlib
import importlib.util
import json
import socket
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
SCRIPT = REPO / "scripts" / "ops" / "public_release.py"
DISTRIBUTION_REPO = "public-org/change-harness"
DISTRIBUTION_REF = "0123456789abcdef0123456789abcdef01234567"
GENERATED_AT = "2026-01-01T00:00:00Z"

if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

WORKFLOW = """\
name: change-harness-pr
on:
  workflow_call:
    secrets:
      onboard_app_id:
        description: >-
          App id whose installation can read the harness repository. Optional: empty
          falls back to secrets.mechanism_token, then to github.token.
        required: false
      mechanism_token:
        description: Optional read token for the private change-harness repository.
        required: false
jobs:
  preflight:
    runs-on: ubuntu-latest
    steps:
      - name: Warn when the harness checkout falls back off the App token
        env:
          MECHANISM_TOKEN: ${{ secrets.mechanism_token }}
        run: |
          if [ -n "$MECHANISM_TOKEN" ]; then
            echo "fallback"
          fi
      - uses: actions/checkout@v4
        with:
          repository: Agentic-Harness-Stack/change-harness
          token: ${{ steps.harness-token.outputs.token || secrets.mechanism_token || github.token }}
      - name: Deprecated fallback
        env:
          LEGACY: ${{ secrets.MECHANISM_TOKEN || github.token }}
      - uses: Agentic-Harness-Stack/change-harness/.github/workflows/change-harness-verify.yml@main
"""

VERIFY_WORKFLOW = """\
name: change-harness-verify
on:
  workflow_call:
jobs:
  verify:
    steps:
      - uses: actions/checkout@v4
        with:
          repository: Agentic-Harness-Stack/change-harness
          token: ${{ secrets.mechanism_token || github.token }}
"""

VERDICT_WORKFLOW = """\
name: change-harness-verdict
on:
  workflow_call:
    secrets:
      mechanism_token:
        description: Optional read token for the private change-harness repository.
        required: false
jobs:
  verdict:
    runs-on: ubuntu-latest
    steps:
      - run: echo ok
"""


def load_module():
    spec = importlib.util.spec_from_file_location(
        "public_release_under_test", SCRIPT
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


public_release = load_module()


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
    write(root / ".github/workflows/change-harness-pr.yml", WORKFLOW)
    write(root / ".github/workflows/change-harness-verify.yml", VERIFY_WORKFLOW)
    write(root / ".github/workflows/change-harness-verdict.yml", VERDICT_WORKFLOW)
    write(
        root / "scripts" / "notes.py",
        'UPSTREAM = "Agentic-Harness-Stack/change-harness"\n',
    )
    write(root / "src/change_harness/__init__.py", "__version__ = 'test'\n")
    write(
        root / "src/change_harness/local_ui/assets/index.html",
        '<input id="repo-path" placeholder="/home/you/src/repo">\n',
    )
    write(
        root / "src/change_harness/local_ui/api.py",
        'DOCS = "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/README.md"\n',
    )
    write(root / "policies/default.policy.json", "{}\n")
    write(root / "profiles/change-harness.json", "{}\n")
    write(root / "spec/schema.json", "{}\n")
    write(
        root / "gate/github/check.mjs",
        'export const repo = "Agentic-Harness-Stack/change-harness";\n',
    )
    write(root / "root/authority.example.yaml", "seats: []\n")
    write(root / "README.md", "# Public fixture\n")


def prepare(source: Path, output: Path, *, allow_dirty: bool = True) -> dict:
    return public_release.prepare_public_release(
        source,
        output,
        distribution_repo=DISTRIBUTION_REPO,
        distribution_ref=DISTRIBUTION_REF,
        generated_at=GENERATED_AT,
        allow_dirty=allow_dirty,
    )


class PublicReleaseFixture(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary.cleanup)
        self.temp = Path(self._temporary.name)
        self.source = self.temp / "checkout"
        self.out = self.temp / "bundle"
        build_source(self.source)


class SanitizedBundleTests(PublicReleaseFixture):
    def test_synthetic_private_source_sanitizes_to_public_bundle(self) -> None:
        report = prepare(self.source, self.out)
        self.assertTrue(report["public"], report)
        self.assertEqual(report["violations"], [])
        self.assertEqual(report["allowed_private_token_references"], [])
        self.assertIsNotNone(report["manifest_digest"])

        workflow = (
            self.out / ".github/workflows/change-harness-pr.yml"
        ).read_text(encoding="utf-8")
        self.assertNotIn("Warn when the harness checkout", workflow)
        self.assertNotIn("mechanism_token", workflow.lower())
        self.assertNotIn("MECHANISM_TOKEN", workflow)
        self.assertIn("falls back to github.token.", workflow)
        self.assertIn(
            "steps.harness-token.outputs.token || github.token", workflow
        )
        self.assertIn("${{ github.token }}", workflow)
        self.assertIn(
            "repository: ${{ job.workflow_repository }}", workflow
        )
        self.assertIn(
            "public-org/change-harness/.github/workflows/"
            "change-harness-verify.yml@" + DISTRIBUTION_REF,
            workflow,
        )

        index = (
            self.out / "src/change_harness/local_ui/assets/index.html"
        ).read_text(encoding="utf-8")
        self.assertIn("./path/to/repo", index)
        self.assertNotIn("/home/you/src/repo", index)

        verdict = (
            self.out / ".github/workflows/change-harness-verdict.yml"
        ).read_text(encoding="utf-8")
        self.assertNotIn("secrets:", verdict)
        self.assertNotIn("mechanism_token", verdict.lower())
        self.assertIn("workflow_call:", verdict)

    def test_no_private_token_or_source_remains_anywhere(self) -> None:
        prepare(self.source, self.out)
        for path in sorted(self.out.rglob("*")):
            if not path.is_file():
                continue
            data = path.read_bytes().lower()
            self.assertNotIn(b"mechanism_token", data, path)
            self.assertNotIn(
                b"agentic-harness-stack/change-harness", data, path
            )
            self.assertNotIn(b"/home/you/src/repo", data, path)

    def test_manifest_is_recomputed_and_deterministic(self) -> None:
        first = prepare(self.source, self.out)
        second = prepare(self.source, self.temp / "second")

        first_manifest = self.out / "distribution-manifest.json"
        second_manifest = self.temp / "second" / "distribution-manifest.json"
        self.assertEqual(
            first_manifest.read_bytes(), second_manifest.read_bytes()
        )
        self.assertEqual(
            first["manifest_digest"], second["manifest_digest"]
        )

        manifest = json.loads(first_manifest.read_text(encoding="utf-8"))
        files = [
            {
                "path": path.relative_to(self.out).as_posix(),
                "sha256": "sha256:"
                + hashlib.sha256(path.read_bytes()).hexdigest(),
                "bytes": path.stat().st_size,
            }
            for path in sorted(self.out.rglob("*"))
            if path.is_file()
            and path.name != "distribution-manifest.json"
        ]
        files.sort(key=lambda item: item["path"])
        self.assertEqual(manifest["generated_at"], GENERATED_AT)
        self.assertEqual(manifest["file_count"], len(files))
        self.assertEqual(manifest["files"], files)
        payload = {
            "schema": manifest["schema"],
            "source_commit": manifest["source_commit"],
            "source_dirty": manifest["source_dirty"],
            "audited_reuse_refs": manifest["audited_reuse_refs"],
            "file_count": manifest["file_count"],
            "files": manifest["files"],
        }
        self.assertEqual(
            manifest["manifest_digest"],
            public_release.build_action_bundle.manifest_digest(payload),
        )

    def test_staging_uses_no_network(self) -> None:
        with mock.patch.object(
            socket, "socket", side_effect=AssertionError("network used")
        ):
            with mock.patch.object(
                urllib.request,
                "urlopen",
                side_effect=AssertionError("network used"),
            ):
                report = prepare(self.source, self.out)
        self.assertTrue(report["public"])


class RefusalTests(PublicReleaseFixture):
    def test_refuses_output_inside_source(self) -> None:
        with self.assertRaises(
            public_release.build_action_bundle.BundleError
        ) as caught:
            prepare(self.source, self.source / "dist")
        self.assertIn("inside the source", str(caught.exception))
        self.assertFalse((self.source / "dist").exists())

    def test_rejects_private_distribution_repository(self) -> None:
        with self.assertRaises(ValueError):
            public_release.prepare_public_release(
                self.source,
                self.out,
                distribution_repo="Agentic-Harness-Stack/change-harness",
                distribution_ref=DISTRIBUTION_REF,
            )
        self.assertFalse(self.out.exists())

    def test_refuses_non_utf8_file_it_cannot_sanitize(self) -> None:
        write(
            self.source / "scripts" / "blob.bin",
            b"\xffmechanism_token\xff",
        )
        with self.assertRaises(public_release.PublicReleaseError):
            prepare(self.source, self.out)
        self.assertFalse(self.out.exists())

    def test_removes_output_when_absolute_path_remains(self) -> None:
        write(
            self.source / "scripts" / "leak.txt",
            "backup lives at /home/alice/private/repo\n",
        )
        with self.assertRaises(
            public_release.public_action.PublicBundleError
        ) as caught:
            prepare(self.source, self.out)
        report = caught.exception.report
        self.assertEqual(
            [item["code"] for item in report["violations"]],
            ["absolute-path"],
        )
        self.assertFalse(self.out.exists())

    def test_private_key_is_refused_before_output_exists(self) -> None:
        write(
            self.source / "scripts" / "notes.txt",
            "-----BEGIN PRIVATE KEY-----\n"
            "MIIBVQIBADANBgkqhkiG9w0BAQEFAASCAT8wggE7AgEAAkEA0Z3VS5JJcds3xfn\n"
            "-----END PRIVATE KEY-----\n",
        )
        with self.assertRaises(
            public_release.build_action_bundle.BundleError
        ):
            prepare(self.source, self.out)
        self.assertFalse(self.out.exists())


class RealRepositorySmokeTests(unittest.TestCase):
    def test_real_checkout_produces_a_clean_public_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "bundle"
            report = public_release.prepare_public_release(
                REPO,
                output,
                distribution_repo=DISTRIBUTION_REPO,
                distribution_ref=DISTRIBUTION_REF,
                generated_at=GENERATED_AT,
                allow_dirty=True,
            )
            self.assertTrue(report["public"], report)
            self.assertEqual(report["violations"], [])
            self.assertIsInstance(report["source_dirty"], bool)

            verify = (
                output / ".github/workflows/change-harness-verify.yml"
            ).read_text(encoding="utf-8")
            self.assertIn("repository: ${{ job.workflow_repository }}", verify)
            self.assertNotIn("Agentic-Harness-Stack/change-harness", verify)
            self.assertNotIn("mechanism_token", verify.lower())

            for path in sorted(output.rglob("*")):
                if not path.is_file():
                    continue
                data = path.read_bytes().lower()
                self.assertNotIn(b"mechanism_token", data, path)
                self.assertNotIn(
                    b"agentic-harness-stack/change-harness", data, path
                )


class BomTextTests(PublicReleaseFixture):
    def test_utf16le_mechanism_token_is_sanitized(self) -> None:
        write_bom(
            self.source / "scripts" / "utf16.txt",
            "token = secrets.mechanism_token\n",
            "utf-16-le",
        )
        report = prepare(self.source, self.out)
        self.assertTrue(report["public"], report)
        data = (self.out / "scripts" / "utf16.txt").read_bytes()
        self.assertTrue(data.startswith(codecs.BOM_UTF16_LE))
        decoded = public_release.build_action_bundle.decode_bom_text(data)
        self.assertIsNotNone(decoded)
        assert decoded is not None
        text, _bom, _encoding = decoded
        self.assertNotIn("mechanism_token", text.lower())
        self.assertIn("github.token", text)

    def test_utf16be_private_source_is_replaced(self) -> None:
        write_bom(
            self.source / "scripts" / "utf16be.txt",
            'SOURCE = "Agentic-Harness-Stack/change-harness"\n',
            "utf-16-be",
        )
        report = prepare(self.source, self.out)
        self.assertTrue(report["public"], report)
        data = (self.out / "scripts" / "utf16be.txt").read_bytes()
        decoded = public_release.build_action_bundle.decode_bom_text(data)
        self.assertIsNotNone(decoded)
        assert decoded is not None
        text = decoded[0]
        self.assertNotIn("Agentic-Harness-Stack/change-harness", text)
        self.assertIn(DISTRIBUTION_REPO, text)

    def test_utf32le_mechanism_token_is_sanitized(self) -> None:
        write_bom(
            self.source / "scripts" / "utf32.txt",
            "fallback = secrets.mechanism_token\n",
            "utf-32-le",
        )
        report = prepare(self.source, self.out)
        self.assertTrue(report["public"], report)
        data = (self.out / "scripts" / "utf32.txt").read_bytes()
        self.assertTrue(data.startswith(codecs.BOM_UTF32_LE))
        decoded = public_release.build_action_bundle.decode_bom_text(data)
        self.assertIsNotNone(decoded)
        assert decoded is not None
        self.assertNotIn("mechanism_token", decoded[0].lower())

    def test_utf32be_private_key_is_refused(self) -> None:
        write_bom(
            self.source / "scripts" / "utf32.key.txt",
            "-----BEGIN PRIVATE KEY-----\n"
            "MIIBVQIBADANBgkqhkiG9w0BAQEFAASCAT8wggE7AgEAAkEA0Z3VS5JJcds3xfn\n"
            "-----END PRIVATE KEY-----\n",
            "utf-32-be",
        )
        with self.assertRaises(
            public_release.build_action_bundle.BundleError
        ):
            prepare(self.source, self.out)
        self.assertFalse(self.out.exists())

    def test_utf8_bom_with_utf16_or_utf32_body_is_refused(self) -> None:
        markers = {
            "private-key": (
                "-----BEGIN PRIVATE KEY-----\n"
                "MIIBVQIBADANBgkqhkiG9w0BAQEFAASCAT8wggE7AgEAAkEA0Z3VS5JJcds3xfn\n"
                "-----END PRIVATE KEY-----\n"
            ),
            "mechanism-token": "token = secrets.mechanism_token\n",
            "private-source": (
                "source = Agentic-Harness-Stack/change-harness\n"
            ),
        }
        for encoding in (
            "utf-16-le",
            "utf-16-be",
            "utf-32-le",
            "utf-32-be",
        ):
            for label, text in markers.items():
                with self.subTest(encoding=encoding, marker=label):
                    output = self.temp / f"out-{encoding}-{label}"
                    write(
                        self.source / "scripts" / "mismatch.txt",
                        codecs.BOM_UTF8 + text.encode(encoding),
                    )
                    with self.assertRaises(
                        public_release.build_action_bundle.BundleError
                    ):
                        prepare(self.source, output)
                    self.assertFalse(output.exists())

    def test_utf8_bom_mismatch_is_refused_by_sanitizer(self) -> None:
        output = self.temp / "manual"
        output.mkdir()
        write(
            output / "mismatch.txt",
            codecs.BOM_UTF8
            + "token = secrets.mechanism_token\n".encode("utf-16-le"),
        )
        with self.assertRaises(public_release.PublicReleaseError):
            public_release._sanitize_staged_tree(
                output,
                distribution_repo=DISTRIBUTION_REPO,
                distribution_ref=DISTRIBUTION_REF,
            )

    def test_bomless_utf16_reference_is_refused(self) -> None:
        write(
            self.source / "scripts" / "utf16-nobom.txt",
            "secrets.mechanism_token".encode("utf-16-le"),
        )
        with self.assertRaises(public_release.PublicReleaseError):
            prepare(self.source, self.out)
        self.assertFalse(self.out.exists())

    def test_invalid_bom_body_is_refused(self) -> None:
        write(
            self.source / "scripts" / "bad-bom.txt",
            codecs.BOM_UTF16_LE + b"\x00",
        )
        with self.assertRaises(
            public_release.build_action_bundle.BundleError
        ):
            prepare(self.source, self.out)
        self.assertFalse(self.out.exists())


class WarnStepBoundaryTests(PublicReleaseFixture):
    def stage_workflow(self, workflow: str) -> str:
        write(
            self.source / ".github/workflows/change-harness-pr.yml",
            workflow,
        )
        report = prepare(self.source, self.out)
        self.assertTrue(report["public"], report)
        return (
            self.out / ".github/workflows/change-harness-pr.yml"
        ).read_text(encoding="utf-8")

    def test_warn_step_last_in_job_does_not_consume_next_job(self) -> None:
        text = self.stage_workflow(
            "name: change-harness-pr\n"
            "on: pull_request\n"
            "jobs:\n"
            "  first:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - name: Warn when the harness checkout falls back off the App token\n"
            "        env:\n"
            "          MECHANISM_TOKEN: ${{ secrets.mechanism_token }}\n"
            "        run: |\n"
            "          echo \"$MECHANISM_TOKEN\"\n"
            "  second:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - name: Keep me\n"
            "        run: echo keep\n"
        )
        self.assertNotIn("Warn when the harness checkout", text)
        self.assertIn("  second:", text)
        self.assertIn("name: Keep me", text)
        self.assertIn("echo keep", text)

    def test_warn_step_at_eof_is_removed(self) -> None:
        text = self.stage_workflow(
            "name: change-harness-pr\n"
            "on: pull_request\n"
            "jobs:\n"
            "  only:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - name: Warn when the harness checkout falls back off the App token\n"
            "        run: echo bye"
        )
        self.assertNotIn("Warn when the harness checkout", text)
        self.assertIn("  only:", text)

    def test_warn_step_with_tabbed_body_does_not_consume_next_job(self) -> None:
        text = self.stage_workflow(
            "name: change-harness-pr\n"
            "on: pull_request\n"
            "jobs:\n"
            "  first:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - name: Warn when the harness checkout falls back off the App token\n"
            "        run: |\n"
            "        \techo tabbed\n"
            "  second:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - name: Keep tabbed sibling\n"
            "        run: echo keep\n"
        )
        self.assertNotIn("Warn when the harness checkout", text)
        self.assertIn("  second:", text)
        self.assertIn("Keep tabbed sibling", text)

    def test_warn_step_followed_by_tab_indented_job_key(self) -> None:
        text = self.stage_workflow(
            "name: change-harness-pr\n"
            "on: pull_request\n"
            "jobs:\n"
            "  first:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - name: Warn when the harness checkout falls back off the App token\n"
            "        run: echo bye\n"
            "\tsecond:\n"
            "\t  runs-on: ubuntu-latest\n"
        )
        self.assertNotIn("Warn when the harness checkout", text)
        self.assertIn("\tsecond:", text)


class DirtySourceTests(PublicReleaseFixture):
    def test_unknown_or_dirty_source_is_refused_by_default(self) -> None:
        with self.assertRaises(
            public_release.public_action.PublicBundleError
        ) as caught:
            prepare(self.source, self.out, allow_dirty=False)
        report = caught.exception.report
        self.assertFalse(report["public"])
        self.assertTrue(report["source_dirty"])
        self.assertIn("allow_dirty", str(caught.exception))
        self.assertFalse(self.out.exists())

    def test_allow_dirty_reports_source_dirty(self) -> None:
        report = prepare(self.source, self.out, allow_dirty=True)
        self.assertTrue(report["public"], report)
        self.assertTrue(report["source_dirty"])

    def test_git_status_failure_is_dirty(self) -> None:
        with mock.patch.object(
            public_release.build_action_bundle.subprocess,
            "run",
            side_effect=OSError("git unavailable"),
        ):
            with self.assertRaises(
                public_release.public_action.PublicBundleError
            ) as caught:
                prepare(self.source, self.out, allow_dirty=False)
        self.assertTrue(caught.exception.report["source_dirty"])
        self.assertFalse(self.out.exists())

    def test_clean_git_checkout_passes_without_override(self) -> None:
        try:
            subprocess.run(
                ["git", "--version"], capture_output=True, check=True
            )
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git is not available")
        subprocess.run(["git", "init", "-q", str(self.source)], check=True)
        subprocess.run(
            ["git", "-C", str(self.source), "add", "-A"], check=True
        )
        subprocess.run(
            [
                "git",
                "-C",
                str(self.source),
                "-c",
                "user.email=test@example.com",
                "-c",
                "user.name=Test",
                "commit",
                "-q",
                "-m",
                "fixture",
            ],
            check=True,
        )
        report = prepare(self.source, self.out, allow_dirty=False)
        self.assertTrue(report["public"], report)
        self.assertFalse(report["source_dirty"])


class CleanupFailureTests(PublicReleaseFixture):
    def test_sanitize_failure_removes_output(self) -> None:
        with mock.patch.object(
            public_release,
            "_sanitize_staged_tree",
            side_effect=RuntimeError("sanitize boom"),
        ):
            with self.assertRaises(RuntimeError):
                prepare(self.source, self.out)
        self.assertFalse(self.out.exists())

    def test_recompute_failure_removes_output(self) -> None:
        with mock.patch.object(
            public_release,
            "_recompute_manifest",
            side_effect=RuntimeError("manifest boom"),
        ):
            with self.assertRaises(RuntimeError):
                prepare(self.source, self.out)
        self.assertFalse(self.out.exists())

    def test_sanitize_failure_reports_cleanup_failure(self) -> None:
        with mock.patch.object(
            public_release,
            "_sanitize_staged_tree",
            side_effect=RuntimeError("sanitize boom"),
        ):
            with mock.patch.object(
                public_release.public_action.shutil,
                "rmtree",
                side_effect=OSError("locked"),
            ):
                with self.assertRaises(
                    public_release.public_action.PublicBundleError
                ) as caught:
                    prepare(self.source, self.out)
        report = caught.exception.report
        self.assertFalse(report["public"])
        self.assertTrue(report["rejected"])
        self.assertFalse(report["output_removed"])
        self.assertIn("locked", report["cleanup_error"])
        self.assertTrue(
            (self.out / "PUBLIC_ACTION_REJECTED.txt").is_file()
        )


CARRIER_WORKFLOW = """\
name: change-harness-enforce
on:
  workflow_call:
    secrets:
      mechanism_token:
        description: Optional read token for the private change-harness repository.
        required: false
jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout consumer
        uses: actions/checkout@v4
        with:
          path: consumer
      - name: Resolve the harness repository owner and name
        run: echo resolve
      - name: Mint a token that can read the harness
        uses: actions/create-github-app-token@v1
      - name: Checkout change-harness
        uses: actions/checkout@v4
        with:
          repository: Agentic-Harness-Stack/change-harness
          ref: ${{ job.workflow_sha }}
          path: .change-harness
          token: ${{ steps.harness-token.outputs.token || secrets.mechanism_token || github.token }}
          persist-credentials: false
      - name: Use harness
        run: python3 .change-harness/scripts/check_lightweight_trust.py
  merge:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          repository: Agentic-Harness-Stack/change-harness
          ref: ${{ job.workflow_sha }}
          path: .change-harness
"""

PACKAGE_REF = (
    "ghcr.io/agentic-harness-stack/change-harness-tool"
    "@sha256:" + "a" * 64
)


def prepare_carrier(
    source: Path, output: Path, *, package_ref: str = PACKAGE_REF
) -> dict:
    return public_release.prepare_public_workflow_carrier(
        source,
        output,
        distribution_repo=DISTRIBUTION_REPO,
        distribution_ref=DISTRIBUTION_REF,
        package_ref=package_ref,
        generated_at=GENERATED_AT,
        allow_dirty=True,
    )


class PublicWorkflowCarrierTests(PublicReleaseFixture):
    def setUp(self) -> None:
        super().setUp()
        write(
            self.source / ".github/workflows/change-harness-enforce.yml",
            CARRIER_WORKFLOW,
        )
        self.carrier = self.temp / "carrier"

    def test_carrier_keeps_only_workflows_and_extracts_digest_pinned_package(
        self,
    ) -> None:
        report = prepare_carrier(self.source, self.carrier)
        self.assertTrue(report["public"], report)
        self.assertTrue(report["carrier"])
        self.assertEqual(report["package_ref"], PACKAGE_REF)
        self.assertEqual(report["checkout_replacements"], 2)
        self.assertIn("change-harness-enforce.yml", report["workflow_files"])

        workflow_files = sorted(
            path.relative_to(self.carrier).as_posix()
            for path in self.carrier.rglob("*")
            if path.is_file()
        )
        self.assertEqual(
            workflow_files,
            [
                ".github/workflows/change-harness-enforce.yml",
                ".github/workflows/change-harness-pr.yml",
                ".github/workflows/change-harness-verdict.yml",
                ".github/workflows/change-harness-verify.yml",
            ],
        )
        self.assertFalse((self.carrier / "scripts").exists())
        self.assertFalse((self.carrier / "src").exists())

        text = (
            self.carrier / ".github/workflows/change-harness-enforce.yml"
        ).read_text(encoding="utf-8")
        self.assertEqual(
            text.count("Fetch Change Harness bundle from GitHub Packages"), 2
        )
        self.assertIn(f"CHANGE_HARNESS_PACKAGE: {PACKAGE_REF}", text)
        self.assertIn('docker cp "$container_id:/change-harness/." .change-harness/', text)
        self.assertNotIn("repository: ${{ job.workflow_repository }}", text)
        self.assertNotIn("secrets.mechanism_token", text)
        self.assertNotIn("Agentic-Harness-Stack/change-harness", text)
        self.assertNotIn("Mint a token that can read the harness", text)
        self.assertNotIn("Resolve the harness repository owner and name", text)

    def test_carrier_rejects_unpinned_or_malformed_package_refs(self) -> None:
        for bad in (
            "ghcr.io/agentic-harness-stack/change-harness-tool:latest",
            "ghcr.io/agentic-harness-stack/change-harness-tool@sha256:abc",
            "docker.io/library/change-harness@sha256:" + "a" * 64,
            "ghcr.io/agentic-harness-stack/change-harness-tool@sha256:" + "A" * 64,
        ):
            with self.subTest(package_ref=bad):
                with self.assertRaises(ValueError):
                    prepare_carrier(self.source, self.carrier, package_ref=bad)
                self.assertFalse(self.carrier.exists())
        self.assertEqual(list(self.temp.glob(".*.carrier-*")), [])

    def test_carrier_failure_cleans_staging(self) -> None:
        write(
            self.source / ".github/workflows/change-harness-enforce.yml",
            "name: change-harness-enforce\non: workflow_call\njobs: {}\n",
        )
        with self.assertRaises(public_release.PublicReleaseError):
            prepare_carrier(self.source, self.carrier)
        self.assertFalse(self.carrier.exists())
        self.assertEqual(list(self.temp.glob(".*.carrier-*")), [])


class ManifestAuditedRefsTests(PublicReleaseFixture):
    def test_recomputed_manifest_preserves_audited_reuse_refs(self) -> None:
        audited = ["4e1536cb0d0875b5a6c50c3033e0bb836817bd68"]
        with mock.patch.object(
            public_release.build_action_bundle,
            "_audited_reuse_refs",
            return_value=audited,
        ):
            report = prepare(self.source, self.out)
        manifest = json.loads(
            (self.out / "distribution-manifest.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(manifest["audited_reuse_refs"], audited)
        payload = {
            "schema": manifest["schema"],
            "source_commit": manifest["source_commit"],
            "source_dirty": manifest["source_dirty"],
            "audited_reuse_refs": audited,
            "file_count": manifest["file_count"],
            "files": manifest["files"],
        }
        self.assertEqual(
            manifest["manifest_digest"],
            public_release.build_action_bundle.manifest_digest(payload),
        )
        self.assertEqual(report["manifest_digest"], manifest["manifest_digest"])


if __name__ == "__main__":
    unittest.main()
