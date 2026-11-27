"""Behaviour of ``ch root sign`` and ``ch root verify`` (unittest style).

CI runs ``python -m unittest discover -s tests``, so these tests are plain
``unittest`` cases; pytest runs the same file. The signer and verifier are fakes
so nothing needs cosign or a real root key, and every file lives under a
``TemporaryDirectory`` (no real HOME is touched).
"""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from change_harness import cli, root_sign

DOCUMENT = {"schema": "change-harness/trust-policy/v0.1", "root": "root:alice"}


def write_document(path: Path, payload: dict | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload or DOCUMENT, indent=2), encoding="utf-8")
    return path


def fake_signer(payload: bytes) -> str:
    # Real signing is injected; the tests only need a deterministic token.
    return "sig:" + root_sign.document_fingerprint(payload)


def fake_verifier(payload: bytes, signature: str) -> bool:
    return signature == "sig:" + root_sign.document_fingerprint(payload)


class TempDirCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def sign(self, document: Path, **kwargs) -> dict:
        kwargs.setdefault("confirm", lambda _summary: True)
        return root_sign.sign_document(
            document,
            key_id="root:alice",
            signer=fake_signer,
            out_stream=io.StringIO(),
            **kwargs,
        )

    def verify(self, document: Path, bundle: Path, **kwargs):
        kwargs.setdefault("verifier", fake_verifier)
        return root_sign.verify_root_document(document, bundle, **kwargs)

    def run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()


class TestOperatorConfirmation(unittest.TestCase):
    def test_non_tty_stdin_is_refused(self) -> None:
        with self.assertRaises(root_sign.RootSignRefused) as caught:
            root_sign.operator_confirmed("sign? ", stdin_is_tty=False, out=io.StringIO())
        self.assertIn("not a terminal", str(caught.exception))

    def test_declined_answer_is_false(self) -> None:
        accepted = root_sign.operator_confirmed(
            "sign? ", stdin_is_tty=True, read_line=lambda: "n\n", out=io.StringIO()
        )
        self.assertFalse(accepted)

    def test_yes_answer_is_true(self) -> None:
        accepted = root_sign.operator_confirmed(
            "sign? ", stdin_is_tty=True, read_line=lambda: "YES\n", out=io.StringIO()
        )
        self.assertTrue(accepted)


