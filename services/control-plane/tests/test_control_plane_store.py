from __future__ import annotations

import importlib
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from service_support import REPO_ROOT as ROOT

SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

store_module = importlib.import_module("control_plane.store")
audit_module = importlib.import_module("control_plane.audit")

Store = store_module.Store
StoreConflictError = store_module.StoreConflictError
StoreCorruptError = store_module.StoreCorruptError
StoreMismatchError = store_module.StoreMismatchError
StorePathError = store_module.StorePathError
StoreSchemaError = store_module.StoreSchemaError
StoreValidationError = store_module.StoreValidationError
StoreViewProvider = store_module.StoreViewProvider

NOW = 1_700_000_000
TENANT = "tenant-acme"
OTHER_TENANT = "tenant-other"
REPO = "acme/widgets"
OTHER_REPO = "other/widgets"
BASE = "a" * 40
HEAD = "b" * 40
RESULT = "c" * 40
DIGEST = "sha256:" + "d" * 64
OTHER_DIGEST = "sha256:" + "e" * 64
CANARY = "canary-secret-value-do-not-store"


class StoreTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "state" / "control-plane.sqlite"
        self.store = Store(
            self.path,
            root=self.root,
            clock=lambda: NOW,
        )
        self.addCleanup(self._close_store)

    def _close_store(self) -> None:
        self.store.close()

    def reopen(self) -> Store:
        self.store.close()
        self.store = Store(self.path, root=self.root, clock=lambda: NOW)
        return self.store


class InitializationTests(StoreTestCase):
    def test_init_creates_versioned_schema_and_is_idempotent(self) -> None:
        self.assertEqual(self.store.schema_version, store_module.SCHEMA_VERSION)
        self.store.initialize()
        self.store.initialize()
        with sqlite3.connect(self.path) as connection:
            self.assertEqual(
                connection.execute("PRAGMA user_version").fetchone()[0],
                store_module.SCHEMA_VERSION,
            )
            self.assertEqual(
                connection.execute("PRAGMA journal_mode").fetchone()[0].lower(),
                "wal",
            )
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        self.assertIn("schema_meta", tables)
        self.assertIn("tenants", tables)
        self.assertIn("repo_bindings", tables)
        self.assertIn("config_snapshots", tables)
        self.assertIn("evidence_refs", tables)
        self.assertIn("audit_events", tables)
        self.assertIn("audit_heads", tables)
        self.assertIn("sessions", tables)
        self.assertEqual(len(self.store), 0)

        reopened = self.reopen()
        reopened.initialize()
        self.assertEqual(reopened.schema_version, store_module.SCHEMA_VERSION)

    def test_corrupt_and_foreign_databases_fail_closed(self) -> None:
        corrupt = self.root / "corrupt.sqlite"
        corrupt.write_bytes(b"this is not a sqlite database")
        with self.assertRaises(StoreCorruptError):
            Store(corrupt, root=self.root)

        foreign = self.root / "foreign.sqlite"
        with sqlite3.connect(foreign) as connection:
            connection.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")
        with self.assertRaises(StoreSchemaError):
            Store(foreign, root=self.root)
        with sqlite3.connect(foreign) as connection:
            names = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        self.assertEqual(names, {"unrelated"})

        malformed = self.root / "malformed.sqlite"
        with sqlite3.connect(malformed) as connection:
            connection.execute(
                "CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT)"
            )
            connection.execute(
                "INSERT INTO schema_meta VALUES ('schema_name', ?)",
                (store_module.SCHEMA_NAME,),
            )
            connection.execute(
                "INSERT INTO schema_meta VALUES ('schema_version', '99')"
            )
        with self.assertRaises(StoreSchemaError):
            Store(malformed, root=self.root)

        dropped = self.root / "dropped.sqlite"
        dropped_store = Store(dropped, root=self.root)
        dropped_store.close()
        with sqlite3.connect(dropped) as connection:
            connection.execute("DROP TABLE evidence_refs")
        with self.assertRaises(StoreSchemaError):
            Store(dropped, root=self.root)


