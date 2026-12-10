"""Tests for generating and verifying a root seat registry from public keys."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import contextlib
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "scripts" / "root_registry.py"
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from change_harness.custody.registry import load_seat_registry  # noqa: E402
from root_registry import (  # noqa: E402
    BINDING_FIELDS,
    DEFAULT_EPOCH,
    DEFAULT_VERSION,
    SCHEMA,
    RootRegistryError,
    build_registry,
    canonical_registry_bytes,
    load_roster,
    main,
    read_public_key,
    registry_digest,
    sign_registry,
    verify_registry,
)

PUBLIC_KEY_A = """-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAESldSi/08p2KiXOvKL98SrXU2Qrwf
/Y99bXveujJVfKlHfwxehFQaKu3gZXKcT2YqK0T/2PVM4EklvepYP6vBmQ==
-----END PUBLIC KEY-----
"""

PUBLIC_KEY_B = """-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAETAlcSthvpPfnzUWvDN7GGisUqQLy
7/hbbwFPaftqgcIUk5iGS4KmV2x9zDiuqrbDfpNLCajjIZ5kCW2KJlYPVQ==
-----END PUBLIC KEY-----
"""


def pem_der(text: str) -> bytes:
    body = "".join(line for line in text.splitlines() if not line.startswith("-----"))
    return base64.b64decode(body)


def sha256_key_id(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def entry(seat: str, principal: str, **overrides: str) -> dict[str, str]:
    values = {
        "seat": seat,
        "principal": principal,
        "vendor": "vendor-a",
        "model_family": "model-a",
        "framework": "framework-a",
        "context": "context-a",
    }
    values.update(overrides)
    return values


def fake_signer(payload: bytes) -> str:
    return "test-signature:" + hashlib.sha256(payload).hexdigest()


def fake_verifier(payload: bytes, signature: str) -> bool:
    return signature == fake_signer(payload)


class RootRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.keys = self.tmp / "keys"
        self.keys.mkdir()
        self.out = self.tmp / "seat-registry.json"

    def write_key(self, agent: str, material: str | bytes) -> Path:
        path = self.keys / f"{agent}.pub"
        path.write_bytes(material if isinstance(material, bytes) else material.encode("utf-8"))
        return path

    def write_roster(self, data: object, name: str = "roster.json") -> Path:
        path = self.tmp / name
        path.write_text(json.dumps(data), encoding="utf-8", newline="\n")
        return path

    def run_cli(
        self,
        roster: Path,
        out: Path | None = None,
        extra: list[str] | None = None,
    ) -> int:
        with contextlib.redirect_stdout(io.StringIO()):
            return main(
                [
                    "--keys-dir",
                    str(self.keys),
                    "--roster",
                    str(roster),
                    "--out",
                    str(out or self.out),
                    *(extra or []),
                ]
            )

    def run_cli_error(self, roster: Path, out: Path | None = None) -> str:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.run_cli(roster, out)
        self.assertEqual(code, 2)
        return stderr.getvalue()

    def two_agent_setup(self) -> Path:
        self.write_key("kilo", PUBLIC_KEY_A)
        self.write_key("workbuddy", PUBLIC_KEY_B)
        return self.write_roster(
            {
                "kilo": entry("reviewer-2", "agent:kilo", vendor="vendor-b"),
                "workbuddy": entry("reviewer-1", "agent:workbuddy"),
            }
        )

    def single_agent_setup(self) -> Path:
        self.write_key("kilo", PUBLIC_KEY_A)
        return self.write_roster({"kilo": entry("reviewer-1", "agent:kilo")})

    def test_generates_sorted_candidate_without_signing(self) -> None:
        self.write_key("kilo", PUBLIC_KEY_A)
        self.write_key("workbuddy", PUBLIC_KEY_B)
        roster = self.write_roster(
            {
                "kilo": entry("reviewer-2", "agent:kilo", vendor="vendor-b"),
                "workbuddy": entry("reviewer-1", "agent:workbuddy"),
            }
        )

        self.assertEqual(self.run_cli(roster), 0)

        text = self.out.read_text(encoding="utf-8")
        data = json.loads(text)
        self.assertEqual(data["schema"], SCHEMA)
        self.assertEqual(data["version"], DEFAULT_VERSION)
        self.assertEqual(data["epoch"], DEFAULT_EPOCH)
        self.assertNotIn("signature", data)
        self.assertEqual([item["seat"] for item in data["bindings"]], ["reviewer-1", "reviewer-2"])
        for binding in data["bindings"]:
            self.assertEqual(list(binding), [*BINDING_FIELDS, "key_id"])
            self.assertRegex(binding["key_id"], r"^[0-9a-f]{64}$")
        self.assertEqual(
            data["bindings"][0],
            {
                **entry("reviewer-1", "agent:workbuddy"),
                "key_id": sha256_key_id(PUBLIC_KEY_B.encode("utf-8")),
            },
        )
        self.assertEqual(data["bindings"][1]["vendor"], "vendor-b")
        self.assertIn("not signed", data["description"].lower())
        self.assertIn("not a live", data["description"].lower())
        self.assertIn("manual", data["description"].lower())
        self.assertNotIn("PRIVATE", text)
        self.assertNotIn("-----BEGIN", text)
        self.assertTrue(text.endswith("\n"))

        loaded = load_seat_registry(self.out)
        self.assertEqual(
            set(loaded.key_ids),
            {("reviewer-1", "agent:workbuddy"), ("reviewer-2", "agent:kilo")},
        )
        self.assertFalse(loaded.signature_verified)

    def test_binds_requested_version_and_epoch(self) -> None:
        roster = self.single_agent_setup()
        document = build_registry(self.keys, roster, version=4, epoch=9)
        self.assertEqual(document["version"], 4)
        self.assertEqual(document["epoch"], 9)
        self.assertNotIn("signature", document)

        self.assertEqual(self.run_cli(roster, extra=["--version", "3", "--epoch", "2"]), 0)
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual((data["version"], data["epoch"]), (3, 2))

    def test_refuses_invalid_version_or_epoch(self) -> None:
        roster = self.single_agent_setup()
        cases = {
            "version-zero": {"version": 0},
            "version-bool": {"version": True},
            "version-string": {"version": "1"},
            "epoch-negative": {"epoch": -1},
            "epoch-bool": {"epoch": False},
            "epoch-string": {"epoch": "0"},
        }
        for name, kwargs in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(RootRegistryError):
                    build_registry(self.keys, roster, **kwargs)  # type: ignore[arg-type]

    def test_refuses_duplicate_key_id_across_agents(self) -> None:
        self.write_key("kilo", PUBLIC_KEY_A)
        self.write_key("workbuddy", PUBLIC_KEY_A)
        roster = self.write_roster(
            {
                "kilo": entry("reviewer-1", "agent:kilo"),
                "workbuddy": entry("reviewer-2", "agent:workbuddy"),
            }
        )
        with self.assertRaises(RootRegistryError) as raised:
            build_registry(self.keys, roster)
        self.assertIn("duplicate key_id", str(raised.exception))

    def test_signed_roundtrip_verifies_version_epoch_and_bindings(self) -> None:
        roster = self.two_agent_setup()
        document = build_registry(
            self.keys,
            roster,
            version=2,
            epoch=5,
            signer=fake_signer,
            key_id="root-key-1",
        )

        signature = document["signature"]
        self.assertEqual(signature["key_id"], "root-key-1")
        self.assertEqual(signature["digest"], registry_digest(document))
        self.assertEqual(
            base64.b64decode(signature["payload"]), canonical_registry_bytes(document)
        )
        self.assertIn("signed", document["description"].lower())

        loaded = verify_registry(
            document,
            fake_verifier,
            known_key_ids={"root-key-1"},
            expected_version=2,
            expected_epoch=5,
        )
        self.assertTrue(loaded.signature_verified)
        self.assertEqual(loaded.signature_key_id, "root-key-1")
        self.assertEqual(loaded.version, 2)
        self.assertEqual(loaded.epoch, 5)
        self.assertEqual(len(loaded.bindings), 2)
        self.assertIsNotNone(loaded.binding_for("reviewer-1", "agent:workbuddy"))

    def test_signature_covers_canonical_bytes_and_excludes_envelope(self) -> None:
        roster = self.single_agent_setup()
        unsigned = build_registry(self.keys, roster, version=1, epoch=0)
        signed = sign_registry(unsigned, key_id="root-key", signer=fake_signer)

        self.assertEqual(canonical_registry_bytes(unsigned), canonical_registry_bytes(signed))
        self.assertEqual(registry_digest(unsigned), registry_digest(signed))
        self.assertEqual(
            signed["signature"]["payload"],
            base64.b64encode(canonical_registry_bytes(unsigned)).decode("ascii"),
        )
        self.assertEqual(signed["signature"]["digest"], registry_digest(unsigned))
        self.assertEqual(signed["bindings"], unsigned["bindings"])

    def test_tampered_registry_is_refused(self) -> None:
        roster = self.single_agent_setup()
        document = build_registry(
            self.keys, roster, version=2, epoch=4, signer=fake_signer, key_id="root-key"
        )
        cases: dict[str, object] = {
            "binding": lambda data: data["bindings"][0].__setitem__("vendor", "evil"),
            "version": lambda data: data.__setitem__("version", 3),
            "epoch": lambda data: data.__setitem__("epoch", 5),
            "signature-value": lambda data: data["signature"].__setitem__("value", "forged"),
            "signature-payload": lambda data: data["signature"].__setitem__(
                "payload", base64.b64encode(b"other").decode("ascii")
            ),
            "signature-digest": lambda data: data["signature"].__setitem__(
                "digest", "sha256:" + "0" * 64
            ),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                tampered = json.loads(json.dumps(document))
                mutate(tampered)  # type: ignore[operator]
                with self.assertRaises(RootRegistryError):
                    verify_registry(tampered, fake_verifier, known_key_ids={"root-key"})

    def test_missing_signature_is_refused(self) -> None:
        roster = self.single_agent_setup()
        unsigned = build_registry(self.keys, roster)
        with self.assertRaises(RootRegistryError):
            verify_registry(unsigned, fake_verifier, known_key_ids={"root-key"})

    def test_wrong_signature_is_refused(self) -> None:
        roster = self.single_agent_setup()
        document = build_registry(
            self.keys, roster, signer=fake_signer, key_id="root-key"
        )
        with self.assertRaises(RootRegistryError):
            verify_registry(document, lambda payload, signature: False)
        forged = json.loads(json.dumps(document))
        forged["signature"]["value"] = "not-the-signature"
        with self.assertRaises(RootRegistryError):
            verify_registry(forged, fake_verifier)

    def test_unknown_key_id_is_refused(self) -> None:
        roster = self.single_agent_setup()
        document = build_registry(
            self.keys, roster, signer=fake_signer, key_id="root-key"
        )
        with self.assertRaises(RootRegistryError) as raised:
            verify_registry(document, fake_verifier, known_key_ids={"other-key"})
        self.assertIn("unknown signature key_id", str(raised.exception))
        with self.assertRaises(RootRegistryError):
            verify_registry(document, {"other-key": fake_verifier})

    def test_version_and_epoch_mismatch_is_refused(self) -> None:
        roster = self.single_agent_setup()
        document = build_registry(
            self.keys, roster, version=2, epoch=4, signer=fake_signer, key_id="root-key"
        )
        verify_registry(document, fake_verifier, expected_version=2, expected_epoch=4)
        with self.assertRaises(RootRegistryError) as raised:
            verify_registry(document, fake_verifier, expected_version=3)
        self.assertIn("version mismatch", str(raised.exception))
        with self.assertRaises(RootRegistryError) as raised:
            verify_registry(document, fake_verifier, expected_epoch=5)
        self.assertIn("epoch mismatch", str(raised.exception))

    def test_sign_registry_rejects_bad_inputs_and_signer_output(self) -> None:
        roster = self.single_agent_setup()
        unsigned = build_registry(self.keys, roster)
        with self.assertRaises(RootRegistryError):
            sign_registry(unsigned, key_id="", signer=fake_signer)
        with self.assertRaises(RootRegistryError):
            sign_registry(unsigned, key_id="PRIVATE KEY", signer=fake_signer)
        with self.assertRaises(RootRegistryError):
            sign_registry(unsigned, key_id="root-key", signer=lambda payload: "")
        with self.assertRaises(RootRegistryError):
            sign_registry(
                unsigned, key_id="root-key", signer=lambda payload: "BEGIN PRIVATE KEY"
            )

    def test_signed_output_contains_no_private_material(self) -> None:
        roster = self.single_agent_setup()
        document = build_registry(
            self.keys, roster, signer=fake_signer, key_id="root-key"
        )
        text = json.dumps(document)
        self.assertNotIn("PRIVATE", text)
        self.assertNotIn("BEGIN", text)
        self.assertNotIn("-----", text)

    def test_key_id_is_sha256_of_exact_key_bytes_and_stable(self) -> None:
        key_path = self.write_key("kilo", PUBLIC_KEY_A)
        roster = self.write_roster({"kilo": entry("reviewer-1", "agent:kilo")})

        self.assertEqual(self.run_cli(roster), 0)
        first_text = self.out.read_text(encoding="utf-8")
        first = json.loads(first_text)["bindings"][0]["key_id"]

        self.assertEqual(first, sha256_key_id(key_path.read_bytes()))
        self.assertEqual(self.run_cli(roster), 0)
        self.assertEqual(self.out.read_text(encoding="utf-8"), first_text)

        key_path.write_bytes(PUBLIC_KEY_B.encode("utf-8"))
        self.assertEqual(self.run_cli(roster), 0)
        second = json.loads(self.out.read_text(encoding="utf-8"))["bindings"][0]["key_id"]
        self.assertEqual(second, sha256_key_id(PUBLIC_KEY_B.encode("utf-8")))
        self.assertNotEqual(first, second)

    def test_output_is_deterministic_across_roster_order(self) -> None:
        self.write_key("kilo", PUBLIC_KEY_A)
        self.write_key("workbuddy", PUBLIC_KEY_B)
        first_roster = self.write_roster(
            {
                "kilo": entry("reviewer-2", "agent:kilo"),
                "workbuddy": entry("reviewer-1", "agent:workbuddy"),
            },
            "first.json",
        )
        second_roster = self.write_roster(
            {
                "workbuddy": entry("reviewer-1", "agent:workbuddy"),
                "kilo": entry("reviewer-2", "agent:kilo"),
            },
            "second.json",
        )
        first_out = self.tmp / "first-out.json"
        second_out = self.tmp / "second-out.json"

        self.assertEqual(self.run_cli(first_roster, first_out), 0)
        self.assertEqual(self.run_cli(second_roster, second_out), 0)
        self.assertEqual(first_out.read_bytes(), second_out.read_bytes())

    def test_accepts_base64_der_public_key(self) -> None:
        encoded = base64.b64encode(pem_der(PUBLIC_KEY_A)).decode("ascii")
        wrapped = "\n".join(encoded[index : index + 64] for index in range(0, len(encoded), 64))
        key_path = self.write_key("kilo", wrapped + "\n")
        roster = self.write_roster({"kilo": entry("reviewer-1", "agent:kilo")})

        self.assertEqual(self.run_cli(roster), 0)
        binding = json.loads(self.out.read_text(encoding="utf-8"))["bindings"][0]
        self.assertEqual(binding["key_id"], sha256_key_id(key_path.read_bytes()))

    def test_refuses_missing_public_key(self) -> None:
        self.write_key("kilo", PUBLIC_KEY_A)
        roster = self.write_roster(
            {
                "kilo": entry("reviewer-1", "agent:kilo"),
                "workbuddy": entry("reviewer-2", "agent:workbuddy"),
            }
        )

        with self.assertRaises(RootRegistryError) as raised:
            build_registry(self.keys, roster)
        self.assertIn("missing public key", str(raised.exception))
        self.assertFalse(self.out.exists())
        self.assertIn("root-registry:", self.run_cli_error(roster))
        self.assertFalse(self.out.exists())

    def test_refuses_public_key_without_roster_entry(self) -> None:
        self.write_key("kilo", PUBLIC_KEY_A)
        self.write_key("extra", PUBLIC_KEY_B)
        roster = self.write_roster({"kilo": entry("reviewer-1", "agent:kilo")})

        with self.assertRaises(RootRegistryError) as raised:
            build_registry(self.keys, roster)
        self.assertIn("no roster entry", str(raised.exception))

    def test_refuses_empty_public_key(self) -> None:
        self.write_key("kilo", b"")
        roster = self.write_roster({"kilo": entry("reviewer-1", "agent:kilo")})

        with self.assertRaises(RootRegistryError) as raised:
            build_registry(self.keys, roster)
        self.assertIn("empty", str(raised.exception))

    def test_refuses_private_looking_public_key(self) -> None:
        roster = self.write_roster({"kilo": entry("reviewer-1", "agent:kilo")})
        materials = {
            "encrypted-cosign": "-----BEGIN ENCRYPTED COSIGN PRIVATE KEY-----\nAAAA\n"
            "-----END ENCRYPTED COSIGN PRIVATE KEY-----\n",
            "pkcs8": "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n",
            "prose": "this file mentions a PRIVATE KEY but is not one\n",
        }
        for name, material in materials.items():
            with self.subTest(case=name):
                self.write_key("kilo", material)
                with self.assertRaises(RootRegistryError) as raised:
                    build_registry(self.keys, roster)
                self.assertIn("private", str(raised.exception).lower())

    def test_never_reads_private_key_files(self) -> None:
        self.write_key("kilo", PUBLIC_KEY_A)
        (self.keys / "kilo.key").write_bytes(
            b"-----BEGIN PRIVATE KEY-----\nsecret\n-----END PRIVATE KEY-----\n"
        )
        roster = self.write_roster({"kilo": entry("reviewer-1", "agent:kilo")})
        read_paths: list[Path] = []
        original = Path.read_bytes

        def recording(candidate: Path) -> bytes:
            read_paths.append(Path(candidate))
            if Path(candidate).suffix == ".key":
                raise AssertionError(f"private key was read: {candidate}")
            return original(candidate)

        with mock.patch.object(Path, "read_bytes", recording):
            self.assertEqual(self.run_cli(roster), 0)

        self.assertTrue(read_paths)
        self.assertTrue(all(path.suffix == ".pub" for path in read_paths))
        self.assertNotIn("PRIVATE", self.out.read_text(encoding="utf-8"))

    def test_only_private_key_fails_without_reading_it(self) -> None:
        (self.keys / "kilo.key").write_bytes(
            b"-----BEGIN PRIVATE KEY-----\nsecret\n-----END PRIVATE KEY-----\n"
        )
        roster = self.write_roster({"kilo": entry("reviewer-1", "agent:kilo")})
        read_paths: list[Path] = []
        original = Path.read_bytes

        def recording(candidate: Path) -> bytes:
            read_paths.append(Path(candidate))
            return original(candidate)

        with mock.patch.object(Path, "read_bytes", recording):
            with self.assertRaises(RootRegistryError) as raised:
                build_registry(self.keys, roster)

        self.assertIn("no .pub public keys", str(raised.exception))
        self.assertFalse(read_paths, read_paths)

    def test_read_public_key_refuses_non_pub_path(self) -> None:
        private = self.tmp / "kilo.key"
        private.write_bytes(b"-----BEGIN PRIVATE KEY-----\nsecret\n-----END PRIVATE KEY-----\n")
        with mock.patch.object(Path, "read_bytes", side_effect=AssertionError("read attempted")):
            with self.assertRaises(RootRegistryError) as raised:
                read_public_key(private)
        self.assertIn(".pub", str(raised.exception))

    def test_refuses_unsafe_public_key_entries(self) -> None:
        roster = self.write_roster({"team": entry("reviewer-1", "agent:team")})
        (self.keys / "team.pub").mkdir()
        with self.assertRaises(RootRegistryError) as raised:
            build_registry(self.keys, roster)
        self.assertIn("unsafe", str(raised.exception))

        shutil.rmtree(self.keys / "team.pub")
        self.write_key("kilo", PUBLIC_KEY_A)
        (self.keys / "bad name.pub").write_bytes(PUBLIC_KEY_B.encode("utf-8"))
        roster = self.write_roster({"kilo": entry("reviewer-1", "agent:kilo")}, "kilo.json")
        with self.assertRaises(RootRegistryError) as raised:
            build_registry(self.keys, roster)
        self.assertIn("unsafe public key file name", str(raised.exception))

        (self.keys / "bad name.pub").unlink()
        (self.keys / ".pub").write_bytes(PUBLIC_KEY_B.encode("utf-8"))
        with self.assertRaises(RootRegistryError) as raised:
            build_registry(self.keys, roster)
        self.assertIn("unsafe public key file name", str(raised.exception))

    def test_refuses_malformed_key_material(self) -> None:
        roster = self.write_roster({"kilo": entry("reviewer-1", "agent:kilo")})
        materials = {
            "garbage": "not a key\n",
            "wrong-pem": "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n",
            "not-der-sequence": base64.b64encode(b"\x01" * 64).decode("ascii") + "\n",
            "base64-of-pem-text": base64.b64encode(PUBLIC_KEY_A.encode("utf-8")).decode("ascii"),
        }
        for name, material in materials.items():
            with self.subTest(case=name):
                self.write_key("kilo", material)
                with self.assertRaises(RootRegistryError):
                    build_registry(self.keys, roster)

    def test_refuses_invalid_roster(self) -> None:
        good = entry("reviewer-1", "agent:kilo")
        cases: dict[str, object] = {
            "not-object": [],
            "empty": {},
            "entry-not-object": {"kilo": "nope"},
            "missing-field": {"kilo": {key: value for key, value in good.items() if key != "seat"}},
            "unknown-field": {"kilo": {**good, "extra": "x"}},
            "empty-value": {"kilo": {**good, "vendor": "   "}},
            "non-string": {"kilo": {**good, "seat": 1}},
            "unsafe-agent": {"../kilo": good},
            "duplicate-seat": {
                "kilo": good,
                "workbuddy": entry("reviewer-1", "agent:workbuddy"),
            },
            "duplicate-principal": {
                "kilo": good,
                "workbuddy": entry("reviewer-2", "agent:kilo"),
            },
        }
        for name, data in cases.items():
            with self.subTest(case=name):
                path = self.write_roster(data, f"{name}.json")
                with self.assertRaises(RootRegistryError):
                    load_roster(path)

    def test_refuses_invalid_roster_json(self) -> None:
        path = self.tmp / "broken.json"
        path.write_text("{not json", encoding="utf-8", newline="\n")
        with self.assertRaises(RootRegistryError):
            load_roster(path)

    def test_refuses_output_inside_keys_directory(self) -> None:
        self.write_key("kilo", PUBLIC_KEY_A)
        roster = self.write_roster({"kilo": entry("reviewer-1", "agent:kilo")})
        out = self.keys / "seat-registry.json"

        self.assertIn("root-registry:", self.run_cli_error(roster, out))
        self.assertFalse(out.exists())

    def test_refuses_output_directory(self) -> None:
        self.write_key("kilo", PUBLIC_KEY_A)
        roster = self.write_roster({"kilo": entry("reviewer-1", "agent:kilo")})
        out = self.tmp / "out-dir"
        out.mkdir()

        self.assertIn("root-registry:", self.run_cli_error(roster, out))

    def test_cli_end_to_end(self) -> None:
        self.write_key("kilo", PUBLIC_KEY_A)
        roster = self.write_roster({"kilo": entry("reviewer-1", "agent:kilo")})
        command = [
            sys.executable,
            str(SCRIPT),
            "--keys-dir",
            str(self.keys),
            "--roster",
            str(roster),
            "--out",
            str(self.out),
        ]

        completed = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertTrue(self.out.is_file())

        missing = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--keys-dir",
                str(self.tmp / "missing"),
                "--roster",
                str(roster),
                "--out",
                str(self.out),
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(missing.returncode, 2)
        self.assertIn("root-registry:", missing.stderr)


if __name__ == "__main__":
    unittest.main()
