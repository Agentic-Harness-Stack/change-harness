from __future__ import annotations

import codecs
import hashlib
import importlib.util
import json
import os
import socket
import subprocess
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
SCRIPT = REPO / "scripts" / "ops" / "build_action_bundle.py"

PRIVATE_PEM = (
    "-----BEGIN PRIVATE KEY-----\n"
    "MIIBVQIBADANBgkqhkiG9w0BAQEFAASCAT8wggE7AgEAAkEA0Z3VS5JJcds3xfn\n"
    "-----END PRIVATE KEY-----\n"
)


def load_module():
    spec = importlib.util.spec_from_file_location("build_action_bundle_under_test", SCRIPT)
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


build_action_bundle = load_module()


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
    write(root / ".github/workflows/change-harness-pr.yml", "name: change-harness-pr\n")
    write(root / ".github/workflows/change-harness-verdict.yml", "name: verdict\n")
    write(root / ".github/workflows/ci.yml", "name: ci\n")
    write(root / "scripts/check_thing.py", "print('check')\n")
    write(root / "scripts/ci/prepare_test_deps.sh", "#!/usr/bin/env bash\nset -euo pipefail\n")
    write(root / "scripts/host.pub", "ssh-ed25519 AAAA public\n")
    write(root / "scripts/deploy.key.example", "example key\n")
    write(root / "scripts/.env.example", "TOKEN=example\n")
    write(root / "scripts/.env", "TOKEN=secret\n")
    write(root / "scripts/deploy.key", "not a real key\n")
    write(root / "scripts/server.pem", "not a real certificate\n")
    write(root / "scripts/prod.secret", "not a real secret\n")
    write(root / "scripts/artifact.whl", b"PK\x03\x04")
    write(root / "scripts/__pycache__/check_thing.cpython-312.pyc", b"cache")
    write(root / "src/change_harness/__init__.py", "__version__ = 'test'\n")
    write(root / "src/change_harness/module.py", "VALUE = 1\n")
    write(root / "src/change_harness/__pycache__/module.cpython-312.pyc", b"cache")
    write(root / "policies/default.policy.json", "{}\n")
    write(root / "profiles/change-harness.json", "{}\n")
    write(root / "spec/schema.json", "{}\n")
    write(root / "gate/github/check_run.mjs", "export const ok = true;\n")
    write(root / "gate/github/node_modules/pkg/index.js", "module.exports = {};\n")
    write(root / "gate/admission-tests/test_invariants.py", "def test_ok():\n    pass\n")
    write(root / "root/authority.example.yaml", "seats: []\n")
    write(root / "root/seat-roster.example.json", "{}\n")
    write(root / "root/authority.yaml", "live: true\n")
    write(root / "root/self-hosted.json", "{}\n")
    write(root / "root/trustees.public.pem", "public but not a template\n")
    write(root / "root/trusted-evidence.pub", "public key\n")
    write(root / "tests/test_secret.py", "def test_secret():\n    pass\n")
    write(root / ".change-harness/state.json", "{}\n")
    write(root / "dist/package.whl", b"PK\x03\x04")
    write(root / "pyproject.toml", "[project]\nname = 'fixture'\n")
    write(root / "README.md", "# Fixture\n")
    write(root / "SECURITY.md", "# Security\n")
    write(root / "LICENSE", "Apache-2.0\n")