class TenantAndRepoTests(StoreTestCase):
    def test_tenant_and_repo_bindings_are_isolated(self) -> None:
        self.store.bind_tenant(TENANT, display_name="Acme")
        self.store.bind_tenant(OTHER_TENANT, display_name="Other")
        bound = self.store.bind_repo(
            TENANT,
            "github",
            REPO,
            default_branch="main",
            policy_digest=DIGEST,
        )
        self.assertEqual(bound.tenant_id, TENANT)
        self.assertEqual(bound.repo_id, REPO)

        again = self.store.bind_repo(
            TENANT,
            "GitHub",
            REPO,
            default_branch="release",
        )
        self.assertEqual(again.default_branch, "release")
        self.assertEqual(again.created_at, bound.created_at)

        with self.assertRaises(StoreConflictError):
            self.store.bind_repo(OTHER_TENANT, "github", REPO)

        self.store.bind_repo(OTHER_TENANT, "github", OTHER_REPO)
        self.assertEqual(
            [row.repo_id for row in self.store.list_repos(TENANT)],
            [REPO],
        )
        self.assertEqual(
            [row.repo_id for row in self.store.list_repos(OTHER_TENANT)],
            [OTHER_REPO],
        )
        self.assertIsNone(self.store.get_repo(OTHER_TENANT, "github", REPO))
        self.assertIsNotNone(self.store.get_repo(TENANT, "github", REPO))

        self.assertFalse(self.store.unbind_repo(OTHER_TENANT, "github", REPO))
        self.assertEqual(len(self.store.list_repos(TENANT)), 1)
        self.assertTrue(self.store.unbind_repo(TENANT, "github", REPO))
        self.assertEqual(self.store.list_repos(TENANT), [])

        snapshot = self.store.save_config_snapshot(TENANT, {"mode": "enforce"})
        self.assertEqual(snapshot.version, 1)
        self.assertEqual(snapshot.config, {"mode": "enforce"})
        self.assertIsNone(self.store.get_config_snapshot(OTHER_TENANT))
        self.assertEqual(self.store.list_config_snapshots(OTHER_TENANT), [])
        self.assertEqual(
            self.store.get_config_snapshot(TENANT).digest, snapshot.digest
        )

    def test_invalid_bindings_are_rejected(self) -> None:
        for tenant in ("", "../escape", "tenant with space", "tenant/*"):
            with self.assertRaises(StoreValidationError):
                self.store.bind_tenant(tenant)
        for provider in ("unknown", "", None):
            with self.assertRaises(StoreValidationError):
                self.store.bind_repo(TENANT, provider, REPO)  # type: ignore[arg-type]
        for repo in ("../escape", "/absolute", "owner//repo", "owner/*"):
            with self.assertRaises(StoreValidationError):
                self.store.bind_repo(TENANT, "github", repo)


