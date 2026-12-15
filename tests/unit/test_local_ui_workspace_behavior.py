"""Behavioral tests added from the bounded workspace mutation audit.

The first focused mutmut run (see ``tests/mutation/README.md``) killed 252 of
594 generated mutants but left real behavior gaps: optional repo fields were
never asserted, the config-directory fallback was not exercised, ``get()`` was
not called directly, and the registry file's serialization was not pinned.
These tests cover that behavior; they are ordinary suite tests, not a mutation
dependency.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from change_harness.local_ui import workspace as workspace_module
from change_harness.local_ui.workspace import (
    SCHEMA,
    WORKSPACE_ENV,
    RepoEntry,
    Workspace,
    WorkspaceError,
    default_workspace_path,
)

NOW = "2026-01-01T00:00:00Z"
LATER = "2026-01-02T00:00:00Z"
LATEST = "2026-01-03T00:00:00Z"


class WorkspaceBehaviorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "workspace.json"

    def _repo(self, name: str, *, git: bool = True) -> Path:
        root = self.root / name
        if git:
            (root / ".git").mkdir(parents=True)
        else:
            root.mkdir(parents=True)
        return root

    def _workspace(self, name: str = "workspace.json") -> Workspace:
        return Workspace(self.root / name)

    def _add(self, workspace: Workspace, root: Path, full_name: str) -> RepoEntry:
        with mock.patch.object(workspace_module, "_now", return_value=NOW):
            return workspace.add(root, full_name)

    def test_default_path_uses_the_platform_config_directory(self) -> None:
        configured = self.root / "xdg"
        with mock.patch.dict(
            "os.environ", {"XDG_CONFIG_HOME": str(self.root / "actual")}, clear=False
        ):
            path = default_workspace_path(
                {"XDG_CONFIG_HOME": str(configured), "HOME": str(self.root / "home")}
            )
        self.assertEqual(path, configured / "change-harness" / "workspace.json")

    def test_default_path_without_an_argument_reads_the_process_environment(self) -> None:
        explicit = self.root / "explicit.json"
        with mock.patch.dict("os.environ", {WORKSPACE_ENV: str(explicit)}, clear=False):
            self.assertEqual(default_workspace_path(), explicit)

    def test_repo_ids_are_stable_twelve_hex_characters(self) -> None:
        root = self._repo("one")
        first = self._add(self._workspace("a.json"), root, "owner/one")
        second = self._add(self._workspace("b.json"), root, "owner/one")
        renamed = self._add(self._workspace("c.json"), root, "owner/other")
        self.assertRegex(first.repo_id, r"^r-[0-9a-f]{12}$")
        self.assertEqual(first.repo_id, second.repo_id)
        self.assertNotEqual(first.repo_id, renamed.repo_id)

    def test_optional_entry_fields_round_trip(self) -> None:
        root = self._repo("one")
        document = {
            "repo_id": "r-1",
            "full_name": "owner/one",
            "path": str(root),
            "display_name": "Display",
            "pinned": True,
            "added_at": NOW,
            "last_opened_at": LATER,
            "aliases": ["one", 2],
        }
        entry = RepoEntry.from_mapping(document)
        self.assertEqual(entry.display_name, "Display")
        self.assertTrue(entry.pinned)
        self.assertEqual(entry.added_at, NOW)
        self.assertEqual(entry.last_opened_at, LATER)
        self.assertEqual(entry.aliases, ("one", "2"))
        expected = dict(
            document,
            aliases=["one", "2"],
            display_path="one",
            remote_url=None,
        )
        self.assertEqual(entry.to_document(), expected)

    def test_entry_defaults_for_a_minimal_mapping(self) -> None:
        entry = RepoEntry.from_mapping(
            {"repo_id": "r-1", "full_name": "owner/one", "path": "/tmp/one"}
        )
        self.assertEqual(entry.display_name, "one")
        self.assertFalse(entry.pinned)
        self.assertEqual(entry.added_at, "")
        self.assertIsNone(entry.last_opened_at)
        self.assertEqual(entry.aliases, ())

    def test_redacted_paths_use_the_last_path_component(self) -> None:
        entry = RepoEntry(repo_id="r-1", full_name="owner/one", path="/a/b/one/", display_name="one")
        self.assertEqual(entry.to_document(redact_path=True)["path"], "one")
        mixed = RepoEntry(repo_id="r-1", full_name="owner/one", path="a\\b\\one\\", display_name="one")
        self.assertEqual(mixed.to_document(redact_path=True)["path"], "one")
        root = RepoEntry(repo_id="r-1", full_name="owner/one", path="/", display_name="one")
        self.assertEqual(root.to_document(redact_path=True)["path"], "/")
        x_name = RepoEntry(repo_id="r-1", full_name="owner/XX", path="/a/XX", display_name="XX")
        self.assertEqual(x_name.to_document(redact_path=True)["path"], "XX")
        spaced = RepoEntry(
            repo_id="r-1", full_name="owner/one", path="/a/one ", display_name="one "
        )
        self.assertEqual(spaced.to_document(redact_path=True)["path"], "one ")

    def test_a_new_workspace_has_the_documented_empty_shape(self) -> None:
        workspace = self._workspace()
        self.assertEqual(
            workspace.document,
            {
                "schema": SCHEMA,
                "workspace_id": "local",
                "active_repo_id": None,
                "repos": [],
                "preferences": {
                    "language": "zh",
                    "theme": "auto",
                    "default_landing": "auto",
                },
            },
        )
        summary = workspace.summary()
        self.assertEqual(summary["schema"], "change-harness/workspace-summary/v0.1")
        self.assertEqual(summary["workspace_id"], "local")
        self.assertEqual(summary["preferences"], workspace.document["preferences"])
        self.assertEqual(summary["warnings"], [])

    def test_loading_a_sparse_entry_normalizes_and_persists_defaults(self) -> None:
        root = self._repo("one")
        self.path.write_text(
            json.dumps(
                {
                    "schema": SCHEMA,
                    "repos": [
                        {"repo_id": "r-1", "full_name": "owner/one", "path": str(root)}
                    ],
                }
            ),
            encoding="utf-8",
        )
        workspace = Workspace(self.path)
        document = workspace.document
        self.assertEqual(document["workspace_id"], "local")
        self.assertIsNone(document["active_repo_id"])
        self.assertEqual(
            document["preferences"],
            {"language": "zh", "theme": "auto", "default_landing": "auto"},
        )
        self.assertEqual(
            document["repos"],
            [
                {
                    "repo_id": "r-1",
                    "full_name": "owner/one",
                    "path": str(root),
                    "display_name": "one",
                    "pinned": False,
                    "added_at": "",
                    "last_opened_at": None,
                    "aliases": [],
                    "display_path": "one",
                    "remote_url": None,
                }
            ],
        )

    def test_non_object_json_is_quarantined(self) -> None:
        self.path.write_text("[]", encoding="utf-8")
        workspace = Workspace(self.path)
        self.assertEqual(workspace.entries(), [])
        self.assertEqual(
            (workspace.load_warning or "").split(";", 1)[0],
            "workspace registry is not a JSON object",
        )

    def test_a_registry_without_a_repos_list_is_quarantined(self) -> None:
        self.path.write_text(
            json.dumps({"schema": SCHEMA, "repos": {}}), encoding="utf-8"
        )
        workspace = Workspace(self.path)
        self.assertEqual(workspace.entries(), [])
        self.assertEqual(
            (workspace.load_warning or "").split(";", 1)[0],
            "workspace registry has no repos list",
        )

    def test_an_unsupported_schema_reports_the_value(self) -> None:
        self.path.write_text(
            json.dumps({"schema": "other", "repos": []}), encoding="utf-8"
        )
        workspace = Workspace(self.path)
        self.assertEqual(workspace.entries(), [])
        self.assertTrue(
            (workspace.load_warning or "").startswith(
                "unsupported workspace schema: 'other'"
            ),
            workspace.load_warning,
        )

    def test_quarantine_backup_names_use_a_utc_timestamp(self) -> None:
        self.path.write_text("{not json", encoding="utf-8")
        workspace = Workspace(self.path)
        self.assertEqual(workspace.entries(), [])
        backups = list(self.root.glob("workspace.json.corrupt-*"))
        self.assertEqual(len(backups), 1)
        self.assertRegex(backups[0].name, r"^workspace\.json\.corrupt-\d{8}T\d{6}Z$")

    def test_an_invalid_loaded_entry_is_quarantined(self) -> None:
        self.path.write_text(
            json.dumps(
                {"schema": SCHEMA, "repos": [{"repo_id": "r-1", "full_name": "o/n"}]}
            ),
            encoding="utf-8",
        )
        workspace = Workspace(self.path)
        self.assertEqual(workspace.entries(), [])
        self.assertIn("has no path", workspace.load_warning or "")
        self.assertFalse(self.path.exists())
        self.assertEqual(len(list(self.root.glob("workspace.json.corrupt-*"))), 1)
        self.assertTrue(workspace.summary()["warnings"])

    def test_entry_rejects_empty_identity_fields(self) -> None:
        valid = {"repo_id": "r-1", "full_name": "owner/one", "path": "/tmp/one"}
        for field, message in (
            ("repo_id", "repo entry has no repo_id"),
            ("full_name", "repo r-1 has no full_name"),
            ("path", "repo r-1 has no path"),
        ):
            with self.subTest(field=field):
                document = dict(valid, **{field: ""})
                with self.assertRaises(WorkspaceError) as caught:
                    RepoEntry.from_mapping(document)
                self.assertEqual(str(caught.exception), message)

    def test_aliases_from_a_non_list_are_ignored(self) -> None:
        entry = RepoEntry.from_mapping(
            {
                "repo_id": "r-1",
                "full_name": "owner/one",
                "path": "/tmp/one",
                "aliases": "abc",
            }
        )
        self.assertEqual(entry.aliases, ())

    def test_a_workspace_without_a_path_uses_the_default_registry(self) -> None:
        explicit = self.root / "explicit.json"
        with mock.patch.dict("os.environ", {WORKSPACE_ENV: str(explicit)}, clear=False):
            workspace = Workspace()
        self.assertEqual(workspace.path, explicit)

    def test_inferred_names_sanitize_the_directory(self) -> None:
        root = self._repo("repo name!!")
        with mock.patch.object(workspace_module, "_now", return_value=NOW):
            entry = Workspace(self.path).add(root)
        self.assertEqual(entry.full_name, "local/repo-name")
        self.assertEqual(entry.display_name, "repo name!!")
        with mock.patch.object(workspace_module, "_now", return_value=NOW):
            trailing = Workspace(self.root / "trailing.json").add(self._repo("repoX-"))
            empty = Workspace(self.root / "empty.json").add(self._repo("!!!"))
        self.assertEqual(trailing.full_name, "local/repoX")
        self.assertEqual(empty.full_name, "local/repo")

    def test_a_configured_repository_is_used_for_inference(self) -> None:
        root = self._repo("configured")
        (root / "change-harness.yaml").write_text(
            json.dumps({"repository": "owner/from-config"}), encoding="utf-8"
        )
        workspace = self._workspace("configured.json")
        with mock.patch.object(workspace_module, "_now", return_value=NOW):
            entry = workspace.add(root)
        self.assertEqual(entry.full_name, "owner/from-config")
        self.assertEqual(entry.display_name, "configured")

    def test_add_rejects_an_invalid_path_and_a_blank_name(self) -> None:
        workspace = self._workspace()
        with self.assertRaises(WorkspaceError) as invalid:
            workspace.add("\0bad", "owner/one")
        self.assertEqual(str(invalid.exception), "invalid repository path")
        root = self._repo("one")
        with self.assertRaises(WorkspaceError) as blank:
            workspace.add(root, "   ")
        self.assertEqual(
            str(blank.exception), "could not infer owner/name; pass it explicitly"
        )

    def test_add_rejects_a_missing_directory_and_a_non_checkout(self) -> None:
        workspace = self._workspace()
        missing = self.root / "missing"
        with self.assertRaisesRegex(WorkspaceError, "not a directory: missing"):
            workspace.add(missing, "owner/one")
        plain = self._repo("plain", git=False)
        with self.assertRaisesRegex(
            WorkspaceError, "not a git checkout or change-harness repository: plain"
        ):
            workspace.add(plain, "owner/one")

    def test_a_change_harness_yaml_counts_as_a_checkout(self) -> None:
        root = self.root / "configured"
        root.mkdir()
        (root / "change-harness.yaml").write_text(
            json.dumps({"repository": "owner/configured"}), encoding="utf-8"
        )
        entry = self._add(self._workspace(), root, "owner/configured")
        self.assertEqual(entry.full_name, "owner/configured")
        self.assertEqual(entry.display_name, "configured")

    def test_add_infers_a_local_name_when_none_is_given(self) -> None:
        root = self._repo("one")
        workspace = self._workspace()
        with mock.patch.object(workspace_module, "_now", return_value=NOW):
            entry = workspace.add(root)
        self.assertEqual(entry.full_name, "local/one")
        self.assertEqual(entry.display_name, "one")
        self.assertEqual(entry.added_at, NOW)
        self.assertEqual(entry.last_opened_at, NOW)

    def test_updating_an_existing_checkout_resets_the_display_name(self) -> None:
        root = self._repo("one")
        self.path.write_text(
            json.dumps(
                {
                    "schema": SCHEMA,
                    "repos": [
                        {
                            "repo_id": "r-1",
                            "full_name": "owner/one",
                            "path": str(root),
                            "display_name": "Custom",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        workspace = Workspace(self.path)
        with mock.patch.object(workspace_module, "_now", return_value=LATER):
            entry = workspace.add(root, "owner/one")
        self.assertEqual(entry.display_name, "one")
        self.assertEqual(entry.added_at, "")

    def test_adding_the_same_checkout_updates_without_duplicating(self) -> None:
        root = self._repo("one")
        workspace = self._workspace()
        with mock.patch.object(workspace_module, "_now", side_effect=[NOW, LATER]):
            first = workspace.add(root, "owner/one")
            second = workspace.add(root, "owner/renamed")
        self.assertEqual(second.repo_id, first.repo_id)
        self.assertEqual(second.full_name, "owner/renamed")
        self.assertEqual(second.display_name, "one")
        self.assertEqual(second.added_at, NOW)
        self.assertEqual(second.last_opened_at, LATER)
        self.assertEqual(len(workspace.entries()), 1)
        self.assertEqual(workspace.entries()[0].full_name, "owner/renamed")
        self.assertEqual(workspace.document["active_repo_id"], first.repo_id)
        persisted = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(persisted["repos"][0]["full_name"], "owner/renamed")
        self.assertEqual(
            set(persisted),
            {"schema", "workspace_id", "active_repo_id", "repos", "preferences"},
        )

    def test_save_uses_a_temporary_file_beside_the_registry(self) -> None:
        root = self._repo("one")
        workspace = Workspace(self.path)
        real_mkstemp = tempfile.mkstemp
        with mock.patch.object(
            workspace_module.tempfile, "mkstemp", wraps=real_mkstemp
        ) as mkstemp, mock.patch.object(
            workspace_module.os, "fdopen", wraps=os.fdopen
        ) as fdopen:
            self._add(workspace, root, "owner/one")
        self.assertEqual(mkstemp.call_args.kwargs["dir"], self.path.parent)
        self.assertEqual(mkstemp.call_args.kwargs["prefix"], f".{self.path.name}.")
        self.assertEqual(mkstemp.call_args.kwargs["suffix"], ".tmp")
        self.assertEqual(fdopen.call_args.kwargs["encoding"], "utf-8")
        self.assertEqual(fdopen.call_args.kwargs["newline"], "\n")

    def test_save_creates_parents_and_writes_sorted_indented_json(self) -> None:
        root = self._repo("one")
        path = self.root / "nested" / "deep" / "workspace.json"
        workspace = Workspace(path)
        self._add(workspace, root, "owner/one")
        text = path.read_text(encoding="utf-8")
        self.assertTrue(path.parent.is_dir())
        self.assertTrue(text.endswith("\n"))
        self.assertFalse(text.endswith("\n\n"))
        self.assertIn('\n  "schema":', text)
        self.assertLess(text.index('"active_repo_id"'), text.index('"schema"'))
        payload = json.loads(text)
        self.assertEqual(payload["schema"], SCHEMA)
        active = workspace.document["active_repo_id"]
        self.assertEqual([entry.repo_id for entry in workspace.entries()], [active])
        self.assertEqual(list(path.parent.glob(f".{path.name}.*.tmp")), [])

    def test_get_returns_the_matching_entry_and_none_otherwise(self) -> None:
        root = self._repo("one")
        workspace = self._workspace()
        entry = self._add(workspace, root, "owner/one")
        self.assertEqual(workspace.get(entry.repo_id).repo_id, entry.repo_id)
        self.assertIsNone(workspace.get("r-unknown"))

    def test_active_falls_back_to_the_first_entry(self) -> None:
        one = self._repo("one")
        two = self._repo("two")
        workspace = self._workspace()
        first = self._add(workspace, one, "owner/one")
        second = self._add(workspace, two, "owner/two")
        workspace.document["active_repo_id"] = "r-missing"
        self.assertEqual(workspace.active().repo_id, first.repo_id)
        workspace.set_active(second.repo_id)
        self.assertEqual(workspace.active().repo_id, second.repo_id)
        workspace.document["active_repo_id"] = 5
        self.assertEqual(workspace.active().repo_id, first.repo_id)

    def test_set_active_reports_an_unknown_repo(self) -> None:
        with self.assertRaisesRegex(WorkspaceError, "unknown repo: r-unknown"):
            Workspace(self.path).set_active("r-unknown")

    def test_set_active_updates_the_timestamp_and_active_id(self) -> None:
        one = self._repo("one")
        two = self._repo("two")
        workspace = self._workspace()
        first = self._add(workspace, one, "owner/one")
        self._add(workspace, two, "owner/two")
        with mock.patch.object(workspace_module, "_now", return_value=LATEST):
            updated = workspace.set_active(first.repo_id)
        self.assertEqual(updated.last_opened_at, LATEST)
        self.assertEqual(updated.added_at, first.added_at)
        self.assertEqual(workspace.document["active_repo_id"], first.repo_id)

    def test_removing_the_active_entry_promotes_the_next(self) -> None:
        one = self._repo("one")
        two = self._repo("two")
        workspace = self._workspace()
        first = self._add(workspace, one, "owner/one")
        second = self._add(workspace, two, "owner/two")
        workspace.set_active(first.repo_id)
        self.assertTrue(workspace.remove(first.repo_id))
        self.assertEqual(workspace.document["active_repo_id"], second.repo_id)

    def test_pruning_the_active_entry_promotes_the_next(self) -> None:
        one = self._repo("one")
        two = self._repo("two")
        workspace = self._workspace()
        first = self._add(workspace, one, "owner/one")
        second = self._add(workspace, two, "owner/two")
        workspace.set_active(first.repo_id)
        shutil.rmtree(one)
        self.assertEqual(workspace.prune_missing(), [first.repo_id])
        self.assertEqual(workspace.document["active_repo_id"], second.repo_id)

    def test_remove_promotes_a_remaining_entry(self) -> None:
        one = self._repo("one")
        two = self._repo("two")
        workspace = self._workspace()
        first = self._add(workspace, one, "owner/one")
        second = self._add(workspace, two, "owner/two")
        self.assertTrue(workspace.remove(first.repo_id))
        self.assertEqual(workspace.document["active_repo_id"], second.repo_id)
        self.assertFalse(workspace.remove("r-unknown"))
        self.assertTrue(workspace.remove(second.repo_id))
        self.assertIsNone(workspace.document["active_repo_id"])
        self.assertEqual(workspace.entries(), [])

    def test_prune_removes_missing_links_and_promotes_the_active_one(self) -> None:
        one = self._repo("one")
        two = self._repo("two")
        workspace = self._workspace()
        first = self._add(workspace, one, "owner/one")
        second = self._add(workspace, two, "owner/two")
        workspace.set_active(second.repo_id)
        shutil.rmtree(one)
        self.assertEqual(workspace.prune_missing(), [first.repo_id])
        self.assertEqual([entry.repo_id for entry in workspace.entries()], [second.repo_id])
        self.assertEqual(workspace.document["active_repo_id"], second.repo_id)
        shutil.rmtree(two)
        self.assertEqual(workspace.prune_missing(), [second.repo_id])
        self.assertEqual(workspace.entries(), [])
        self.assertIsNone(workspace.document["active_repo_id"])


    def _remote_value(self, *, stdout: str = "", returncode: int = 0, side_effect=None):
        completed = subprocess.CompletedProcess([], returncode, stdout=stdout, stderr="")
        with mock.patch.object(
            workspace_module.subprocess,
            "run",
            side_effect=side_effect,
            return_value=completed,
        ) as run:
            value = workspace_module._remote_url("/repo")
        return value, run

    def test_remote_url_normalizes_http_ssh_and_scp_forms(self) -> None:
        cases = (
            ("https://github.com/org/repo.git/\n\x00", "https://github.com/org/repo"),
            ("https://github.com/org/repo", "https://github.com/org/repo"),
            ("git@github.com:org/repo.git", "https://github.com/org/repo"),
            ("git@github.com:/org/repo.git", "https://github.com/org/repo"),
            ("git@github.com:org/repo:extra", "https://github.com/org/repo:extra"),
            ("ssh://git@github.com:2222/org/repo.git", "https://github.com/org/repo"),
            ("ssh://git@github.com/org/repo", "https://github.com/org/repo"),
            ("http://github.com/org/repo", "https://github.com/org/repo"),
            ("https://github.com/org/repoX", "https://github.com/org/repoX"),
        )
        for raw, expected in cases:
            with self.subTest(raw=raw):
                value, run = self._remote_value(stdout=raw)
                self.assertEqual(value, expected)
                args, kwargs = run.call_args
                self.assertEqual(
                    args[0],
                    [
                        "git",
                        "-c",
                        "core.fsmonitor=false",
                        "-C",
                        "/repo",
                        "config",
                        "--get",
                        "remote.origin.url",
                    ],
                )
                self.assertEqual(
                    kwargs,
                    {
                        "capture_output": True,
                        "text": True,
                        "encoding": "utf-8",
                        "errors": "replace",
                        "timeout": 2,
                        "check": False,
                    },
                )

    def test_remote_url_rejects_unsafe_or_incomplete_values(self) -> None:
        rejected = (
            "",
            "   \r\n\x00",
            "file:///tmp/repo",
            "ftp://github.com/org/repo",
            "https://github.com",
            "https://github.com/",
            "https://github.com/org/repo?x=1",
            "https://github.com/org/repo#frag",
            "https://user:pass@github.com/org/repo",
            "https://user@github.com/org/repo",
            "ssh:///org/repo",
            "git@github.com:",
            "https://github.com/" + "a" * 2049,
        )
        for raw in rejected:
            with self.subTest(raw=raw[:80]):
                value, _ = self._remote_value(stdout=raw)
                self.assertIsNone(value)

    def test_remote_url_rejects_failed_command_and_length_boundary(self) -> None:
        value, _ = self._remote_value(stdout="https://github.com/org/repo", returncode=1)
        self.assertIsNone(value)
        exact = "https://github.com/" + "a" * 2029
        self.assertEqual(len(exact), 2048)
        value, _ = self._remote_value(stdout=exact)
        self.assertEqual(value, exact)
        too_long = exact + "b"
        value, _ = self._remote_value(stdout=too_long)
        self.assertIsNone(value)
        for exc in (OSError("no git"), ValueError("bad"), subprocess.TimeoutExpired("git", 2)):
            with self.subTest(exc=type(exc).__name__):
                value, _ = self._remote_value(side_effect=exc)
                self.assertIsNone(value)

    def test_display_path_under_home_uses_tilde_form(self) -> None:
        with mock.patch.object(workspace_module.Path, "home", return_value=self.root):
            self.assertEqual(
                workspace_module._display_path(str(self.root / "sub" / "repo")),
                "~/sub/repo",
            )

if __name__ == "__main__":
    unittest.main()
