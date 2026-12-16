"""Durable local-console consent transaction persistence.

The local console must survive a process restart between begin, manifest
callback, and install callback. These tests exercise the file-backed consent
store directly and through fresh ``LocalIdentityService`` instances that read
the same state directory.
"""

from __future__ import annotations

import json
import stat
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from change_harness.hosts.github_settings import HttpResponse
from change_harness.hosts.identity import (
    ConsentError,
    ConsentTransaction,
    SecretReference,
    new_consent_transaction,
)
from change_harness.local_ui.identity_provisioner import (
    CONSENT_DIRECTORY,
    CONSENT_SCHEMA,
    IdentityProvisioningError,
    LocalConsentStore,
    LocalIdentityService,
)

REDIRECT = "http://127.0.0.1:8765/identity/callback"
PRIVATE_MARKER = "CONSENT-TEST-PRIVATE-MATERIAL-DO-NOT-LEAK"
CLIENT_MARKER = "CONSENT-TEST-CLIENT-MATERIAL-DO-NOT-LEAK"
WEBHOOK_MARKER = "CONSENT-TEST-WEBHOOK-MATERIAL-DO-NOT-LEAK"


class FakeGitHubTransport:
    def __init__(self) -> None:
        self.requests: list[tuple[str, str]] = []

    def request(self, method, url, token, payload=None):
        self.requests.append((method, url))
        return HttpResponse(
            201,
            {
                "id": 11111,
                "slug": "acme-change-harness-adjudicator",
                "client_id": "Iv1.consent-test",
                "client_secret": CLIENT_MARKER,
                "pem": (
                    "-----BEGIN RSA PRIVATE KEY-----\n"
                    + PRIVATE_MARKER
                    + "\n-----END RSA PRIVATE KEY-----"
                ),
                "webhook_secret": WEBHOOK_MARKER,
                "owner": {"login": "acme"},
                "permissions": {
                    "checks": "write",
                    "contents": "read",
                    "metadata": "read",
                    "pull_requests": "read",
                },
            },
        )


class FakeEntry:
    repo_id = "r-consenttest1"
    full_name = "acme/demo"

    def __init__(self, path: str) -> None:
        self.path = path

    def to_document(self, *, redact_path: bool = False) -> dict[str, object]:
        return {
            "repo_id": self.repo_id,
            "full_name": self.full_name,
            "path": Path(self.path).name if redact_path else self.path,
            "remote_url": "https://github.com/acme/demo.git",
        }


class FakeWorkspace:
    def __init__(self, entry: FakeEntry) -> None:
        self._entry = entry

    def entries(self) -> list[FakeEntry]:
        return [self._entry]

    def get(self, repo_id: str) -> FakeEntry | None:
        return self._entry if repo_id == self._entry.repo_id else None


def consent_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(directory.glob("consent-*.json"))


class LocalConsentStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name) / "consents"
        self.now = [1000.0]
        self.store = LocalConsentStore(self.directory, clock=lambda: self.now[0])

    def transaction(self, *, state: str | None = None, ttl_seconds: int = 60):
        return new_consent_transaction(
            "github",
            "adjudicator",
            REDIRECT,
            phase="manifest",
            now=self.now[0],
            ttl_seconds=ttl_seconds,
            state=state or "s" * 32,
            context={"repo_id": "r-consenttest1"},
            secret_refs={
                "private_key": SecretReference(
                    "local", "github/adjudicator/11111/private-key"
                )
            },
        )

    def test_roundtrip_permissions_and_one_time_consumption(self) -> None:
        transaction = self.transaction()
        self.store.put(transaction)
        files = consent_files(self.directory)
        self.assertEqual(len(files), 1)
        path = files[0]
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertNotIn(transaction.state, path.name)
        self.assertNotIn(transaction.state, repr(transaction))
        self.assertNotIn(transaction.verifier or "", repr(transaction))
        self.assertNotIn(transaction.state, repr(self.store))
        self.assertNotIn(transaction.verifier or "", repr(self.store))

        document = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(document["schema"], CONSENT_SCHEMA)
        self.assertNotIn(PRIVATE_MARKER, path.read_text(encoding="utf-8"))
        self.assertNotIn("BEGIN RSA PRIVATE KEY", path.read_text(encoding="utf-8"))

        peeked = self.store.peek(transaction.state)
        self.assertEqual(peeked.state, transaction.state)
        self.assertEqual(peeked.verifier, transaction.verifier)
        self.assertEqual(peeked.context["repo_id"], "r-consenttest1")
        self.assertEqual(
            peeked.secret_refs["private_key"].name,
            "github/adjudicator/11111/private-key",
        )
        self.assertEqual(self.store.pending_count(), 1)
        self.assertIsNotNone(
            self.store.pending_for(repo_id="r-consenttest1", role="adjudicator")
        )

        consumed = self.store.consume(
            transaction.state, verifier=transaction.verifier
        )
        self.assertEqual(consumed.state, transaction.state)
        self.assertEqual(consent_files(self.directory), [])
        self.assertEqual(self.store.pending_count(), 0)
        with self.assertRaises(ConsentError) as replay:
            self.store.consume(transaction.state, verifier=transaction.verifier)
        self.assertIn("missing", str(replay.exception))

    def test_duplicate_pending_state_and_wrong_verifier_consumes(self) -> None:
        transaction = self.transaction()
        self.store.put(transaction)
        with self.assertRaises(ConsentError):
            self.store.put(transaction)
        with self.assertRaises(ConsentError):
            self.store.consume(transaction.state, verifier="wrong-verifier")
        self.assertEqual(self.store.pending_count(), 0)
        self.assertEqual(consent_files(self.directory), [])

    def test_expiry_rejects_and_prunes_records(self) -> None:
        first = self.transaction(state="a" * 32, ttl_seconds=60)
        second = self.transaction(state="b" * 32, ttl_seconds=600)
        self.store.put(first)
        self.store.put(second)
        self.now[0] = first.expires_at
        with self.assertRaises(ConsentError) as expired:
            self.store.peek(first.state)
        self.assertIn("expired", str(expired.exception))
        self.assertNotIn(first.state, str(expired.exception))
        remaining = consent_files(self.directory)
        self.assertEqual(len(remaining), 1)
        self.assertEqual(
            json.loads(remaining[0].read_text(encoding="utf-8"))["transaction"][
                "state"
            ],
            second.state,
        )
        self.assertEqual(self.store.pending_count(), 1)
        self.now[0] = second.expires_at
        self.assertEqual(self.store.prune_expired(), 1)
        self.assertEqual(consent_files(self.directory), [])

    def test_corrupt_record_fails_closed_without_leaking_values(self) -> None:
        transaction = self.transaction()
        self.store.put(transaction)
        path = consent_files(self.directory)[0]
        path.write_text('{"schema": "wrong", "secret": "corrupt-body"}', encoding="utf-8")
        for action in (
            lambda: self.store.peek(transaction.state),
            lambda: self.store.consume(
                transaction.state, verifier=transaction.verifier
            ),
        ):
            with self.subTest(action=action):
                with self.assertRaises(ConsentError) as error:
                    action()
                message = str(error.exception)
                self.assertIn("corrupt", message)
                self.assertNotIn(transaction.state, message)
                self.assertNotIn(transaction.verifier or "", message)
                self.assertNotIn("corrupt-body", message)

    def test_expired_peek_removes_file(self) -> None:
        transaction = self.transaction()
        self.store.put(transaction)
        self.now[0] = transaction.expires_at + 1
        with self.assertRaises(ConsentError) as expired:
            self.store.peek(transaction.state)
        self.assertIn("expired", str(expired.exception))
        self.assertEqual(consent_files(self.directory), [])