class EvidenceTests(StoreTestCase):
    def test_evidence_digest_and_metadata_round_trip(self) -> None:
        saved = self.store.save_evidence(
            TENANT,
            DIGEST,
            subject={"repo": REPO, "policy": DIGEST},
            provider="github",
            repo_id=REPO,
            base=BASE,
            head=HEAD,
            result=RESULT,
            signer="gate-key-1",
            object_uri="tenants/acme/evidence/" + DIGEST,
            size_bytes=123,
        )
        self.assertEqual(saved.digest, DIGEST)
        self.assertEqual(saved.subject, {"repo": REPO, "policy": DIGEST})
        self.assertEqual(saved.base, BASE)
        self.assertEqual(saved.base_digest, BASE)
        self.assertEqual(saved.head, HEAD)

        duplicate = self.store.save_evidence(
            TENANT,
            DIGEST,
            subject={"repo": REPO, "policy": DIGEST},
            provider="github",
            repo_id=REPO,
            base=BASE,
            head=HEAD,
            result=RESULT,
            signer="gate-key-1",
            object_uri="tenants/acme/evidence/" + DIGEST,
            size_bytes=123,
        )
        self.assertEqual(duplicate.created_at, saved.created_at)

        with self.assertRaises(StoreConflictError):
            self.store.save_evidence(
                TENANT,
                DIGEST,
                subject={"repo": OTHER_REPO},
            )

        found = self.store.list_evidence(
            TENANT,
            provider="github",
            repo_id=REPO,
            head=HEAD,
        )
        self.assertEqual([row.digest for row in found], [DIGEST])

        other = self.store.save_evidence(
            OTHER_TENANT,
            DIGEST,
            subject={"repo": OTHER_REPO},
        )
        self.assertEqual(other.tenant_id, OTHER_TENANT)
        self.assertIsNotNone(self.store.get_evidence(TENANT, DIGEST))
        self.assertIsNotNone(self.store.get_evidence(OTHER_TENANT, DIGEST))
        self.assertEqual(self.store.list_evidence(OTHER_TENANT)[0].subject, {
            "repo": OTHER_REPO
        })

        self.assertTrue(self.store.delete_evidence(TENANT, DIGEST))
        self.assertIsNone(self.store.get_evidence(TENANT, DIGEST))
        self.assertFalse(self.store.delete_evidence(TENANT, DIGEST))
        self.assertIsNotNone(self.store.get_evidence(OTHER_TENANT, DIGEST))

    def test_invalid_evidence_digest_and_uri_are_rejected(self) -> None:
        with self.assertRaises(StoreValidationError):
            self.store.save_evidence(TENANT, "sha256:short")
        with self.assertRaises(StoreValidationError):
            self.store.save_evidence(
                TENANT, DIGEST, base="not-a-digest"
            )
        for uri in ("/etc/passwd", "../outside", "tenants/../../outside"):
            with self.assertRaises(StorePathError):
                self.store.save_evidence(TENANT, DIGEST, object_uri=uri)


class StoreViewProviderTests(StoreTestCase):
    def test_config_and_evidence_persist_across_reopen(self) -> None:
        self.store.bind_repo(TENANT, "github", REPO, default_branch="main")
        self.store.save_config_snapshot(
            TENANT,
            {
                "check_name": "custom/check",
                "reviewer_status": "approved",
                "verification_status": "verified",
            },
        )
        self.store.save_evidence(
            TENANT,
            DIGEST,
            subject={"title": "Gate run", "status": "pass"},
            provider="github",
            repo_id=REPO,
            signer="gate-key-1",
            object_uri="tenants/acme/evidence/" + DIGEST,
        )
        reopened = self.reopen()

        provider = StoreViewProvider(reopened, TENANT, REPO)
        self.assertEqual(provider.config()["check_name"], "custom/check")
        snapshot = provider.snapshot()
        self.assertEqual(snapshot["tenant_id"], TENANT)
        self.assertEqual(snapshot["repo"], REPO)
        self.assertEqual(snapshot["reviewer_status"], "approved")
        self.assertEqual(snapshot["verification_status"], "verified")
        evidence = provider.evidence()
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["title"], "Gate run")
        self.assertEqual(evidence[0]["status"], "pass")
        self.assertEqual(evidence[0]["digest"], DIGEST)
        self.assertNotIn("object_uri", evidence[0])
        self.assertNotIn("control-plane.sqlite", repr(evidence))
        self.assertEqual(provider.tenant().tenant_id, TENANT)
        self.assertEqual(
            [row.repo_id for row in provider.repositories()], [REPO]
        )

    def test_provider_is_tenant_and_repo_isolated(self) -> None:
        self.store.bind_repo(TENANT, "github", REPO)
        self.store.bind_repo(OTHER_TENANT, "github", OTHER_REPO)
        self.store.save_config_snapshot(
            TENANT, {"check_name": "tenant-one"}
        )
        self.store.save_config_snapshot(
            OTHER_TENANT, {"check_name": "tenant-two"}
        )
        self.store.save_evidence(
            TENANT, DIGEST, subject={"title": "one"}, repo_id=REPO
        )
        self.store.save_evidence(
            TENANT, OTHER_DIGEST, subject={"title": "other-repo"},
            repo_id=OTHER_REPO,
        )
        self.store.save_evidence(
            OTHER_TENANT, DIGEST, subject={"title": "two"}, repo_id=REPO
        )
        self.store.append_audit(TENANT, "alice", "view", REPO, "success")
        self.store.append_audit(
            OTHER_TENANT, "bob", "view", OTHER_REPO, "success"
        )

        provider = StoreViewProvider(self.store, TENANT, REPO)
        self.assertEqual(provider.config()["check_name"], "tenant-one")
        self.assertEqual(
            [item["title"] for item in provider.evidence()], ["one"]
        )
        self.assertEqual(
            [event["actor"] for event in provider.audit()], ["alice"]
        )
        self.assertEqual(
            [row.repo_id for row in provider.repositories()], [REPO]
        )

        other = StoreViewProvider(self.store, OTHER_TENANT)
        self.assertEqual(other.config()["check_name"], "tenant-two")
        self.assertEqual(
            [item["title"] for item in other.evidence()], ["two"]
        )
        self.assertEqual(
            [event["actor"] for event in other.audit()], ["bob"]
        )

        with self.assertRaises(StoreMismatchError):
            provider.config({"tenant_id": OTHER_TENANT})
        with self.assertRaises(StoreMismatchError):
            provider.evidence(
                {"tenant_id": TENANT, "repo": OTHER_REPO}
            )
        with self.assertRaises(StoreMismatchError):
            provider.audit({"tenant": OTHER_TENANT})

    def test_provider_rejects_invalid_scope_and_exposes_no_writes(self) -> None:
        with self.assertRaises(StoreValidationError):
            StoreViewProvider(self.store, "../escape")
        with self.assertRaises(StoreValidationError):
            StoreViewProvider(self.store, TENANT, "../escape")
        with self.assertRaises(StoreValidationError):
            StoreViewProvider(
                self.store, TENANT, REPO, audit_limit=0
            )

        provider = StoreViewProvider(self.store, TENANT, REPO)
        for name in (
            "append_audit",
            "bind_repo",
            "bind_tenant",
            "save_config_snapshot",
            "save_evidence",
        ):
            self.assertFalse(hasattr(provider, name))


