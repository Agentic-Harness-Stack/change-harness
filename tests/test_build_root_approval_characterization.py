"""Read-only characterization of ``scripts/build_root_approval.py`` (#321).

Part of #321 (one complexity hotspot per PR).  ``build_root_approval.py``
builds the *unsigned* C0 root-approval document: it binds a checked-out HEAD,
a merge base, a result tree, a policy digest, a C0 path digest and a revocation
epoch into one JSON object.  It was the least covered gate script in the
repository (19%, 86 of 106 statements uncovered): the existing
``test_build_root_approval_message.py`` only reads the source text and runs
``--help`` through a subprocess, so no branch inside ``build()`` or ``main()``
is characterized.

This file adds **zero production changes**.  Discipline matching the earlier
#321 PRs:

* The script is loaded with ``importlib.util.spec_from_file_location`` under a
  private module name, so its ``__main__`` guard never fires and
  ``sys.modules['build_root_approval']`` stays untouched.  The script's own
  ``sys.path`` bootstrap is isolated on a copied list while it executes.
* No test-to-test imports, no ``helpers.py`` dependency, no reserved fixture
  names, no bare ``assert``, no network, no repository writes.
* Every external port is injected in-file: ``git`` subprocesses, the
  ``root_approval`` helpers, ``secrets.token_hex`` and ``datetime.now`` are
  patched; filesystem I/O is confined to ``tempfile.TemporaryDirectory``.

The point of a characterization test is to pin *today's* behaviour, including
its rough edges, so a later refactor cannot silently change a fail-closed
guard.  Nothing here asserts that the behaviour is desirable.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

_REPO = Path(__file__).resolve().parents[1]
_SCRIPT = _REPO / "scripts" / "build_root_approval.py"

_SPEC = importlib.util.spec_from_file_location("_ch_build_root_approval_characterization", _SCRIPT)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError(f"cannot load {_SCRIPT}")
bra = importlib.util.module_from_spec(_SPEC)
# The script inserts REPO/src at sys.path[0] at import time.  Give it a private
# copy so the test process's sys.path is byte-for-byte unchanged afterwards.
with mock.patch.object(sys, "path", list(sys.path)):
    _SPEC.loader.exec_module(bra)

_HEAD = "h" * 40
_BASE = "b" * 40
_TREE = "t" * 40
_REPO_NAME = "Agentic-Harness-Stack/change-harness"
_MAIN_REF = "origin/main"
_DOCUMENT_NAME = "root-approval.json"
_POLICY_DIGEST = "sha256:" + "p" * 64
_C0_DIGEST = "sha256:" + "c" * 64
_GATES_TEXT = (
    "schema: change-harness/gates-lock/v0.1\n"
    "epoch: {epoch}\n"
    'created_at: "2026-01-01T00:00:00Z"\n'
    "pins:\n"
    "  gate_scripts_digest: sha256:x\n"
)
_REVOCATIONS_DOC = {
    "schema": "change-harness/revocations/v0.1",
    "epoch": 0,
    "revoked": [],
}
_FROZEN = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


class _FrozenDatetime:
    """Replace only ``datetime.now``; ``timedelta`` stays real."""

    @staticmethod
    def now(tz: object = None) -> datetime:
        return _FROZEN


def _classifier(path: str) -> str:
    return "C0" if path.startswith("root/") else "R1"


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self._write_epochs()

    # ------------------------------------------------------------------
    # Fixtures: all in-file, all confined to self.base.
    # ------------------------------------------------------------------
    def _write_epochs(self, gates: int = 1, revocations: int = 0) -> None:
        self.gates = self.base / "gates.lock"
        self.revocations = self.base / "revocations.json"
        self.gates.write_text(_GATES_TEXT.format(epoch=gates), encoding="utf-8")
        self.revocations.write_text(
            json.dumps(dict(_REVOCATIONS_DOC, epoch=revocations)),
            encoding="utf-8",
        )

    def _args(self, **overrides: object) -> argparse.Namespace:
        args = argparse.Namespace(
            repo=_REPO_NAME,
            base=_BASE,
            head=_HEAD,
            repo_dir=self.base,
            base_repo=self.base / "harness",
            main=_MAIN_REF,
            gates=self.gates,
            revocations=self.revocations,
            key_id="root-2026-01",
            epoch=None,
            ttl=86400,
            out=self.base / _DOCUMENT_NAME,
        )
        for name, value in overrides.items():
            setattr(args, name, value)
        return args

    def _cli_args(self, *extra: str, out: Path | None = None) -> list[str]:
        argv = [
            "--repo",
            _REPO_NAME,
            "--base",
            _BASE,
            "--head",
            _HEAD,
            "--repo-dir",
            str(self.base),
            "--base-repo",
            str(self.base / "harness"),
            "--main",
            _MAIN_REF,
            "--gates",
            str(self.gates),
            "--revocations",
            str(self.revocations),
            "--key-id",
            "root-2026-01",
            "--ttl",
            "86400",
            "--out",
            str(out or self.base / _DOCUMENT_NAME),
        ]
        argv.extend(extra)
        return argv

    def _git_calls(
        self,
        *,
        head: str = _HEAD,
        base: str = _BASE,
        tree: str = _TREE,
        paths: tuple[str, ...] = ("root/gates.lock", "scripts/tool.py"),
    ):
        def fake(repo: Path, *args: str) -> str:
            if args[:1] == ("rev-parse",):
                target = args[1]
                if target == "HEAD":
                    return head
                if target.endswith("^{tree}"):
                    return tree
            elif args[:1] == ("merge-base",):
                return base
            elif args[:1] == ("diff",):
                return "".join(path + "\0" for path in paths)
            raise RuntimeError(f"unexpected git call: {args}")

        return fake

    def _patches(self, **overrides: object) -> dict:
        patches: dict = {
            "git": mock.Mock(side_effect=self._git_calls()),
            "load_policy_from_tree": mock.Mock(return_value={"schema": "policy"}),
            "default_classifier": mock.Mock(return_value=_classifier),
            "c0_paths_digest": mock.Mock(return_value=_C0_DIGEST),
            "policy_digest": mock.Mock(return_value=_POLICY_DIGEST),
            "secrets": SimpleNamespace(token_hex=lambda n: "a" * (n * 2)),
            "datetime": _FrozenDatetime,
        }
        patches.update(overrides)
        return patches

    @contextlib.contextmanager
    def _patched(self, **overrides: object):
        with contextlib.ExitStack() as stack:
            mocks = {}
            for name, value in self._patches(**overrides).items():
                mocks[name] = stack.enter_context(mock.patch.object(bra, name, value))
            yield mocks

    def _build(self, args: argparse.Namespace | None = None, **overrides: object):
        out_buf, err_buf = io.StringIO(), io.StringIO()
        args = args if args is not None else self._args()
        with self._patched(**overrides) as mocks:
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                document, summary = bra.build(args)
        return SimpleNamespace(
            document=document,
            summary=summary,
            out=out_buf.getvalue(),
            err=err_buf.getvalue(),
            mocks=mocks,
        )

    def _invoke_main(self, argv: list[str] | None = None, **overrides: object):
        out_buf, err_buf = io.StringIO(), io.StringIO()
        argv = argv if argv is not None else self._cli_args()
        with self._patched(**overrides) as mocks:
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                rc = bra.main(argv)
        return SimpleNamespace(
            rc=rc,
            out=out_buf.getvalue(),
            err=err_buf.getvalue(),
            mocks=mocks,
        )


# ---------------------------------------------------------------------------
# Module contract
# ---------------------------------------------------------------------------
class ModuleContractTests(_Base):
    def test_document_name_is_root_approval_json(self) -> None:
        self.assertEqual(bra.DOCUMENT_NAME, "root-approval.json")

    def test_max_ttl_is_72_hours(self) -> None:
        self.assertEqual(bra.MAX_TTL, timedelta(hours=72))
        self.assertEqual(int(bra.MAX_TTL.total_seconds()), 259200)

    def test_policy_relative_path_is_under_policies(self) -> None:
        self.assertEqual(
            bra.POLICY_RELATIVE.as_posix(),
            "policies/change-harness.policy.json",
        )

    def test_build_error_is_a_runtime_error(self) -> None:
        self.assertTrue(issubclass(bra.BuildError, RuntimeError))

    def test_root_approval_error_is_imported_not_redefined(self) -> None:
        from change_harness.root_approval import RootApprovalError

        self.assertIs(bra.RootApprovalError, RootApprovalError)

    def test_private_module_name_keeps_main_guard_dormant(self) -> None:
        self.assertEqual(bra.__name__, "_ch_build_root_approval_characterization")
        self.assertNotIn("build_root_approval", sys.modules)

    def test_script_never_mentions_a_private_key(self) -> None:
        source = _SCRIPT.read_text(encoding="utf-8")
        self.assertIn("never reads a private key", source)


# ---------------------------------------------------------------------------
# git() / _changed_paths() / _timestamp()
# ---------------------------------------------------------------------------
class GitHelperTests(_Base):
    def test_git_returns_stripped_stdout(self) -> None:
        run = mock.Mock(return_value=SimpleNamespace(returncode=0, stdout="  abc  \n", stderr=""))
        with mock.patch.object(bra, "subprocess", SimpleNamespace(run=run)):
            self.assertEqual(bra.git(self.base, "rev-parse", "HEAD"), "abc")
        self.assertEqual(
            run.call_args.args[0],
            ["git", "-C", str(self.base), "rev-parse", "HEAD"],
        )

    def test_git_uses_capture_text_utf8_and_no_check(self) -> None:
        run = mock.Mock(return_value=SimpleNamespace(returncode=0, stdout="ok", stderr=""))
        with mock.patch.object(bra, "subprocess", SimpleNamespace(run=run)):
            bra.git(self.base, "status")
        kwargs = run.call_args.kwargs
        self.assertTrue(kwargs["capture_output"])
        self.assertTrue(kwargs["text"])
        self.assertEqual(kwargs["encoding"], "utf-8")
        self.assertFalse(kwargs["check"])

    def test_git_raises_build_error_with_stderr_on_failure(self) -> None:
        run = mock.Mock(
            return_value=SimpleNamespace(returncode=128, stdout="", stderr="fatal: bad revision\n")
        )
        with mock.patch.object(bra, "subprocess", SimpleNamespace(run=run)):
            with self.assertRaises(bra.BuildError) as caught:
                bra.git(self.base, "rev-parse", "nope")
        self.assertIn("git rev-parse nope failed", str(caught.exception))
        self.assertIn("fatal: bad revision", str(caught.exception))

    def test_changed_paths_splits_nul_and_drops_empty_fields(self) -> None:
        git = mock.Mock(return_value="a.py\0\0dir/b.py\0")
        with mock.patch.object(bra, "git", git):
            self.assertEqual(
                bra._changed_paths(self.base, _BASE, _HEAD),
                ["a.py", "dir/b.py"],
            )
        self.assertEqual(
            git.call_args.args,
            (
                self.base,
                "diff",
                "--name-only",
                "-z",
                "--no-renames",
                _BASE,
                _HEAD,
            ),
        )

    def test_changed_paths_on_empty_diff(self) -> None:
        with mock.patch.object(bra, "git", mock.Mock(return_value="")):
            self.assertEqual(bra._changed_paths(self.base, _BASE, _HEAD), [])

    def test_changed_paths_keeps_both_rename_sides(self) -> None:
        # --no-renames is what makes both sides appear; pin the flag choice.
        with mock.patch.object(bra, "git", mock.Mock(return_value="old\0new\0")):
            paths = bra._changed_paths(self.base, _BASE, _HEAD)
        self.assertEqual(paths, ["old", "new"])

    def test_timestamp_uses_z_suffix(self) -> None:
        self.assertEqual(bra._timestamp(_FROZEN), "2026-01-02T03:04:05Z")

    def test_timestamp_converts_non_utc_to_utc(self) -> None:
        moment = datetime(2026, 1, 2, 11, 4, 5, tzinfo=timezone(timedelta(hours=8)))
        self.assertEqual(bra._timestamp(moment), "2026-01-02T03:04:05Z")

    def test_timestamp_preserves_microseconds(self) -> None:
        moment = datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=UTC)
        self.assertEqual(bra._timestamp(moment), "2026-01-02T03:04:05.123456Z")


# ---------------------------------------------------------------------------
# _read_epoch()
# ---------------------------------------------------------------------------
class ReadEpochTests(_Base):
    def _lock(self, text: str) -> Path:
        path = self.base / "probe.lock"
        path.write_text(text, encoding="utf-8")
        return path

    def _doc(self, text: str) -> Path:
        path = self.base / "probe.json"
        path.write_text(text, encoding="utf-8")
        return path

    def test_lock_reads_epoch_line(self) -> None:
        self.assertEqual(bra._read_epoch(self._lock(_GATES_TEXT.format(epoch=7)), "gates.lock"), 7)

    def test_lock_tolerates_leading_space_and_trailing_space(self) -> None:
        self.assertEqual(bra._read_epoch(self._lock("  epoch:   9  \n"), "x.lock"), 9)

    def test_lock_ignores_keys_that_only_start_with_epoch(self) -> None:
        self.assertEqual(bra._read_epoch(self._lock("epochs: 3\nepoch: 4\n"), "x.lock"), 4)

    def test_lock_rejects_non_integer_epoch(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            bra._read_epoch(self._lock("epoch: abc\n"), "x.lock")
        self.assertIn("x.lock epoch is not an integer", str(caught.exception))

    def test_lock_requires_an_epoch_line(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            bra._read_epoch(self._lock("pins:\n  gate: sha256:x\n"), "x.lock")
        self.assertIn("x.lock has no epoch", str(caught.exception))

    def test_lock_reads_utf8_sig_with_bom(self) -> None:
        path = self.base / "bom.lock"
        path.write_text("\ufeffepoch: 5\n", encoding="utf-8")
        self.assertEqual(bra._read_epoch(path, "x.lock"), 5)

    def test_json_reads_epoch(self) -> None:
        self.assertEqual(bra._read_epoch(self._doc('{"epoch": 11}'), "revocations.json"), 11)

    def test_json_rejects_malformed_json(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            bra._read_epoch(self._doc("not json"), "revocations.json")
        self.assertIn("revocations.json has no readable epoch", str(caught.exception))

    def test_json_rejects_missing_key(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            bra._read_epoch(self._doc("{}"), "revocations.json")
        self.assertIn("has no readable epoch", str(caught.exception))

    def test_json_rejects_null_document(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            bra._read_epoch(self._doc("null"), "revocations.json")
        self.assertIn("has no readable epoch", str(caught.exception))

    def test_json_rejects_boolean_epoch(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            bra._read_epoch(self._doc('{"epoch": true}'), "revocations.json")
        self.assertIn("revocations.json epoch is not an integer", str(caught.exception))

    def test_json_rejects_string_epoch(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            bra._read_epoch(self._doc('{"epoch": "5"}'), "revocations.json")
        self.assertIn("epoch is not an integer", str(caught.exception))

    def test_json_rejects_float_epoch(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            bra._read_epoch(self._doc('{"epoch": 5.0}'), "revocations.json")
        self.assertIn("epoch is not an integer", str(caught.exception))

    def test_unreadable_file_is_a_build_error(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            bra._read_epoch(self.base / "missing.lock", "missing.lock")
        self.assertIn("missing.lock is unreadable", str(caught.exception))

    def test_dispatch_uses_the_name_not_the_file_extension(self) -> None:
        # A .lock file parsed with a .json name goes through json.loads.
        with self.assertRaises(bra.BuildError) as caught:
            bra._read_epoch(self._lock("epoch: 2\n"), "anything.json")
        self.assertIn("has no readable epoch", str(caught.exception))
        # A .json file parsed with a .lock name goes through the flat YAML scan.
        with self.assertRaises(bra.BuildError) as caught:
            bra._read_epoch(self._doc('{"epoch": 3}'), "anything.lock")
        self.assertIn("has no epoch", str(caught.exception))


# ---------------------------------------------------------------------------
# build(): fail-closed guards
# ---------------------------------------------------------------------------
class BuildGuardTests(_Base):
    def test_head_mismatch_is_rejected(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            self._build(git=mock.Mock(side_effect=self._git_calls(head="x" * 40)))
        message = str(caught.exception)
        self.assertIn(f"--head {_HEAD} is not HEAD", message)
        self.assertIn("disposable worktree", message)

    def test_head_check_happens_before_any_other_git_call(self) -> None:
        git = mock.Mock(side_effect=self._git_calls(head="x" * 40))
        with self.assertRaises(bra.BuildError):
            self._build(git=git)
        self.assertEqual(len(git.call_args_list), 1)
        self.assertEqual(git.call_args_list[0].args[1:], ("rev-parse", "HEAD"))

    def test_merge_base_mismatch_is_rejected(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            self._build(git=mock.Mock(side_effect=self._git_calls(base="y" * 40)))
        message = str(caught.exception)
        self.assertIn(f"--base {_BASE} is not the merge base", message)
        self.assertIn("the verifier will not recompute against", message)

    def test_merge_base_check_runs_second(self) -> None:
        git = mock.Mock(side_effect=self._git_calls(base="y" * 40))
        with self.assertRaises(bra.BuildError):
            self._build(git=git)
        self.assertEqual(len(git.call_args_list), 2)
        self.assertEqual(git.call_args_list[1].args[1:3], ("merge-base", _HEAD))

    def test_missing_base_policy_gets_actionable_message(self) -> None:
        original = bra.RootApprovalError("low-level: policy.json missing")
        with self.assertRaises(bra.RootApprovalError) as caught:
            self._build(load_policy_from_tree=mock.Mock(side_effect=original))
        message = str(caught.exception).replace(os.sep, "/")
        self.assertIn("base-tree policy is missing", message)
        self.assertIn("policies/change-harness.policy.json", message)
        self.assertIn("--base-repo <path to the change-harness checkout>", message)
        self.assertIn("does not create this file", message)
        self.assertNotIn("low-level", message)

    def test_present_base_policy_reraises_original_error(self) -> None:
        policy_file = self.base / "harness" / "policies" / "change-harness.policy.json"
        policy_file.parent.mkdir(parents=True)
        policy_file.write_text("{}", encoding="utf-8")
        original = bra.RootApprovalError("policy is malformed")
        with self.assertRaises(bra.RootApprovalError) as caught:
            self._build(load_policy_from_tree=mock.Mock(side_effect=original))
        self.assertEqual(str(caught.exception), "policy is malformed")

    def test_repo_dir_is_used_when_base_repo_is_none(self) -> None:
        result = self._build(self._args(base_repo=None))
        self.assertEqual(
            result.summary["base_policy"],
            str(self.base.resolve() / bra.POLICY_RELATIVE),
        )
        result.mocks["load_policy_from_tree"].assert_called_once_with(self.base.resolve())

    def test_zero_ttl_is_rejected(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            self._build(self._args(ttl=0))
        self.assertIn("--ttl must be positive", str(caught.exception))

    def test_negative_ttl_is_rejected(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            self._build(self._args(ttl=-1))
        self.assertIn("--ttl must be positive", str(caught.exception))

    def test_ttl_above_ceiling_is_rejected(self) -> None:
        with self.assertRaises(bra.BuildError) as caught:
            self._build(self._args(ttl=259201))
        message = str(caught.exception)
        self.assertIn("exceeds the 72 hour ceiling", message)
        self.assertIn("259200s", message)

    def test_ttl_at_ceiling_is_accepted(self) -> None:
        result = self._build(self._args(ttl=259200))
        self.assertEqual(result.document["expires_at"], "2026-01-05T03:04:05Z")

    def test_git_call_sequence_is_head_base_tree_diff(self) -> None:
        result = self._build()
        commands = [call.args[1] for call in result.mocks["git"].call_args_list]
        self.assertEqual(commands, ["rev-parse", "merge-base", "rev-parse", "diff"])
        tree_call = result.mocks["git"].call_args_list[2]
        self.assertEqual(tree_call.args[2], f"{_HEAD}^{{tree}}")


# ---------------------------------------------------------------------------
# build(): document and summary
# ---------------------------------------------------------------------------
class BuildDocumentTests(_Base):
    def test_document_schema_and_identity_fields(self) -> None:
        doc = self._build().document
        self.assertEqual(doc["schema"], "change-harness/root-approval/v0.1")
        self.assertEqual(doc["repo"], _REPO_NAME)
        self.assertEqual(doc["base_sha"], _BASE)
        self.assertEqual(doc["head_sha"], _HEAD)
        self.assertEqual(doc["result_tree_sha"], _TREE)
        self.assertEqual(doc["root_key_id"], "root-2026-01")

    def test_document_carries_both_digests(self) -> None:
        doc = self._build().document
        self.assertEqual(doc["c0_paths_digest"], _C0_DIGEST)
        self.assertEqual(doc["policy_digest"], _POLICY_DIGEST)

    def test_digest_helpers_receive_policy_classifier_and_paths(self) -> None:
        result = self._build()
        expected_paths = ["root/gates.lock", "scripts/tool.py"]
        result.mocks["c0_paths_digest"].assert_called_once_with(
            {"schema": "policy"}, _classifier, expected_paths
        )
        result.mocks["policy_digest"].assert_called_once_with({"schema": "policy"})

    def test_classifier_is_built_from_loaded_policy(self) -> None:
        result = self._build()
        result.mocks["default_classifier"].assert_called_once_with({"schema": "policy"})

    def test_signature_is_only_an_unsigned_placeholder(self) -> None:
        self.assertEqual(
            self._build().document["signature"],
            {"alg": "cosign-ecdsa-sha2-384", "sig": "UNSIGNED"},
        )

    def test_nonce_is_32_lowercase_hex_characters(self) -> None:
        nonce = self._build().document["nonce"]
        self.assertEqual(len(nonce), 32)
        self.assertEqual(len(bytes.fromhex(nonce)), 16)

    def test_nonce_comes_from_secrets_token_hex_16(self) -> None:
        token_hex = mock.Mock(return_value="b" * 32)
        secrets = SimpleNamespace(token_hex=token_hex)
        result = self._build(secrets=secrets)
        token_hex.assert_called_once_with(16)
        self.assertEqual(result.document["nonce"], "b" * 32)

    def test_approved_at_and_expires_at_are_exactly_ttl_apart(self) -> None:
        doc = self._build().document
        self.assertEqual(doc["approved_at"], "2026-01-02T03:04:05Z")
        self.assertEqual(doc["expires_at"], "2026-01-03T03:04:05Z")

    def test_expires_at_tracks_ttl(self) -> None:
        doc = self._build(self._args(ttl=3600)).document
        self.assertEqual(doc["expires_at"], "2026-01-02T04:04:05Z")

    def test_no_microseconds_leak_into_document(self) -> None:
        doc = self._build().document
        self.assertNotIn(".", doc["approved_at"])
        self.assertNotIn(".", doc["expires_at"])

    def test_equal_epochs_produce_no_note_and_use_gates_epoch(self) -> None:
        self._write_epochs(gates=1, revocations=1)
        result = self._build()
        self.assertEqual(result.err, "")
        self.assertEqual(result.document["epoch"], 1)

    def test_mismatched_epochs_warn_and_bind_revocation_epoch(self) -> None:
        self._write_epochs(gates=1, revocations=0)
        result = self._build()
        self.assertIn("gates.lock epoch (1) != revocations.json epoch (0)", result.err)
        self.assertIn("writing the revocation epoch", result.err)
        self.assertIn("pass --epoch to override", result.err)
        self.assertEqual(result.document["epoch"], 0)

    def test_explicit_epoch_overrides_both_documents(self) -> None:
        self._write_epochs(gates=1, revocations=0)
        result = self._build(self._args(epoch=99))
        self.assertEqual(result.document["epoch"], 99)
        self.assertEqual(result.err, "")

    def test_explicit_epoch_still_reads_both_epoch_files(self) -> None:
        reader = mock.Mock(return_value=4)
        with mock.patch.object(bra, "_read_epoch", reader):
            result = self._build(self._args(epoch=99))
        self.assertEqual(reader.call_count, 2)
        self.assertEqual(
            [call.args[1] for call in reader.call_args_list],
            ["gates.lock", "revocations.json"],
        )
        self.assertEqual(result.document["epoch"], 99)

    def test_summary_reports_base_policy_changed_and_c0_counts(self) -> None:
        summary = self._build().summary
        self.assertEqual(summary["changed_paths"], 2)
        self.assertEqual(summary["c0_paths"], 1)
        self.assertEqual(
            Path(summary["base_policy"]).resolve(),
            (self.base / "harness" / bra.POLICY_RELATIVE).resolve(),
        )

    def test_c0_count_follows_classifier_output(self) -> None:
        result = self._build(
            git=mock.Mock(side_effect=self._git_calls(paths=("root/a", "root/b", "scripts/c")))
        )
        self.assertEqual(result.summary["changed_paths"], 3)
        self.assertEqual(result.summary["c0_paths"], 2)

    def test_zero_changed_paths_still_builds(self) -> None:
        result = self._build(git=mock.Mock(side_effect=self._git_calls(paths=())))
        self.assertEqual(result.summary["changed_paths"], 0)
        self.assertEqual(result.summary["c0_paths"], 0)

    def test_main_ref_is_passed_to_merge_base(self) -> None:
        result = self._build(self._args(main="refs/heads/release"))
        merge_call = result.mocks["git"].call_args_list[1]
        self.assertEqual(merge_call.args[1:], ("merge-base", _HEAD, "refs/heads/release"))

    def test_tree_is_read_from_head_not_from_main(self) -> None:
        result = self._build()
        tree_call = result.mocks["git"].call_args_list[2]
        self.assertEqual(tree_call.args[2], f"{_HEAD}^{{tree}}")
        self.assertNotIn(_MAIN_REF, tree_call.args)


# ---------------------------------------------------------------------------
# main(): CLI contract
# ---------------------------------------------------------------------------
class MainCliTests(_Base):
    def test_wrong_out_name_is_rejected_before_any_build(self) -> None:
        result = self._invoke_main(self._cli_args(out=self.base / "other.json"))
        self.assertEqual(result.rc, 1)
        payload = json.loads(result.err)
        self.assertFalse(payload["ok"])
        self.assertIn("--out must be named 'root-approval.json'", payload["error"])
        self.assertIn("'other.json'", payload["error"])
        self.assertEqual(result.out, "")
        result.mocks["git"].assert_not_called()

    def test_wrong_out_name_does_not_create_a_file(self) -> None:
        target = self.base / "other.json"
        self._invoke_main(self._cli_args(out=target))
        self.assertFalse(target.exists())

    def test_success_returns_zero_and_prints_full_json(self) -> None:
        result = self._invoke_main()
        self.assertEqual(result.rc, 0)
        payload = json.loads(result.out)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["out"], str(self.base / _DOCUMENT_NAME))
        self.assertEqual(payload["head_sha"], _HEAD)
        self.assertEqual(payload["result_tree_sha"], _TREE)
        self.assertEqual(payload["changed_paths"], 2)
        self.assertEqual(payload["c0_paths"], 1)
        self.assertIn("unsigned; sign with `ch root sign", payload["note"])

    def test_success_writes_sorted_indented_json_with_trailing_newline(self) -> None:
        self._invoke_main()
        raw = (self.base / _DOCUMENT_NAME).read_text(encoding="utf-8")
        self.assertTrue(raw.endswith("\n"))
        document = json.loads(raw)
        self.assertEqual(
            raw,
            json.dumps(document, indent=2, sort_keys=True) + "\n",
        )
        self.assertEqual(document["nonce"], "a" * 32)

    def test_written_document_matches_build_output(self) -> None:
        built = self._build().document
        self._invoke_main()
        written = json.loads((self.base / _DOCUMENT_NAME).read_text(encoding="utf-8"))
        self.assertEqual(written, built)

    def test_build_error_is_reported_as_json_on_stderr(self) -> None:
        result = self._invoke_main(git=mock.Mock(side_effect=bra.BuildError("guard tripped")))
        self.assertEqual(result.rc, 1)
        self.assertEqual(json.loads(result.err), {"ok": False, "error": "guard tripped"})
        self.assertEqual(result.out, "")

    def test_os_error_is_reported_as_json_on_stderr(self) -> None:
        result = self._invoke_main(git=mock.Mock(side_effect=OSError("disk gone")))
        self.assertEqual(result.rc, 1)
        self.assertEqual(json.loads(result.err)["error"], "disk gone")

    def test_value_error_is_reported_as_json_on_stderr(self) -> None:
        result = self._invoke_main(git=mock.Mock(side_effect=ValueError("bad ttl")))
        self.assertEqual(result.rc, 1)
        self.assertEqual(json.loads(result.err)["error"], "bad ttl")

    def test_failed_build_leaves_no_output_file(self) -> None:
        self._invoke_main(git=mock.Mock(side_effect=bra.BuildError("nope")))
        self.assertFalse((self.base / _DOCUMENT_NAME).exists())

    def test_missing_required_argument_exits_two(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            bra.main([])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("--repo", err.getvalue())

    def test_help_exits_zero_and_documents_base_repo(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as caught:
            bra.main(["--help"])
        self.assertEqual(caught.exception.code, 0)
        help_text = out.getvalue()
        self.assertIn("policies/change-harness.policy.json", help_text)
        self.assertIn("--base-repo", help_text)
        self.assertIn("--epoch", help_text)
        self.assertIn("max 259200", help_text)

    def test_default_ttl_is_86400(self) -> None:
        argv = self._cli_args()
        index = argv.index("--ttl")
        del argv[index : index + 2]
        result = self._invoke_main(argv)
        self.assertEqual(result.rc, 0)
        document = json.loads((self.base / _DOCUMENT_NAME).read_text(encoding="utf-8"))
        self.assertEqual(document["expires_at"], "2026-01-03T03:04:05Z")

    def test_epoch_cli_option_overrides_files(self) -> None:
        result = self._invoke_main(self._cli_args("--epoch", "77"))
        self.assertEqual(result.rc, 0)
        document = json.loads((self.base / _DOCUMENT_NAME).read_text(encoding="utf-8"))
        self.assertEqual(document["epoch"], 77)

    def test_ttl_cli_option_changes_expiry(self) -> None:
        argv = self._cli_args()
        argv[argv.index("--ttl") + 1] = "7200"
        result = self._invoke_main(argv)
        self.assertEqual(result.rc, 0)
        document = json.loads((self.base / _DOCUMENT_NAME).read_text(encoding="utf-8"))
        self.assertEqual(document["expires_at"], "2026-01-02T05:04:05Z")

    def test_key_id_cli_option_is_bound(self) -> None:
        argv = self._cli_args()
        argv[argv.index("--key-id") + 1] = "root-2027-07"
        result = self._invoke_main(argv)
        self.assertEqual(result.rc, 0)
        document = json.loads((self.base / _DOCUMENT_NAME).read_text(encoding="utf-8"))
        self.assertEqual(document["root_key_id"], "root-2027-07")

    def test_no_signature_tool_is_invoked(self) -> None:
        # Cosign/private-key handling is explicitly out of scope for the
        # builder; pin that the module exposes no signing helper.
        self.assertFalse(hasattr(bra, "cosign"))
        self.assertFalse(hasattr(bra, "sign"))


if __name__ == "__main__":
    unittest.main()
