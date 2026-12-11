from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from control_plane.publication_requests import (
    PublicationRequest,
    PublicationRequestError,
    SQLitePublicationRequestStore,
)


def request(**overrides: object) -> PublicationRequest:
    values: dict[str, object] = {
        "tenant_id": "tenant-a",
        "provider": "github",
        "repo": "owner/repo",
        "change_id": "pr-1",
        "base_sha": "a" * 40,
        "head_sha": "b" * 40,
        "tree_sha": "c" * 40,
        "policy_digest": "sha256:" + "d" * 64,
        "delivery_id": "delivery-1",
        "evidence_digest": "sha256:" + "e" * 64,
        "permit_digest": "sha256:" + "f" * 64,
    }
    values.update(overrides)
    return PublicationRequest(**values)  # type: ignore[arg-type]


class SQLitePublicationRequestStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "publication.sqlite3"
        self.store = SQLitePublicationRequestStore(self.path)

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def test_durable_idempotency_and_pending_queue(self) -> None:
        first = request()
        self.assertEqual(self.store.submit(first), first)
        self.assertEqual(self.store.submit(first), first)
        self.assertEqual(self.store.pending("tenant-a"), (first,))
        self.assertEqual(self.store.pending("tenant-b"), ())
        self.store.close()
        self.store = SQLitePublicationRequestStore(self.path)
        self.assertEqual(self.store.get("tenant-a", "delivery-1"), first)

    def test_reused_delivery_with_different_identity_fails(self) -> None:
        self.store.submit(request())
        with self.assertRaises(PublicationRequestError):
            self.store.submit(request(head_sha="9" * 40))

    def test_mark_is_tenant_scoped_and_validates_state(self) -> None:
        self.store.submit(request())
        marked = self.store.mark("tenant-a", "delivery-1", "published")
        self.assertEqual(marked.state, "published")
        self.assertEqual(self.store.pending("tenant-a"), ())
        with self.assertRaises(PublicationRequestError):
            self.store.mark("tenant-b", "delivery-1", "published")
        with self.assertRaises(PublicationRequestError):
            self.store.mark("tenant-a", "delivery-1", "unknown")


if __name__ == "__main__":
    unittest.main()
