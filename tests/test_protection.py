from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from change_harness import protection


def snapshot(status: str = "pass", *, delta_hours: int = 12, missing: tuple[str, ...] = ()) -> dict:
    now = datetime.now(UTC)
    checks = []
    for name in protection.REQUIRED_CHECKS:
        if name in missing:
            continue
        checks.append(
            {
                "id": name,
                "status": status if name != "config" else "pass",
                "observed_at": now.isoformat(),
                "source": "test",
                "detail": name,
            }
        )
    document = {
        "schema": protection.SCHEMA,
        "repo": "acme/demo",
        "checked_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=delta_hours)).isoformat(),
        "checks": checks,
    }
    document["digest"] = protection._digest(document)
    return document


class ProtectionStateTests(unittest.TestCase):
    def test_unconfigured(self) -> None:
        self.assertEqual(protection.derive_state(False, None)[0], protection.STATE_UNCONFIGURED)

    def test_missing_snapshot_is_in_progress(self) -> None:
        self.assertEqual(protection.derive_state(True, None)[0], protection.STATE_IN_PROGRESS)

    def test_all_pass_is_protected(self) -> None:
        self.assertEqual(
            protection.derive_state(True, snapshot())[0],
            protection.STATE_PROTECTED,
        )

    def test_failed_check_is_attention(self) -> None:
        self.assertEqual(
            protection.derive_state(True, snapshot("fail"))[0],
            protection.STATE_ATTENTION,
        )

    def test_expired_snapshot_is_attention(self) -> None:
        self.assertEqual(
            protection.derive_state(True, snapshot(delta_hours=-1))[0],
            protection.STATE_ATTENTION,
        )

    def test_incomplete_snapshot_is_in_progress(self) -> None:
        self.assertEqual(
            protection.derive_state(
                True, snapshot(missing=("canary_negative",))
            )[0],
            protection.STATE_IN_PROGRESS,
        )

    def test_remote_setup_gaps_are_in_progress(self) -> None:
        document = snapshot()
        for check in document["checks"]:
            if check["id"] in {"apps", "root", "canary_positive", "canary_negative"}:
                check["status"] = "skip"
            elif check["id"] in {"environment", "rules"}:
                check["status"] = "fail"
        self.assertEqual(
            protection.derive_state(True, document)[0],
            protection.STATE_IN_PROGRESS,
        )

    def test_setup_ready_without_snapshot_is_pending_verification(self) -> None:
        document = protection.state_for(True, None, setup_ready=True)
        self.assertEqual(document["state"], protection.STATE_IN_PROGRESS)
        self.assertEqual(document["display_state"], protection.STATE_PENDING_VERIFICATION)

    def test_repo_key_is_stable(self) -> None:
        root = Path("/tmp/example")
        first = protection.repo_key(root, "acme/demo")
        second = protection.repo_key(root, "acme/demo")
        self.assertEqual(first, second)
        self.assertTrue(first.startswith("r-"))


class ProtectionSnapshotStorageTests(unittest.TestCase):
    def test_round_trip_and_no_secret(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"CHANGE_HARNESS_STATE": tmp}):
                repo_id = protection.repo_key(Path("/tmp/example"), "acme/demo")
                document = snapshot()
                document["note"] = "no secret"
                path = protection.snapshot_path(repo_id)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(document), encoding="utf-8")
                loaded = protection.read_snapshot(repo_id)
                self.assertIsNotNone(loaded)
                self.assertEqual(loaded["schema"], protection.SCHEMA)
                self.assertNotIn("PRIVATE KEY", path.read_text(encoding="utf-8"))
                self.assertTrue(protection.is_fresh(loaded))
                self.assertEqual(
                    protection.check_map(loaded)["config"]["status"], "pass"
                )

    def test_unreadable_snapshot_is_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"CHANGE_HARNESS_STATE": tmp}):
                repo_id = protection.repo_key(Path("/tmp/example"), "acme/demo")
                path = protection.snapshot_path(repo_id)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("{broken", encoding="utf-8")
                self.assertIsNone(protection.read_snapshot(repo_id))


if __name__ == "__main__":
    unittest.main()