class BundleFixture(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary.cleanup)
        self.temp = Path(self._temporary.name)
        self.source = self.temp / "checkout"
        build_source(self.source)
        self.out = self.temp / "bundle"

    def stage(self, *, source=None, output=None, **kwargs):
        arguments = {
            "source_commit": "a" * 40,
            "generated_at": "2026-01-02T03:04:05Z",
        }
        arguments.update(kwargs)
        return build_action_bundle.stage_bundle(
            self.source if source is None else source,
            self.out if output is None else output,
            **arguments,
        )

    def staged_paths(self, manifest) -> list[str]:
        return [record["path"] for record in manifest["files"]]

    def test_required_files_are_present(self) -> None:
        manifest = self.stage()
        paths = set(self.staged_paths(manifest))
        required = {
            ".github/workflows/change-harness-pr.yml",
            ".github/workflows/change-harness-verdict.yml",
            "scripts/check_thing.py",
            "scripts/ci/prepare_test_deps.sh",
            "src/change_harness/__init__.py",
            "policies/default.policy.json",
            "profiles/change-harness.json",
            "spec/schema.json",
            "gate/github/check_run.mjs",
            "gate/admission-tests/test_invariants.py",
            "root/authority.example.yaml",
            "root/seat-roster.example.json",
            "pyproject.toml",
            "README.md",
            "SECURITY.md",
            "LICENSE",
        }
        self.assertTrue(required.issubset(paths), required - paths)
        self.assertTrue((self.out / "distribution-manifest.json").is_file())

    def test_private_and_live_files_are_excluded(self) -> None:
        manifest = self.stage()
        paths = set(self.staged_paths(manifest))
        excluded = {
            ".github/workflows/ci.yml",
            "root/authority.yaml",
            "root/self-hosted.json",
            "root/trustees.public.pem",
            "root/trusted-evidence.pub",
            "scripts/.env",
            "scripts/deploy.key",
            "scripts/server.pem",
            "scripts/prod.secret",
            "scripts/artifact.whl",
            "scripts/__pycache__/check_thing.cpython-312.pyc",
            "src/change_harness/__pycache__/module.cpython-312.pyc",
            "gate/github/node_modules/pkg/index.js",
            "tests/test_secret.py",
            ".change-harness/state.json",
            "dist/package.whl",
        }
        self.assertTrue(excluded.isdisjoint(paths), excluded & paths)
        self.assertTrue(all("__pycache__" not in path for path in paths))
        self.assertTrue(all(not path.endswith(".pyc") for path in paths))

    def test_public_key_and_example_env_are_kept(self) -> None:
        paths = set(self.staged_paths(self.stage()))
        self.assertIn("scripts/host.pub", paths)
        self.assertIn("scripts/deploy.key.example", paths)
        self.assertIn("scripts/.env.example", paths)

    def test_manifest_is_sorted_and_hashed(self) -> None:
        manifest = self.stage()
        paths = self.staged_paths(manifest)
        self.assertEqual(paths, sorted(paths))
        self.assertEqual(manifest["schema"], "change-harness/distribution-manifest/v0.1")
        self.assertEqual(manifest["source_commit"], "a" * 40)
        self.assertEqual(manifest["generated_at"], "2026-01-02T03:04:05Z")
        self.assertEqual(manifest["file_count"], len(paths))
        self.assertEqual(len(paths), len(set(paths)))
        self.assertNotIn("distribution-manifest.json", paths)
        for record in manifest["files"]:
            self.assertEqual(set(record), {"path", "sha256", "bytes"})
            staged = self.out / record["path"]
            self.assertTrue(staged.is_file(), record["path"])
            data = staged.read_bytes()
            self.assertEqual(record["sha256"], "sha256:" + hashlib.sha256(data).hexdigest())
            self.assertEqual(record["bytes"], len(data))
            self.assertFalse(Path(record["path"]).is_absolute())
            self.assertNotIn("..", Path(record["path"]).parts)

    def test_manifest_digest_is_stable(self) -> None:
        first = self.stage(output=self.temp / "first")
        second = self.stage(
            output=self.temp / "second",
            generated_at="2027-09-08T07:06:05Z",
        )
        self.assertNotEqual(first["generated_at"], second["generated_at"])
        self.assertEqual(first["manifest_digest"], second["manifest_digest"])
        self.assertEqual(
            [(record["path"], record["sha256"]) for record in first["files"]],
            [(record["path"], record["sha256"]) for record in second["files"]],
        )

    def test_manifest_digest_covers_payload_but_not_generated_at(self) -> None:
        manifest = self.stage()
        payload = {
            "schema": manifest["schema"],
            "source_commit": manifest["source_commit"],
            "source_dirty": manifest["source_dirty"],
            "audited_reuse_refs": manifest["audited_reuse_refs"],
            "file_count": manifest["file_count"],
            "files": manifest["files"],
        }
        canonical = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        expected = "sha256:" + hashlib.sha256(canonical).hexdigest()
        self.assertEqual(manifest["manifest_digest"], expected)

    def test_manifest_has_no_absolute_checkout_path(self) -> None:
        manifest = self.stage()
        serialized = json.dumps(manifest)
        self.assertNotIn(str(self.source), serialized)
        self.assertNotIn(str(self.source.resolve()), serialized)
        self.assertTrue(serialized.startswith("{"))

    def test_default_manifest_is_byte_identical_across_runs(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            first = self.stage(output=self.temp / "first", generated_at=None)
            first_bytes = (self.temp / "first" / "distribution-manifest.json").read_bytes()
            second = self.stage(output=self.temp / "second", generated_at=None)
            second_bytes = (self.temp / "second" / "distribution-manifest.json").read_bytes()
        self.assertEqual(first["manifest_digest"], second["manifest_digest"])
        self.assertEqual(first_bytes, second_bytes)

    def test_source_date_epoch_sets_generated_at(self) -> None:
        with mock.patch.dict(os.environ, {"SOURCE_DATE_EPOCH": "0"}):
            manifest = self.stage(generated_at=None)
        self.assertEqual(manifest["generated_at"], "1970-01-01T00:00:00Z")

    def test_staging_does_not_use_network(self) -> None:
        with mock.patch.object(socket, "socket", side_effect=AssertionError("network used")):
            with mock.patch(
                "urllib.request.urlopen", side_effect=AssertionError("network used")
            ):
                manifest = self.stage()
        self.assertGreater(manifest["file_count"], 0)


class OutputSafetyTests(BundleFixture):
    def test_refuses_output_inside_source(self) -> None:
        with self.assertRaisesRegex(build_action_bundle.BundleError, "inside the source"):
            self.stage(output=self.source / "dist")

    def test_refuses_output_containing_source(self) -> None:
        with self.assertRaisesRegex(build_action_bundle.BundleError, "contains the source"):
            self.stage(output=self.temp, force=True)

    def test_refuses_non_empty_output_without_force(self) -> None:
        self.out.mkdir()
        (self.out / "stale.txt").write_text("stale\n", encoding="utf-8")
        with self.assertRaisesRegex(build_action_bundle.BundleError, "not empty"):
            self.stage()
        manifest = self.stage(force=True)
        self.assertFalse((self.out / "stale.txt").exists())
        self.assertTrue((self.out / "distribution-manifest.json").is_file())
        self.assertGreater(manifest["file_count"], 0)

    def test_refuses_output_that_is_a_file(self) -> None:
        self.out.write_text("file\n", encoding="utf-8")
        with self.assertRaisesRegex(build_action_bundle.BundleError, "not a directory"):
            self.stage()

    def test_refuses_output_symlink(self) -> None:
        target = self.temp / "target"
        target.mkdir()
        link = self.temp / "link"
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not available on this platform")
        with self.assertRaisesRegex(build_action_bundle.BundleError, "symlink"):
            self.stage(output=link)

    def test_refuses_source_symlink(self) -> None:
        link = self.source / "scripts" / "linked.py"
        try:
            os.symlink(self.source / "scripts" / "check_thing.py", link)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not available on this platform")
        with self.assertRaisesRegex(build_action_bundle.BundleError, "symlink"):
            self.stage()

    def test_refuses_file_over_size_cap(self) -> None:
        write(self.source / "scripts" / "huge.py", b"x" * 4096)
        with self.assertRaisesRegex(build_action_bundle.BundleError, "2048-byte cap"):
            self.stage(max_file_size=2048)

    def test_refuses_private_key_block(self) -> None:
        write(self.source / "policies" / "notes.txt", PRIVATE_PEM)
        with self.assertRaisesRegex(build_action_bundle.BundleError, "private key material"):
            self.stage()

    def test_refuses_escaped_and_mid_line_private_key_blocks(self) -> None:
        body = "MIIBVQIBADANBgkqhkiG9w0BAQEFAASCAT8wggE7AgEAAkEA0Z3VS5JJcds3xfn"
        forms = {
            "escaped-newline": f'KEY = "-----BEGIN PRIVATE KEY-----\\n{body}\\n"\n',
            "double-escaped-newline": (
                f'KEY = "-----BEGIN PRIVATE KEY-----\\\\n{body}\\\\n"\n'
            ),
            "escaped-crlf": (
                f'KEY = "-----BEGIN PRIVATE KEY-----\\r\\n{body}\\r\\n"\n'
            ),
            "mid-line-real-newline": (
                f'KEY = """-----BEGIN PRIVATE KEY-----\n{body}\n"""\n'
            ),
            "escaped-short-body": (
                'KEY = "-----BEGIN PRIVATE KEY-----\\nAAAA"\n'
            ),
            "mid-line-short-body": (
                'KEY = """-----BEGIN PRIVATE KEY-----\nAAAA\n"""\n'
            ),
            "trailing-space-real-newline": (
                'KEY = "-----BEGIN PRIVATE KEY-----   \nAAAA"\n'
            ),
            "unicode-escaped": (
                'KEY = "-----BEGIN PRIVATE KEY-----\\u000aAAAA"\n'
            ),
            "hex-escaped": (
                'KEY = "-----BEGIN PRIVATE KEY-----\\x0aAAAA"\n'
            ),
            "octal-escaped": (
                'KEY = "-----BEGIN PRIVATE KEY-----\\012AAAA"\n'
            ),
        }
        for label, text in forms.items():
            with self.subTest(label=label):
                write(self.source / "scripts" / "leak.py", text)
                with self.assertRaisesRegex(
                    build_action_bundle.BundleError, "private key material"
                ):
                    self.stage()

    def test_refuses_credential_like_values(self) -> None:
        write(
            self.source / "scripts" / "leak.py",
            'TOKEN = "ghp_' + "a" * 36 + "\n",
        )
        with self.assertRaisesRegex(build_action_bundle.BundleError, "credential-like"):
            self.stage()

    def test_refuses_utf16_private_key_block(self) -> None:
        write_bom(
            self.source / "scripts" / "utf16.txt",
            PRIVATE_PEM,
            "utf-16-le",
        )
        with self.assertRaisesRegex(
            build_action_bundle.BundleError, "private key material"
        ):
            self.stage()

    def test_refuses_utf32_credential_like_value(self) -> None:
        write_bom(
            self.source / "scripts" / "utf32.txt",
            'TOKEN = "ghp_' + "a" * 36 + '"\n',
            "utf-32-be",
        )
        with self.assertRaisesRegex(
            build_action_bundle.BundleError, "credential-like"
        ):
            self.stage()

    def test_refuses_invalid_bom_body(self) -> None:
        write(
            self.source / "scripts" / "bad-bom.txt",
            codecs.BOM_UTF16_LE + b"\x00",
        )
        with self.assertRaisesRegex(
            build_action_bundle.BundleError, "byte-order mark"
        ):
            self.stage()

    def test_refuses_utf8_bom_with_utf16_or_utf32_body(self) -> None:
        markers = {
            "private-key": PRIVATE_PEM,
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
                    write(
                        self.source / "scripts" / "mismatch.txt",
                        codecs.BOM_UTF8 + text.encode(encoding),
                    )
                    with self.assertRaisesRegex(
                        build_action_bundle.BundleError, "encoding mismatch"
                    ):
                        self.stage()

    def test_stages_utf16_sanitizable_references(self) -> None:
        write_bom(
            self.source / "scripts" / "utf16-notes.txt",
            "token = secrets.mechanism_token\n"
            "source = Agentic-Harness-Stack/change-harness\n",
            "utf-16-le",
        )
        manifest = self.stage()
        self.assertIn("scripts/utf16-notes.txt", self.staged_paths(manifest))
        self.assertTrue(
            (
                self.out / "scripts" / "utf16-notes.txt"
            ).read_bytes().startswith(codecs.BOM_UTF16_LE)
        )

    def test_non_git_source_is_unknown_dirty(self) -> None:
        manifest = self.stage()
        self.assertTrue(manifest["source_dirty"])

    def test_git_status_failure_is_unknown_dirty(self) -> None:
        with mock.patch.object(
            build_action_bundle.subprocess,
            "run",
            side_effect=OSError("git unavailable"),
        ):
            manifest = self.stage()
        self.assertTrue(manifest["source_dirty"])

    def test_refuses_embedded_local_absolute_path(self) -> None:
        write(self.source / "spec" / "local.txt", f"root: {self.source}\n")
        with self.assertRaisesRegex(build_action_bundle.BundleError, "local checkout path"):
            self.stage()

    def test_refuses_empty_source(self) -> None:
        empty = self.temp / "empty"
        empty.mkdir()
        with self.assertRaisesRegex(build_action_bundle.BundleError, "no distribution files"):
            self.stage(source=empty, output=self.temp / "empty-out")

    def test_rejects_invalid_source_commit(self) -> None:
        with self.assertRaisesRegex(build_action_bundle.BundleError, "full Git commit SHA"):
            self.stage(source_commit="not-a-sha")

    def test_rejects_invalid_generated_at(self) -> None:
        with self.assertRaisesRegex(build_action_bundle.BundleError, "ISO-8601"):
            self.stage(generated_at="yesterday")

    def test_rejects_non_positive_size_cap(self) -> None:
        with self.assertRaisesRegex(build_action_bundle.BundleError, "must be positive"):
            self.stage(max_file_size=0)


class RealCheckoutTests(unittest.TestCase):
    def test_real_checkout_stages_public_surface(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "bundle"
            with mock.patch.object(
                socket, "socket", side_effect=AssertionError("network used")
            ):
                with mock.patch(
                    "urllib.request.urlopen", side_effect=AssertionError("network used")
                ):
                    manifest = build_action_bundle.stage_bundle(REPO, output)
            paths = {record["path"] for record in manifest["files"]}
            required = {
                ".github/workflows/change-harness-pr.yml",
                ".github/workflows/change-harness-verdict.yml",
                ".github/workflows/change-harness-enforce.yml",
                "scripts/ci/prepare_test_deps.sh",
                "scripts/trusted_tests.py",
                "src/change_harness/cli/main.py",
                "policies/change-harness.policy.json",
                "profiles/change-harness.json",
                "spec/admission/schemas/verification-profile.schema.json",
                "gate/github/check_run.mjs",
                "root/authority.example.yaml",
                "pyproject.toml",
                "README.md",
                "SECURITY.md",
                "LICENSE",
            }
            missing = required - paths
            self.assertFalse(missing, missing)
            self.assertTrue((output / "distribution-manifest.json").is_file())
            self.assertNotIn("root/self-hosted.json", paths)
            self.assertNotIn("root/trustees.public.pem", paths)
            self.assertFalse(any("__pycache__" in path for path in paths))
            self.assertFalse(any(path.endswith(".pyc") for path in paths))
            serialized = json.dumps(manifest)
            self.assertNotIn(str(REPO), serialized)
            completed = subprocess.run(
                ["git", "-C", str(REPO), "rev-parse", "--verify", "HEAD"],
                capture_output=True,
                text=True,
                check=False,
            )
            if completed.returncode == 0:
                self.assertEqual(manifest["source_commit"], completed.stdout.strip())


if __name__ == "__main__":
    unittest.main()
