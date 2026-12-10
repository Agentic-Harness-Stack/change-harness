from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError

from change_harness.forge import (
    ChangeRef,
    Commit,
    ForgePort,
    MemoryForge,
    MergePort,
)

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
COMMIT = "d" * 40


def make_ref(**overrides: object) -> ChangeRef:
    values: dict[str, object] = {
        "provider": "github",
        "repository": "example/change-harness",
        "change_id": "42",
        "base_sha": BASE,
        "head_sha": HEAD,
    }
    values.update(overrides)
    return ChangeRef(**values)


class ChangeRefTests(unittest.TestCase):
    def test_round_trips_fields(self) -> None:
        ref = make_ref(merge_ref="refs/pull/42/merge", metadata={"draft": False})
        self.assertEqual(ref.provider, "github")
        self.assertEqual(ref.repository, "example/change-harness")
        self.assertEqual(ref.change_id, "42")
        self.assertEqual(ref.base_sha, BASE)
        self.assertEqual(ref.head_sha, HEAD)
        self.assertEqual(ref.merge_ref, "refs/pull/42/merge")
        self.assertFalse(ref.metadata["draft"])

    def test_rejects_empty_identity_fields(self) -> None:
        cases = {
            "provider": {"provider": " "},
            "repository": {"repository": ""},
            "change_id": {"change_id": ""},
        }
        for field, overrides in cases.items():
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    make_ref(**overrides)

    def test_rejects_non_hex_or_wrong_length_shas(self) -> None:
        for field in ("base_sha", "head_sha"):
            for value in ("abc", "g" * 40, "a" * 39, "a" * 41):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        make_ref(**{field: value})

    def test_is_frozen_and_metadata_is_read_only(self) -> None:
        ref = make_ref(metadata={"labels": ("bug",)})
        with self.assertRaises(FrozenInstanceError):
            ref.provider = "gitlab"
        with self.assertRaises(TypeError):
            ref.metadata["labels"] = ()

    def test_merge_ref_is_optional_and_validated(self) -> None:
        self.assertIsNone(make_ref().merge_ref)
        with self.assertRaises(ValueError):
            make_ref(merge_ref="  ")


class CommitTests(unittest.TestCase):
    def test_rejects_invalid_sha(self) -> None:
        with self.assertRaises(ValueError):
            Commit(sha="not-a-sha", tree_sha=TREE)
        with self.assertRaises(ValueError):
            Commit(sha=COMMIT, tree_sha=TREE, parents=("short",))


class MemoryForgeTests(unittest.TestCase):
    def test_returns_by_change_id(self) -> None:
        ref = make_ref()
        forge = MemoryForge([ref])
        self.assertEqual(forge.get_change("42"), ref)

    def test_unknown_change_raises_value_error(self) -> None:
        forge = MemoryForge([make_ref()])
        unknown = make_ref(change_id="404")
        with self.assertRaises(ValueError):
            forge.get_change("404")
        with self.assertRaises(ValueError):
            forge.fetch_commits(unknown)
        with self.assertRaises(ValueError):
            forge.merge_ref(unknown)

    def test_fetch_commits_returns_registered_commits(self) -> None:
        ref = make_ref()
        commit = Commit(sha=COMMIT, tree_sha=TREE, parents=(BASE,))
        forge = MemoryForge([ref], {ref.change_id: [commit]})
        self.assertEqual(forge.fetch_commits(ref), (commit,))

    def test_fetch_commits_defaults_to_empty(self) -> None:
        forge = MemoryForge([make_ref()])
        self.assertEqual(forge.fetch_commits(make_ref()), ())

    def test_merge_ref_returns_configured_ref(self) -> None:
        ref = make_ref(merge_ref="refs/pull/42/merge")
        forge = MemoryForge([ref])
        self.assertEqual(forge.merge_ref(ref), "refs/pull/42/merge")

    def test_duplicate_change_id_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            MemoryForge([make_ref(), make_ref()])

    def test_satisfies_forge_port(self) -> None:
        self.assertIsInstance(MemoryForge([make_ref()]), ForgePort)


class ProviderNeutralityTests(unittest.TestCase):
    def test_gitlab_nested_group_path_and_merge_ref(self) -> None:
        ref = make_ref(
            provider="gitlab",
            repository="gitlab.example.com/acme/platform/runtime/change-harness",
            change_id="7",
            merge_ref="refs/merge-requests/7/head",
        )
        forge = MemoryForge([ref])
        loaded = forge.get_change("7")
        self.assertEqual(
            loaded.repository,
            "gitlab.example.com/acme/platform/runtime/change-harness",
        )
        self.assertEqual(forge.merge_ref(loaded), "refs/merge-requests/7/head")

    def test_gerrit_patchset_ref(self) -> None:
        ref = make_ref(
            provider="gerrit",
            repository="gerrit.example.com/tools/change-harness",
            change_id="I0123456789abcdef0123456789abcdef01234567",
            merge_ref="refs/changes/34/1234/7",
        )
        forge = MemoryForge([ref])
        loaded = forge.get_change(ref.change_id)
        self.assertEqual(loaded.merge_ref, "refs/changes/34/1234/7")
        self.assertEqual(forge.merge_ref(loaded), "refs/changes/34/1234/7")

    def test_merge_ref_may_be_absent(self) -> None:
        ref = make_ref(provider="gerrit", merge_ref=None)
        self.assertIsNone(MemoryForge([ref]).merge_ref(ref))


class FakeMerge:
    def __init__(self, result: dict) -> None:
        self.result = result
        self.calls: list[tuple[ChangeRef, str, str]] = []

    def merge(
        self,
        change_ref: ChangeRef,
        expected_head_sha: str,
        result_tree_sha: str,
    ) -> dict:
        self.calls.append((change_ref, expected_head_sha, result_tree_sha))
        return self.result


class MergePortTests(unittest.TestCase):
    def test_fake_satisfies_merge_port(self) -> None:
        port = FakeMerge({"merged": True})
        self.assertIsInstance(port, MergePort)
        result = port.merge(make_ref(), HEAD, TREE)
        self.assertEqual(result, {"merged": True})
        self.assertEqual(port.calls[0][1], HEAD)
        self.assertEqual(port.calls[0][2], TREE)


if __name__ == "__main__":
    unittest.main()