class TestSign(TempDirCase):
    def test_signed_document_verifies_ok(self) -> None:
        document = write_document(self.root / "root" / "trust-policy.json")
        result = self.sign(document)

        bundle = Path(result["bundle"])
        self.assertEqual(bundle, self.root / "root" / "trust-policy.bundle")
        self.assertTrue(bundle.is_file())
        envelope = json.loads(bundle.read_text(encoding="utf-8"))
        self.assertEqual(envelope["fingerprint"], result["fingerprint"])
        self.assertEqual(envelope["schema"], root_sign.ROOT_SIGNATURE_SCHEMA)

        verdict = self.verify(document, bundle)
        self.assertEqual(verdict.verdict, root_sign.VERDICT_OK)
        self.assertEqual(verdict.exit_code, 0)

    def test_refused_confirmation_writes_nothing(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        bundle = self.root / "out.bundle"

        with self.assertRaises(root_sign.RootSignRefused):
            root_sign.sign_document(
                document,
                key_id="root:alice",
                signer=fake_signer,
                out=bundle,
                confirm=lambda _summary: False,
                out_stream=io.StringIO(),
            )

        self.assertFalse(bundle.exists())
        self.assertEqual([p.name for p in self.root.iterdir()], ["trust-policy.json"])

    def test_non_tty_cli_refuses_without_writing(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        argv = [
            "root", "sign",
            "--document", str(document),
            "--key", str(self.root / "root.key"),
            "--key-id", "root:alice",
        ]
        with mock.patch.object(root_sign.sys.stdin, "isatty", return_value=False, create=True):
            code, _out, err = self.run_cli(argv)

        self.assertNotEqual(code, 0)
        self.assertIn("not a terminal", err)
        self.assertFalse((self.root / "trust-policy.bundle").exists())

    def test_existing_bundle_requires_force(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        self.sign(document)
        with self.assertRaises(root_sign.RootSignError):
            self.sign(document)

    def test_failed_signing_leaves_no_partial_file(self) -> None:
        document = write_document(self.root / "trust-policy.json")

        def broken(_payload: bytes) -> str:
            raise RuntimeError("cosign exploded")

        with self.assertRaises(RuntimeError):
            root_sign.sign_document(
                document,
                key_id="root:alice",
                signer=broken,
                confirm=lambda _summary: True,
                out_stream=io.StringIO(),
            )

        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["trust-policy.json"])

    def test_non_json_document_is_refused(self) -> None:
        document = self.root / "notes.txt"
        document.write_text("not json\n", encoding="utf-8")
        with self.assertRaises(root_sign.RootSignError):
            self.sign(document)


class TestVerify(TempDirCase):
    def test_tampered_document_is_mismatch(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        bundle = Path(self.sign(document)["bundle"])
        write_document(document, {**DOCUMENT, "root": "root:mallory"})

        verdict = self.verify(document, bundle)
        self.assertEqual(verdict.verdict, root_sign.VERDICT_MISMATCH)
        self.assertNotEqual(verdict.exit_code, 0)

    def test_missing_bundle_is_unavailable(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        verdict = self.verify(document, self.root / "absent.bundle")
        self.assertEqual(verdict.verdict, root_sign.VERDICT_UNAVAILABLE)

    def test_missing_document_is_unavailable(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        bundle = Path(self.sign(document)["bundle"])
        document.unlink()
        verdict = self.verify(document, bundle)
        self.assertEqual(verdict.verdict, root_sign.VERDICT_UNAVAILABLE)

    def test_missing_key_is_unavailable_not_ok(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        bundle = Path(self.sign(document)["bundle"])
        verdict = self.verify(document, bundle, verifier=None)
        self.assertEqual(verdict.verdict, root_sign.VERDICT_UNAVAILABLE)
        self.assertIn("no public key", verdict.detail)

    def test_wrong_signature_is_unavailable(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        bundle = Path(self.sign(document)["bundle"])
        verdict = self.verify(document, bundle, verifier=lambda _p, _s: False)
        self.assertEqual(verdict.verdict, root_sign.VERDICT_UNAVAILABLE)

    def test_untrusted_key_id_is_unavailable(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        bundle = Path(self.sign(document)["bundle"])
        verdict = self.verify(document, bundle, known_key_ids={"root:bob"})
        self.assertEqual(verdict.verdict, root_sign.VERDICT_UNAVAILABLE)

    def test_cli_missing_public_key_json_is_unavailable(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        bundle = Path(self.sign(document)["bundle"])
        code, out, _err = self.run_cli([
            "root", "verify",
            "--document", str(document),
            "--bundle", str(bundle),
            "--public-key", str(self.root / "absent.pem"),
            "--json",
        ])
        payload = json.loads(out)
        self.assertEqual(code, root_sign.EXIT_CODES[root_sign.VERDICT_UNAVAILABLE])
        self.assertEqual(payload["verdict"], root_sign.VERDICT_UNAVAILABLE)
        self.assertIs(payload["ok"], False)

    def test_cli_mismatch_exit_code(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        bundle = Path(self.sign(document)["bundle"])
        write_document(document, {**DOCUMENT, "root": "root:mallory"})

        code, out, _err = self.run_cli([
            "root", "verify", "--document", str(document), "--bundle", str(bundle), "--json",
        ])
        payload = json.loads(out)
        self.assertEqual(code, root_sign.EXIT_CODES[root_sign.VERDICT_MISMATCH])
        self.assertEqual(payload["verdict"], root_sign.VERDICT_MISMATCH)

    def test_cli_human_output_agrees_with_verdict(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        bundle = Path(self.sign(document)["bundle"])
        write_document(document, {**DOCUMENT, "root": "root:mallory"})

        code, out, _err = self.run_cli([
            "root", "verify", "--document", str(document), "--bundle", str(bundle),
        ])
        self.assertEqual(code, root_sign.EXIT_CODES[root_sign.VERDICT_MISMATCH])
        self.assertIn("MISMATCH", out)
        self.assertIn("verdict:     mismatch", out)


class TestVerdictVocabulary(TempDirCase):
    def test_every_verdict_has_an_exit_code(self) -> None:
        self.assertEqual(set(root_sign.EXIT_CODES), set(root_sign.VERDICTS))
        self.assertEqual(root_sign.EXIT_CODES[root_sign.VERDICT_OK], 0)
        for verdict, code in root_sign.EXIT_CODES.items():
            if verdict != root_sign.VERDICT_OK:
                self.assertNotEqual(code, 0)

    def test_ok_requires_both_signature_and_digest(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        bundle = Path(self.sign(document)["bundle"])
        # Same file name, different bytes: the digest is what must catch it.
        # A different *name* is refused earlier as `unavailable` (see
        # test_bundle_for_another_document_is_unavailable).
        tampered = write_document(self.root / "tampered" / "trust-policy.json", {**DOCUMENT, "epoch": 7})
        self.assertEqual(self.verify(tampered, bundle).verdict, root_sign.VERDICT_MISMATCH)
        self.assertEqual(self.verify(document, bundle).verdict, root_sign.VERDICT_OK)

    def test_bundle_for_another_document_is_unavailable(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        bundle = Path(self.sign(document)["bundle"])
        other = write_document(self.root / "other.json", {**DOCUMENT, "schema": "x"})
        result = self.verify(other, bundle)
        self.assertEqual(result.verdict, root_sign.VERDICT_UNAVAILABLE)
        self.assertIn("names a different document", result.detail)


class TestCorruptBundle(unittest.TestCase):
    """A bundle that is not JSON must degrade to `unavailable`, never raise."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_truncated_bundle_is_unavailable(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        bundle = self.root / "broken.bundle"
        bundle.write_text('{"schema": "change-harness/root-signature/v0.1",', encoding="utf-8")
        result = root_sign.verify_root_document(document, bundle, verifier=fake_verifier)
        self.assertEqual(result.verdict, root_sign.VERDICT_UNAVAILABLE)
        self.assertIn("not valid JSON", result.detail)

    def test_cli_reports_unavailable_with_exit_code_without_traceback(self) -> None:
        document = write_document(self.root / "trust-policy.json")
        bundle = self.root / "broken.bundle"
        bundle.write_text("not json at all", encoding="utf-8")
        code, out, err = self.run_cli(
            ["root", "verify", "--document", str(document), "--bundle", str(bundle), "--json"]
        )
        self.assertEqual(code, root_sign.EXIT_CODES[root_sign.VERDICT_UNAVAILABLE])
        self.assertIn(root_sign.VERDICT_UNAVAILABLE, out)
        self.assertNotIn("Traceback", err)


if __name__ == "__main__":
    unittest.main()
