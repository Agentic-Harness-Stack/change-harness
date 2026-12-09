from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import TESTS_ROOT, repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import TESTS_ROOT, repo_root

from change_harness.verification.permit import build_permit
from change_harness.verification.verify import load_live_bindings

# `python -m unittest tests.e2e.test_runtime` loads this module as part of the
# `tests` package, where `tests/` is not on sys.path. This bounded
# bootstrap lets the shared `helpers` module resolve in BOTH discovery
# and package-style runs (CI `test` job / `make runtime`). See #317 for
# the layering change that would remove it entirely.
sys.path.insert(0, str(TESTS_ROOT))
from helpers import add_complete_admission, make_bundle  # noqa: E402

ROOT = repo_root()


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "change_harness.cli", *args],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


class RuntimeSmokeTests(unittest.TestCase):
    def test_cli_boots(self) -> None:
        result = run_cli("version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.strip())

    def test_unsigned_verify_is_incomplete_without_merge_authority(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_bundle()
            add_complete_admission(bundle)
            bindings = load_live_bindings(
                ROOT / "root/gates.lock", ROOT / "root/revocations.json"
            )
            permit = build_permit(
                bundle,
                now=datetime.now(UTC),
                ttl_seconds=600,
                epoch=bindings["epoch"],
                revocation_digest=bindings["revocation_digest"],
                gate_digest=bindings["gate_digest"],
            )
            bundle_path = Path(tmp) / "bundle.json"
            permit_path = Path(tmp) / "permit.json"
            report_path = Path(tmp) / "report.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            permit_path.write_text(json.dumps(permit), encoding="utf-8")
            result = run_cli(
                "verify",
                "--bundle",
                str(bundle_path),
                "--permit",
                str(permit_path),
                "--report-out",
                str(report_path),
            )
            self.assertEqual(result.returncode, 3, result.stderr)
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["conclusion"], "action_required")
            self.assertFalse(report["authorizes_merge"])

    def test_unsigned_consume_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_bundle()
            add_complete_admission(bundle)
            bindings = load_live_bindings(
                ROOT / "root/gates.lock", ROOT / "root/revocations.json"
            )
            permit = build_permit(
                bundle,
                now=datetime.now(UTC),
                ttl_seconds=600,
                epoch=bindings["epoch"],
                revocation_digest=bindings["revocation_digest"],
                gate_digest=bindings["gate_digest"],
            )
            bundle_path = Path(tmp) / "bundle.json"
            permit_path = Path(tmp) / "permit.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            permit_path.write_text(json.dumps(permit), encoding="utf-8")
            dummy = Path(tmp) / "dummy"
            dummy.write_text("", encoding="utf-8")
            result = run_cli(
                "consume",
                "--bundle",
                str(bundle_path),
                "--permit",
                str(permit_path),
                "--request-id",
                "runtime-smoke",
                "--ledger-dir",
                str(Path(tmp) / "ledger"),
                "--signature-bundle",
                str(dummy),
                "--public-key",
                str(dummy),
                "--public-key-digest",
                "0" * 64,
                "--permit-signature-bundle",
                str(dummy),
                "--permit-public-key",
                str(dummy),
                "--permit-public-key-digest",
                "0" * 64,
            )
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("REFUSED", result.stdout)


if __name__ == "__main__":
    unittest.main()