class AuditTests(StoreTestCase):
    def test_audit_chain_is_per_tenant_and_verifies(self) -> None:
        first = self.store.append_audit(
            TENANT, "alice", "login", REPO, "success"
        )
        second = self.store.append_audit(
            TENANT, "alice", "view", REPO, "success"
        )
        other = self.store.append_audit(
            OTHER_TENANT, "bob", "login", OTHER_REPO, "success"
        )
        self.assertEqual(first.seq, 1)
        self.assertEqual(first.prev, audit_module.GENESIS_DIGEST)
        self.assertEqual(second.seq, 2)
        self.assertEqual(second.prev, first.digest)
        self.assertEqual(other.seq, 1)
        self.assertEqual(other.prev, audit_module.GENESIS_DIGEST)
        self.assertEqual(self.store.audit_head(TENANT), second.digest)
        self.assertTrue(self.store.verify_audit(TENANT))
        self.assertTrue(self.store.verify_audit(OTHER_TENANT))
        self.assertEqual(
            [event.seq for event in self.store.list_audit(TENANT)],
            [1, 2],
        )
        self.assertEqual(
            [event.actor for event in self.store.list_audit(OTHER_TENANT)],
            ["bob"],
        )
        self.assertEqual(
            self.store.list_audit(TENANT, after_seq=1)[0].digest,
            second.digest,
        )

    def test_tampering_with_audit_rows_is_detected(self) -> None:
        self.store.append_audit(TENANT, "alice", "login", REPO, "success")
        self.store.append_audit(TENANT, "alice", "view", REPO, "success")
        self.store.close()
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                "UPDATE audit_events SET target = 'tampered' "
                "WHERE tenant_id = ? AND seq = 2",
                (TENANT,),
            )
        self.store = Store(self.path, root=self.root, clock=lambda: NOW)
        verification = self.store.verify_audit(TENANT)
        self.assertFalse(verification)
        self.assertTrue(any("digest" in error for error in verification.errors))

    def test_deleted_middle_or_tail_event_is_detected(self) -> None:
        for action in ("one", "two", "three"):
            self.store.append_audit(TENANT, "alice", action, REPO, "success")
        self.store.close()
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                "DELETE FROM audit_events WHERE tenant_id = ? AND seq = 2",
                (TENANT,),
            )
        self.store = Store(self.path, root=self.root, clock=lambda: NOW)
        self.assertFalse(self.store.verify_audit(TENANT))

        tail_path = self.root / "state" / "tail.sqlite"
        tail = Store(tail_path, root=self.root, clock=lambda: NOW)
        tail.append_audit(TENANT, "alice", "one", REPO, "success")
        tail.append_audit(TENANT, "alice", "two", REPO, "success")
        tail.close()
        with sqlite3.connect(tail_path) as connection:
            connection.execute(
                "DELETE FROM audit_events WHERE tenant_id = ? AND seq = 2",
                (TENANT,),
            )
        tail = Store(tail_path, root=self.root, clock=lambda: NOW)
        self.assertFalse(tail.verify_audit(TENANT))
        tail.close()

    def test_audit_input_rejects_secret_fields(self) -> None:
        with self.assertRaises(StoreValidationError):
            self.store.append_audit(
                event={
                    "tenant": TENANT,
                    "actor": "alice",
                    "action": "login",
                    "target": REPO,
                    "result": "success",
                    "token": CANARY,
                }
            )
        self.assertEqual(self.store.list_audit(TENANT), [])


