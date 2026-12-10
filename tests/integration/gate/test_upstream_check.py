from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import copy
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "upstream" / "upstream_check.py"
SCHEMA = REPO_ROOT / "spec" / "upstream" / "schema.json"
PINS = REPO_ROOT / "upstream" / "pins.yaml"
COMPATIBILITY = REPO_ROOT / "upstream" / "compatibility.json"
TODAY = date(2026, 11, 24)
REPO_TODAY = date(2026, 12, 7)
COMMIT = "a" * 40
DIGEST = "sha256:" + "b" * 64


def load_module():
    spec = importlib.util.spec_from_file_location(
        "upstream_check_under_test", SCRIPT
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
        sys.modules.pop(spec.name, None)
    return module


def binary_pin(**overrides):
    pin = {
        "id": "example-tool",
        "repo": "example/tool",
        "seam": "example-seam",
        "kind": "binary",
        "channel": "production",
        "status": "active",
        "version": "1.2.3",
        "ref": "v1.2.3",
        "commit": COMMIT,
        "digest": DIGEST,
        "license": "Apache-2.0",
        "owner": "ralf003",
        "last_verified": "2026-11-01",
        "expires": "2026-12-01",
        "compatibility_key": "tool",
    }
    pin.update(overrides)
    return pin


def pins_document(*entries, **overrides):
    document = {
        "version": 1,
        "updated_at": "2026-11-24",
        "policy": "test policy",
        "upstreams": list(entries),
    }
    document.update(overrides)
    return document


def compatibility_document(**overrides):
    table = {"change_harness": "0.1.x", "tool": "1.2.3"}
    table.update(overrides)
    return {"v0.1": table}


class UpstreamCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.module = load_module()

    def evaluate(self, pins, compatibility, **kwargs):
        return self.module.evaluate(
            pins, compatibility, today=TODAY, **kwargs
        )

    def assert_valid(self, report) -> None:
        self.assertEqual(report.errors, ())

    def assert_error_contains(self, report, text: str) -> None:
        self.assertTrue(
            any(text in error for error in report.errors),
            f"expected {text!r} in {report.errors!r}",
        )

    def test_minimal_production_binary_pin_is_valid(self) -> None:
        report = self.evaluate(
            pins_document(binary_pin()), compatibility_document()
        )

        self.assert_valid(report)
        self.assertEqual(report.entries, 1)
        self.assertEqual(report.warnings, ())

    def test_production_pending_is_rejected(self) -> None:
        report = self.evaluate(
            pins_document(binary_pin(status="pending")),
            compatibility_document(),
        )

        self.assert_error_contains(report, "still pending")

    def test_production_missing_provenance_is_rejected(self) -> None:
        for field in ("commit", "digest", "license", "owner", "expires"):
            with self.subTest(field=field):
                pin = binary_pin()
                del pin[field]
                report = self.evaluate(
                    pins_document(pin), compatibility_document()
                )
                self.assert_error_contains(report, f"missing required field {field!r}")

    def test_fake_values_are_rejected(self) -> None:
        cases = (
            ("commit", "api-version"),
            ("digest", "api-version"),
            ("ref", "pending"),
            ("license", "tbd"),
            ("owner", "TODO"),
            ("version", "unknown"),
        )
        for field, value in cases:
            with self.subTest(field=field):
                report = self.evaluate(
                    pins_document(binary_pin(**{field: value})),
                    compatibility_document(),
                )
                self.assert_error_contains(report, "placeholder")

    def test_api_version_header_is_not_a_placeholder(self) -> None:
        self.assertIsNone(
            self.module._fake_reason("X-GitHub-Api-Version: 2022-11-28")
        )
        self.assertIsNotNone(self.module._fake_reason("api-version"))

    def test_api_kind_does_not_require_commit_or_digest(self) -> None:
        pin = binary_pin(
            id="example-api",
            kind="api",
            ref="X-Example-Api-Version: 2022-11-28",
        )
        del pin["commit"]
        del pin["digest"]
        report = self.evaluate(
            pins_document(pin), compatibility_document(tool="1.2.3")
        )

        self.assert_valid(report)

    def test_api_kind_rejects_artifact_provenance(self) -> None:
        report = self.evaluate(
            pins_document(binary_pin(kind="api")),
            compatibility_document(),
        )

        self.assert_error_contains(report, "kind 'api' must not set 'commit'")

    def test_canary_pin_may_omit_commit_but_is_reported(self) -> None:
        pin = binary_pin(channel="canary")
        del pin["commit"]
        report = self.evaluate(pins_document(pin), compatibility_document())

        self.assert_valid(report)
        self.assertTrue(
            any("commit" in warning for warning in report.warnings),
            report.warnings,
        )

    def test_active_pin_requires_compatibility_entry(self) -> None:
        report = self.evaluate(
            pins_document(binary_pin()),
            {"v0.1": {"change_harness": "0.1.x"}},
        )

        self.assert_error_contains(report, "no compatibility entry")

    def test_compatibility_version_must_match(self) -> None:
        report = self.evaluate(
            pins_document(binary_pin()),
            compatibility_document(tool="9.9.9"),
        )

        self.assert_error_contains(report, "does not match pinned version")

    def test_compatibility_placeholder_is_rejected(self) -> None:
        report = self.evaluate(
            pins_document(binary_pin()),
            compatibility_document(tool="pending"),
        )

        self.assert_error_contains(report, "placeholder")

    def test_expired_pin_is_rejected(self) -> None:
        report = self.evaluate(
            pins_document(binary_pin(expires="2026-11-23")),
            compatibility_document(),
        )

        self.assert_error_contains(report, "expired on 2026-11-23")

    def test_future_last_verified_is_rejected(self) -> None:
        report = self.evaluate(
            pins_document(binary_pin(last_verified="2026-11-25")),
            compatibility_document(),
        )

        self.assert_error_contains(report, "is in the future")

    def test_duplicate_ids_are_rejected(self) -> None:
        report = self.evaluate(
            pins_document(binary_pin(), binary_pin()),
            compatibility_document(),
        )

        self.assert_error_contains(report, "duplicate id")

    def test_unknown_pin_field_is_rejected(self) -> None:
        report = self.evaluate(
            pins_document(binary_pin(unexpected="value")),
            compatibility_document(),
        )

        self.assert_error_contains(report, "unknown fields: unexpected")

    def test_missing_profile_is_rejected(self) -> None:
        report = self.evaluate(
            pins_document(binary_pin()),
            compatibility_document(),
            profile="v0.2",
        )

        self.assert_error_contains(report, "missing the 'v0.2' profile")

    def test_schema_contract_matches_checker(self) -> None:
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))

        self.assertEqual(self.module.validate_schema_contract(schema), [])

    def test_schema_drift_is_detected(self) -> None:
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        broken = copy.deepcopy(schema)
        broken["$defs"]["pins"]["properties"]["upstreams"]["items"]["properties"][
            "kind"
        ]["enum"] = ["binary"]

        errors = self.module.validate_schema_contract(broken)

        self.assertTrue(
            any("schema/checker drift for kind" in error for error in errors),
            errors,
        )

    def test_repository_registry_is_valid(self) -> None:
        report = self.module.check_paths(
            PINS, COMPATIBILITY, SCHEMA, today=REPO_TODAY
        )

        self.assert_valid(report)
        self.assertEqual(report.entries, 15)
        self.assertEqual(len(report.warnings), 6)
        self.assertTrue(
            all("missing production fields: digest" in warning for warning in report.warnings),
            report.warnings,
        )

    def test_yaml_parser_reads_repository_pins(self) -> None:
        document = self.module.load_pins(PINS)

        self.assertEqual(document["version"], 1)
        self.assertEqual(len(document["upstreams"]), 15)
        by_id = {pin["id"]: pin for pin in document["upstreams"]}
        self.assertIs(by_id["sigstore-cosign"]["trusted_path"], True)
        self.assertEqual(by_id["open-policy-agent-opa"]["kind"], "binary")
        self.assertEqual(by_id["anchore-syft"]["kind"], "binary")
        self.assertEqual(by_id["google-osv-scanner"]["kind"], "binary")
        self.assertEqual(by_id["open-policy-agent-conftest"]["kind"], "binary")
        self.assertEqual(by_id["in-toto-statement"]["kind"], "git")
        self.assertEqual(by_id["in-toto-attestation"]["kind"], "git")
        self.assertEqual(by_id["rhysd-actionlint"]["kind"], "binary")
        self.assertEqual(by_id["gitleaks-gitleaks"]["kind"], "binary")
        self.assertEqual(by_id["zizmorcore-zizmor"]["kind"], "binary")
        self.assertEqual(by_id["github-attest-build-provenance"]["kind"], "git")
        self.assertEqual(by_id["ossf-scorecard-action"]["kind"], "git")
        self.assertEqual(by_id["step-security-harden-runner"]["kind"], "git")
        self.assertEqual(by_id["ctrf-spec"]["kind"], "git")
        self.assertEqual(by_id["github-rest-api"]["kind"], "api")
        self.assertIn("A pin is executable", document["policy"])

    def test_cli_accepts_repository_registry(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = self.module.main(["--today", REPO_TODAY.isoformat()])

        self.assertEqual(code, 0, stderr.getvalue())
        self.assertIn("upstream registry ok", stdout.getvalue())

    def test_cli_rejects_pending_production_fixture(self) -> None:
        pins_text = '''\
version: 1
updated_at: "2026-11-24"
upstreams:
  - id: example
    repo: example/tool
    seam: example
    kind: binary
    channel: production
    status: pending
    version: "1.2.3"
    ref: "v1.2.3"
    commit: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    digest: "sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    license: "Apache-2.0"
    owner: ralf003
    last_verified: "2026-11-01"
    expires: "2026-12-01"
    compatibility_key: example
'''
        with tempfile.TemporaryDirectory() as tmp:
            pins = Path(tmp) / "pins.yaml"
            pins.write_text(pins_text, encoding="utf-8")
            compatibility = Path(tmp) / "compatibility.json"
            compatibility.write_text(
                json.dumps(
                    {"v0.1": {"change_harness": "0.1.x", "example": "1.2.3"}}
                ),
                encoding="utf-8",
            )
            stderr = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(
                stderr
            ):
                code = self.module.main(
                    [
                        "--pins",
                        str(pins),
                        "--compatibility",
                        str(compatibility),
                        "--today",
                        TODAY.isoformat(),
                    ]
                )

        self.assertEqual(code, 1)
        self.assertIn("still pending", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
