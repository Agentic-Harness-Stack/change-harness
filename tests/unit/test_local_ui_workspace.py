"""Unit tests for the local workspace registry."""

from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from change_harness.local_ui.workspace import (
    SCHEMA,
    WORKSPACE_ENV,
    RepoEntry,
    Workspace,
    WorkspaceError,
    default_workspace_path,
)


class WorkspaceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "workspace.json"

    def _repo(self, name: str) -> Path:
        root = Path(self.temp.name) / name
        (root / ".git").mkdir(parents=True)
        return root

    def test_default_path_honours_the_explicit_override(self) -> None:
        self.assertEqual(
            default_workspace_path({WORKSPACE_ENV: "/tmp/workspace.json"}),
            Path("/tmp/workspace.json"),
        )

    def test_missing_registry_starts_empty(self) -> None:
        workspace = Workspace(self.path)
        self.assertEqual(workspace.document["schema"], SCHEMA)
        self.assertEqual(workspace.entries(), [])
        self.assertIsNone(workspace.active())

    def test_corrupt_json_is_quarantined(self) -> None:
        self.path.write_text("{not json", encoding="utf-8")
        workspace = Workspace(self.path)
        self.assertEqual(workspace.entries(), [])
        self.assertIn("cannot read workspace registry", workspace.load_warning or "")
        backups = list(self.path.parent.glob(f"{self.path.name}.corrupt-*"))
        self.assertEqual(len(backups), 1)
        self.assertFalse(self.path.exists())

    def test_wrong_schema_is_quarantined(self) -> None:
        self.path.write_text(json.dumps({"schema": "other", "repos": []}), encoding="utf-8")
        workspace = Workspace(self.path)
        self.assertEqual(workspace.entries(), [])
        self.assertIn("unsupported workspace schema", workspace.load_warning or "")

    def test_entry_rejects_missing_identity(self) -> None:
        with self.assertRaises(WorkspaceError):
            RepoEntry.from_mapping({"full_name": "a/b", "path": "/tmp/a"})
        with self.assertRaises(WorkspaceError):
            RepoEntry.from_mapping({"repo_id": "r", "path": "/tmp/a"})
        with self.assertRaises(WorkspaceError):
            RepoEntry.from_mapping({"repo_id": "r", "full_name": "a/b"})

    def test_add_updates_an_existing_checkout_and_active_repo(self) -> None:
        root = self._repo("one")
        workspace = Workspace(self.path)
        first = workspace.add(root, "owner/one")
        second = workspace.add(root, "owner/one")
        self.assertEqual(first.repo_id, second.repo_id)
        self.assertEqual(second.full_name, "owner/one")
        self.assertEqual(workspace.document["active_repo_id"], first.repo_id)
        self.assertEqual(len(workspace.entries()), 1)

    def test_remove_and_prune_missing_links(self) -> None:
        root = self._repo("one")
        workspace = Workspace(self.path)
        entry = workspace.add(root, "owner/one")
        self.assertTrue(workspace.remove(entry.repo_id))
        self.assertFalse(workspace.remove(entry.repo_id))
        self.assertIsNone(workspace.document["active_repo_id"])

        second = self._repo("two")
        entry = workspace.add(second, "owner/two")
        second.rename(second.with_name("two-moved"))
        self.assertEqual(workspace.prune_missing(), [entry.repo_id])
        self.assertEqual(workspace.entries(), [])

    def test_set_active_rejects_unknown_repo(self) -> None:
        workspace = Workspace(self.path)
        with self.assertRaises(WorkspaceError):
            workspace.set_active("r-unknown")

    def test_saved_registry_is_private(self) -> None:
        if os.name != "posix":
            self.skipTest("POSIX file modes are required")
        root = self._repo("one")
        Workspace(self.path).add(root, "owner/one")
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)


    def test_added_at_is_utc(self) -> None:
        root = self._repo("one")
        entry = Workspace(self.path).add(root, "owner/one")
        self.assertTrue(entry.added_at.endswith("Z"), entry.added_at)

    def test_prune_keeps_an_existing_checkout(self) -> None:
        root = self._repo("one")
        workspace = Workspace(self.path)
        entry = workspace.add(root, "owner/one")
        self.assertEqual(workspace.prune_missing(), [])
        self.assertEqual([item.repo_id for item in workspace.entries()], [entry.repo_id])

    def test_summary_redacts_repository_paths(self) -> None:
        root = self._repo("one")
        workspace = Workspace(self.path)
        entry = workspace.add(root, "owner/one")
        summary = workspace.summary()
        self.assertEqual(summary["active_repo_id"], entry.repo_id)
        self.assertEqual(summary["repos"][0]["path"], "one")
        self.assertNotIn(str(root), json.dumps(summary))