class RetentionTests(StoreTestCase):
    def test_prune_removes_old_rows_and_keeps_the_chain_verifiable(self) -> None:
        old = "2023-01-01T00:00:00Z"
        new = "2025-01-01T00:00:00Z"
        cutoff = "2024-01-01T00:00:00Z"
        self.store.save_evidence(TENANT, DIGEST, created_at=old)
        self.store.save_evidence(TENANT, OTHER_DIGEST, created_at=new)
        self.store.append_audit(
            TENANT, "alice", "old-one", REPO, "success", timestamp=old
        )
        self.store.append_audit(
            TENANT, "alice", "old-two", REPO, "success", timestamp=old
        )
        self.store.append_audit(
            TENANT, "alice", "new", REPO, "success", timestamp=new
        )

        preview = self.store.prune(
            evidence_before=cutoff,
            audit_before=cutoff,
            dry_run=True,
        )
        self.assertEqual(preview["evidence"], 1)
        self.assertEqual(preview["audit"], 2)
        self.assertEqual(len(self.store.list_evidence(TENANT)), 2)
        self.assertEqual(len(self.store.list_audit(TENANT)), 3)

        result = self.store.prune(evidence_before=cutoff, audit_before=cutoff)
        self.assertEqual(result["evidence"], 1)
        self.assertEqual(result["audit"], 2)
        self.assertEqual(result["audit_anchors"], 1)
        self.assertEqual(
            [row.digest for row in self.store.list_evidence(TENANT)],
            [OTHER_DIGEST],
        )
        self.assertEqual(
            [event.action for event in self.store.list_audit(TENANT)],
            ["new"],
        )
        self.assertTrue(self.store.verify_audit(TENANT))

        appended = self.store.append_audit(
            TENANT, "alice", "after", REPO, "success", timestamp=new
        )
        self.assertEqual(appended.seq, 4)
        self.assertTrue(self.store.verify_audit(TENANT))

        reopened = self.reopen()
        self.assertTrue(reopened.verify_audit(TENANT))
        self.assertEqual(reopened.list_audit(TENANT)[-1].digest, appended.digest)

    def test_expired_sessions_and_oauth_states_are_pruned(self) -> None:
        self.store.save_oauth_state(
            "oauth-state-value",
            tenant_id=TENANT,
            provider="github",
            ttl_seconds=10,
            created_at="2023-01-01T00:00:00Z",
        )
        self.store.save_session(
            "session-token-value",
            TENANT,
            idle_ttl_seconds=10,
            absolute_ttl_seconds=20,
            issued_at="2023-01-01T00:00:00Z",
        )
        counts = self.store.prune(now="2025-01-01T00:00:00Z")
        self.assertEqual(counts["sessions"], 1)
        self.assertEqual(counts["oauth_states"], 1)