class ConsentTransactionRecordTests(unittest.TestCase):
    def test_record_roundtrip_keeps_verifier_out_of_public_dict(self) -> None:
        transaction = new_consent_transaction(
            "github",
            "adjudicator",
            REDIRECT,
            phase="manifest",
            now=1000.0,
            state="t" * 32,
            context={"repo_id": "r-consenttest1"},
        )
        self.assertNotIn("verifier", transaction.public_dict())
        record = transaction.to_record_dict()
        self.assertEqual(record["verifier"], transaction.verifier)
        restored = ConsentTransaction.from_record_dict(record)
        self.assertEqual(restored.public_dict(), transaction.public_dict())
        self.assertEqual(restored.verifier, transaction.verifier)

    def test_context_rejects_secret_like_values(self) -> None:
        for value in (
            "ghp_secretvalue",
            "-----BEGIN RSA PRIVATE KEY-----",
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    new_consent_transaction(
                        "github",
                        "adjudicator",
                        REDIRECT,
                        phase="manifest",
                        now=1000.0,
                        state="u" * 32,
                        context={"repo_id": value},
                    )


class LocalIdentityServiceRestartTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.state_dir = self.base / "identity"
        self.entry = FakeEntry(str(self.repo))
        self.workspace = FakeWorkspace(self.entry)
        self.now = [1000.0]
        self.transport = FakeGitHubTransport()

    def service(self, *, transport=None, clock=None) -> LocalIdentityService:
        return LocalIdentityService(
            self.workspace,
            state_dir=self.state_dir,
            callback_uri=REDIRECT,
            transport=transport or self.transport,
            clock=clock or (lambda: self.now[0]),
        )

    def begin(self, service: LocalIdentityService) -> tuple[dict, str]:
        started = service.begin(self.entry, "adjudicator")
        state = parse_qs(urlsplit(started["consent_url"]).query)["state"][0]
        return started, state

    def test_manifest_and_install_transactions_survive_new_instances(self) -> None:
        first = self.service()
        started, state = self.begin(first)
        self.assertEqual(started["result"]["status"], "consent_pending")
        consents = self.state_dir / CONSENT_DIRECTORY
        self.assertEqual(stat.S_IMODE(consents.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.state_dir.stat().st_mode), 0o700)
        self.assertEqual(len(consent_files(consents)), 1)
        self.assertEqual(stat.S_IMODE(consent_files(consents)[0].stat().st_mode), 0o600)

        restarted = self.service()
        self.assertTrue(
            restarted.records_for(self.entry)["adjudicator"]["pending_callback"]
        )
        created = restarted.handle_callback(
            urlencode({"code": "manifest-code", "state": state})
        )
        self.assertEqual(created["status"], "created")
        self.assertIn("installations/new?state=", created["result"]["consent_url"])
        self.assertEqual(len(self.transport.requests), 1)

        install_files = consent_files(consents)
        self.assertEqual(len(install_files), 1)
        install_text = install_files[0].read_text(encoding="utf-8")
        install_document = json.loads(install_text)
        self.assertEqual(
            install_document["transaction"]["context"]["repo_id"],
            self.entry.repo_id,
        )
        self.assertEqual(install_document["transaction"]["phase"], "install")
        self.assertIsNone(install_document["transaction"]["verifier"])
        for marker in (PRIVATE_MARKER, CLIENT_MARKER, WEBHOOK_MARKER):
            self.assertNotIn(marker, install_text)
        self.assertEqual(stat.S_IMODE(install_files[0].stat().st_mode), 0o600)

        restarted_again = self.service(transport=FakeGitHubTransport())
        self.assertTrue(
            restarted_again.records_for(self.entry)["adjudicator"]["pending_callback"]
        )
        installed = restarted_again.handle_callback(
            urlencode(
                {
                    "installation_id": "99999",
                    "setup_action": "install",
                    "state": state,
                }
            )
        )
        self.assertEqual(installed["status"], "installed")
        self.assertEqual(installed["repo_id"], self.entry.repo_id)
        self.assertFalse(
            restarted_again.records_for(self.entry)["adjudicator"]["pending_callback"]
        )
        self.assertEqual(consent_files(consents), [])

        after_restart = self.service(transport=FakeGitHubTransport())
        with self.assertRaises(IdentityProvisioningError) as replay:
            after_restart.handle_callback(
                urlencode(
                    {
                        "installation_id": "99999",
                        "setup_action": "install",
                        "state": state,
                    }
                )
            )
        self.assertEqual(replay.exception.code, "ui.identity.state_invalid")
        self.assertNotIn(state, replay.exception.message)
        self.assertFalse(
            after_restart.records_for(self.entry)["adjudicator"]["pending_callback"]
        )

    def test_expired_callback_is_rejected_with_clear_error_and_cleanup(self) -> None:
        service = self.service()
        _started, state = self.begin(service)
        self.now[0] += 901.0
        with self.assertRaises(IdentityProvisioningError) as expired:
            service.handle_callback(
                urlencode({"code": "manifest-code", "state": state})
            )
        self.assertEqual(expired.exception.code, "ui.identity.state_invalid")
        self.assertIn("expired", expired.exception.message)
        self.assertNotIn(state, expired.exception.message)
        self.assertEqual(consent_files(self.state_dir / CONSENT_DIRECTORY), [])
        self.assertFalse(
            service.records_for(self.entry)["adjudicator"]["pending_callback"]
        )
        self.assertEqual(self.transport.requests, [])

    def test_expired_records_are_pruned_when_a_new_instance_starts(self) -> None:
        service = self.service()
        _started, state = self.begin(service)
        self.now[0] += 901.0
        restarted = self.service()
        self.assertEqual(consent_files(self.state_dir / CONSENT_DIRECTORY), [])
        with self.assertRaises(IdentityProvisioningError) as expired:
            restarted.handle_callback(
                urlencode({"code": "manifest-code", "state": state})
            )
        self.assertEqual(expired.exception.code, "ui.identity.state_invalid")
        self.assertIn("expired", expired.exception.message)
        self.assertEqual(self.transport.requests, [])

    def test_corrupt_consent_file_fails_closed(self) -> None:
        service = self.service()
        _started, state = self.begin(service)
        files = consent_files(self.state_dir / CONSENT_DIRECTORY)
        self.assertEqual(len(files), 1)
        files[0].write_text("{not-valid-json", encoding="utf-8")
        restarted = self.service()
        with self.assertRaises(IdentityProvisioningError) as corrupt:
            restarted.handle_callback(
                urlencode({"code": "manifest-code", "state": state})
            )
        self.assertEqual(corrupt.exception.code, "ui.identity.state_invalid")
        self.assertIn("corrupt", corrupt.exception.message)
        self.assertNotIn(state, corrupt.exception.message)
        self.assertEqual(self.transport.requests, [])
        self.assertFalse(
            restarted.records_for(self.entry)["adjudicator"]["pending_callback"]
        )


if __name__ == "__main__":
    unittest.main()