class PathSafetyTests(StoreTestCase):
    def test_symlinks_and_absolute_escapes_are_refused(self) -> None:
        victim = self.root / "victim.txt"
        victim.write_text("unchanged", encoding="utf-8")
        link = self.root / "linked.sqlite"
        try:
            os.symlink(victim, link)
        except OSError as error:  # pragma: no cover - platform dependent
            self.skipTest(f"symlinks unavailable: {error}")
        with self.assertRaises(StorePathError):
            Store(link, root=self.root)
        self.assertEqual(victim.read_text(encoding="utf-8"), "unchanged")

        outside = self.root.parent / "outside-store"
        outside.mkdir(exist_ok=True)
        self.addCleanup(outside.rmdir)
        directory_link = self.root / "linked-dir"
        try:
            os.symlink(outside, directory_link)
        except OSError as error:  # pragma: no cover - platform dependent
            self.skipTest(f"symlinks unavailable: {error}")
        with self.assertRaises(StorePathError):
            Store("linked-dir/escape.sqlite", root=self.root)
        with self.assertRaises(StorePathError):
            Store("../escape.sqlite", root=self.root)
        self.assertFalse((self.root.parent / "escape.sqlite").exists())

        for relative in ("../escape", "/etc/passwd", "a/../../escape"):
            with self.assertRaises(StorePathError):
                self.store.storage_path(relative)


class SecretHandlingTests(StoreTestCase):
    def test_secret_fields_and_raw_tokens_are_not_stored(self) -> None:
        secret_config = {"auth": {"token": CANARY}}
        with self.assertRaises(StoreValidationError) as caught:
            self.store.save_config_snapshot(TENANT, secret_config)
        self.assertNotIn(CANARY, str(caught.exception))

        with self.assertRaises(StoreValidationError):
            self.store.save_evidence(
                TENANT, DIGEST, subject={"client_secret": CANARY}
            )
        with self.assertRaises(StoreValidationError):
            self.store.save_config_snapshot(
                TENANT, {"private_key": "-----BEGIN PRIVATE KEY-----"}
            )

        allowed = self.store.save_config_snapshot(
            TENANT,
            {"secret_ref": "kms://acme/github", "secret_digest": DIGEST},
        )
        self.assertEqual(allowed.config["secret_ref"], "kms://acme/github")

        oauth_state = "raw-oauth-state-" + CANARY
        session_token = "raw-session-token-" + CANARY
        csrf_token = "raw-csrf-token-" + CANARY
        self.store.save_oauth_state(
            oauth_state, tenant_id=TENANT, provider="github"
        )
        consumed = self.store.consume_oauth_state(oauth_state)
        self.assertIsNotNone(consumed)
        self.assertIsNone(self.store.consume_oauth_state(oauth_state))
        self.store.save_session(
            session_token,
            TENANT,
            operator_id="alice",
            csrf_token=csrf_token,
        )
        session = self.store.get_session(session_token)
        self.assertIsNotNone(session)
        self.assertNotIn(session_token, str(session))
        self.assertNotIn(csrf_token, str(session))

        self.store.close()
        blobs = []
        for name in ("control-plane.sqlite", "control-plane.sqlite-wal",
                     "control-plane.sqlite-shm"):
            path = self.path.parent / name
            if path.exists():
                blobs.append(path.read_bytes())
        contents = b"".join(blobs)
        for canary in (CANARY, oauth_state, session_token, csrf_token):
            self.assertNotIn(canary.encode("utf-8"), contents)


class OAuthStateAndSessionTests(StoreTestCase):
    def test_oauth_state_keeps_replay_visible_and_supports_exact_expiry(self) -> None:
        state = "raw-oauth-state-value"
        self.store.save_oauth_state(
            state,
            tenant_id=TENANT,
            provider="github",
            created_at=NOW,
            expires_at=NOW + 60,
            payload={"code_challenge": "challenge-value"},
        )
        stored = self.store.get_oauth_state(state)
        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertIsNone(stored.consumed_at)
        self.assertEqual(stored.payload["code_challenge"], "challenge-value")

        consumed = self.store.consume_oauth_state(state, now=NOW)
        self.assertIsNotNone(consumed)
        replay = self.store.get_oauth_state(state)
        self.assertIsNotNone(replay)
        assert replay is not None
        self.assertIsNotNone(replay.consumed_at)
        self.assertIsNone(self.store.consume_oauth_state(state, now=NOW))
        self.assertTrue(self.store.delete_oauth_state(state))
        self.assertIsNone(self.store.get_oauth_state(state))

    def test_oauth_state_is_tenant_scoped_and_expiry_fails_closed(self) -> None:
        state = "raw-oauth-state-expiry"
        self.store.save_oauth_state(
            state,
            tenant_id=TENANT,
            provider="github",
            created_at=NOW,
            expires_at=NOW + 10,
        )
        self.assertIsNone(
            self.store.get_oauth_state(state, tenant_id=OTHER_TENANT)
        )
        self.assertIsNone(self.store.consume_oauth_state(state, now=NOW + 10))
        self.assertIsNone(self.store.get_oauth_state(state))

    def test_session_revoke_and_expiry_survive_store_restart(self) -> None:
        revoked_token = "session-token-revoked"
        expired_token = "session-token-expired"
        self.store.save_session(
            revoked_token,
            TENANT,
            operator_id="alice",
            repo_id=REPO,
            issued_at=NOW,
            idle_ttl_seconds=60,
            absolute_ttl_seconds=120,
        )
        stored = self.store.get_session(revoked_token, now=NOW)
        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored.repo_id, REPO)
        self.assertTrue(
            self.store.revoke_session(revoked_token, now=NOW)
        )
        self.assertIsNone(self.store.get_session(revoked_token, now=NOW))
        self.assertFalse(self.store.revoke_session(revoked_token, now=NOW))
        record = self.store.get_session_record(revoked_token)
        self.assertIsNotNone(record)
        assert record is not None
        self.assertIsNotNone(record.revoked_at)

        self.store.save_session(
            expired_token,
            TENANT,
            operator_id="alice",
            issued_at=NOW,
            idle_ttl_seconds=60,
            absolute_ttl_seconds=120,
        )
        reopened = self.reopen()
        self.assertIsNone(reopened.get_session(revoked_token, now=NOW))
        self.assertIsNone(reopened.get_session(expired_token, now=NOW + 121))
        self.assertIsNotNone(reopened.get_session_record(expired_token))
        self.assertTrue(
            reopened.revoke_session(revoked_token, now=NOW) is False
        )

    def test_schema_v1_session_table_migrates_repo_claim(self) -> None:
        self.store.close()
        with sqlite3.connect(self.path) as connection:
            connection.execute("DROP INDEX IF EXISTS sessions_tenant_idx")
            connection.execute("ALTER TABLE sessions RENAME TO sessions_v2")
            connection.execute(
                "CREATE TABLE sessions ("
                "session_hash TEXT PRIMARY KEY NOT NULL, "
                "tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id) "
                "ON DELETE CASCADE, "
                "operator_id TEXT, "
                "issued_at TEXT NOT NULL, "
                "idle_expires_at TEXT NOT NULL, "
                "absolute_expires_at TEXT NOT NULL, "
                "csrf_hash TEXT, "
                "revoked_at TEXT)"
            )
            connection.execute("DROP TABLE sessions_v2")
            connection.execute(
                "CREATE INDEX sessions_tenant_idx "
                "ON sessions(tenant_id, absolute_expires_at)"
            )
            connection.execute(
                "UPDATE schema_meta SET value = '1' WHERE key = 'schema_version'"
            )
            connection.execute("PRAGMA user_version = 1")
        reopened = Store(self.path, root=self.root, clock=lambda: NOW)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.schema_version, store_module.SCHEMA_VERSION)
        with sqlite3.connect(self.path) as connection:
            columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(sessions)")
            }
        self.assertIn("repo_id", columns)
        reopened.save_session(
            "session-token-after-migration",
            TENANT,
            operator_id="alice",
            repo_id=REPO,
            issued_at=NOW,
        )
        record = reopened.get_session(
            "session-token-after-migration", now=NOW
        )
        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(record.repo_id, REPO)

    def test_session_token_and_csrf_are_stored_only_as_hashes(self) -> None:
        token = "raw-session-token-value"
        csrf = "raw-csrf-token-value"
        self.store.save_session(
            token,
            TENANT,
            operator_id="alice",
            issued_at=NOW,
            csrf_token=csrf,
        )
        record = self.store.get_session(token, now=NOW)
        self.assertIsNotNone(record)
        assert record is not None
        self.assertNotEqual(record.session_hash, token)
        self.assertNotEqual(record.csrf_hash, csrf)
        self.assertTrue(record.session_hash.startswith("sha256:"))
        with sqlite3.connect(self.path) as connection:
            row = connection.execute(
                "SELECT session_hash, csrf_hash FROM sessions"
            ).fetchone()
        self.assertNotIn(token, row)
        self.assertNotIn(csrf, row)


class ExportAndConcurrencyTests(StoreTestCase):
    def test_export_is_deterministic_and_tenant_scoped(self) -> None:
        self.store.bind_repo(TENANT, "github", REPO)
        self.store.bind_repo(OTHER_TENANT, "github", OTHER_REPO)
        self.store.save_config_snapshot(TENANT, {"mode": "enforce"})
        self.store.save_evidence(TENANT, DIGEST, subject={"repo": REPO})
        self.store.append_audit(TENANT, "alice", "login", REPO, "success")

        first = self.store.export_json(TENANT)
        parsed = json.loads(first)
        self.assertEqual(parsed["tenant"], TENANT)
        self.assertEqual(
            {row["tenant_id"] for row in parsed["repo_bindings"]}, {TENANT}
        )
        self.assertEqual(
            json.dumps(
                parsed,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ),
            first,
        )

        reopened = self.reopen()
        self.assertEqual(reopened.export_json(TENANT), first)
        everything = reopened.export_json()
        self.assertIn(OTHER_REPO, everything)
        self.assertEqual(json.loads(everything)["tenant"], None)

    def test_concurrent_appends_and_reopen_keep_one_chain(self) -> None:
        def append(index: int) -> None:
            self.store.append_audit(
                TENANT, "worker", f"action-{index}", REPO, "success"
            )

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(append, range(40)))
        events = self.store.list_audit(TENANT)
        self.assertEqual([event.seq for event in events], list(range(1, 41)))
        self.assertEqual(len({event.digest for event in events}), 40)
        self.assertTrue(self.store.verify_audit(TENANT))

        reopened = self.reopen()
        self.assertEqual(len(reopened.list_audit(TENANT)), 40)
        self.assertTrue(reopened.verify_audit(TENANT))

    def test_independent_store_instances_serialize_writes(self) -> None:
        self.store.close()
        failure: list[BaseException] = []
        barrier = threading.Barrier(4)

        def worker(index: int) -> None:
            try:
                barrier.wait(timeout=10)
                instance = Store(self.path, root=self.root)
                try:
                    for step in range(5):
                        instance.append_audit(
                            TENANT,
                            f"worker-{index}",
                            f"step-{step}",
                            REPO,
                            "success",
                        )
                finally:
                    instance.close()
            except BaseException as error:  # pragma: no cover - failure detail
                failure.append(error)

        threads = [
            threading.Thread(target=worker, args=(index,)) for index in range(4)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertEqual(failure, [])
        self.store = Store(self.path, root=self.root)
        events = self.store.list_audit(TENANT)
        self.assertEqual([event.seq for event in events], list(range(1, 21)))
        self.assertTrue(self.store.verify_audit(TENANT))


if __name__ == "__main__":
    unittest.main()
