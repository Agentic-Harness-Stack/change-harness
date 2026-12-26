"""Characterization of the lightweight consumer-tree path in build_root_approval.

A lightweight consumer tree (e.g. LegacyPilot) carries neither ``root/gates.lock``
nor ``root/revocations.json``; its epoch lives in the lightweight policy and
its effective classifier is an overlay that extends the base policy. The
builder must therefore accept ``--policy`` plus an explicit ``--epoch`` and
omit the two anchor files, while keeping the full-tree path unchanged.

The script is loaded with importlib under a private name; every external port
(git, the root_approval helpers, secrets, datetime) is patched and filesystem
I/O is confined to a TemporaryDirectory. No network, no repository writes.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import argparse
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

_REPO = repo_root()
_SCRIPT = _REPO / "scripts" / "build_root_approval.py"

_SPEC = importlib.util.spec_from_file_location("_ch_build_root_approval_lightweight", _SCRIPT)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError(f"cannot load {_SCRIPT}")
bra = importlib.util.module_from_spec(_SPEC)
with mock.patch.object(sys, "path", list(sys.path)):
    _SPEC.loader.exec_module(bra)

_HEAD = "h" * 40
_BASE = "b" * 40
_TREE = "t" * 40
_REPO_NAME = "Agentic-Harness-Stack/LegacyPilot"
_MAIN_REF = "origin/main"
_DOCUMENT_NAME = "root-approval.json"
_POLICY_DIGEST = "sha256:" + "p" * 64
_C0_DIGEST = "sha256:" + "c" * 64
_FROZEN = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


class _FrozenDatetime:
    @staticmethod
    def now(tz: object = None) -> datetime:
        return _FROZEN


def _classifier(path: str) -> str:
    return "C0" if path.startswith(".kilo/") else "R2"


class LightweightBuildTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.overlay = self.base / "risk-policy.overlay.json"
        self.overlay.write_text(
            json.dumps({"schema": "policy/v0.1", "extends": "change-harness"}),
            encoding="utf-8",
        )

    def _args(self, **overrides: object) -> argparse.Namespace:
        args = argparse.Namespace(
            repo=_REPO_NAME,
            base=_BASE,
            head=_HEAD,
            repo_dir=self.base,
            base_repo=None,
            main=_MAIN_REF,
            policy=self.overlay,
            base_policy=None,
            base_harness_ref="a" * 40,
            gates=None,
            revocations=None,
            key_id="zeren-root-2026-11",
            epoch=1,
            ttl=86400,
            out=self.base / _DOCUMENT_NAME,
        )
        for name, value in overrides.items():
            setattr(args, name, value)
        return args

    def _git_calls(self):
        def fake(repo: Path, *args: str) -> str:
            if args[:1] == ("rev-parse",):
                target = args[1]
                if target == "HEAD":
                    return _HEAD
                if target.endswith("^{tree}"):
                    return _TREE
            elif args[:1] == ("merge-base",):
                return _BASE
            elif args[:1] == ("diff",):
                return "".join(p + "\0" for p in (".kilo/claims/x.yaml", "tools/attempt.py"))
            elif args[:1] == ("show",):
                spec = args[1]
                if spec == f"{_BASE}:risk-policy.overlay.json":
                    return self.overlay.read_text(encoding="utf-8")
                if ":policies/" in spec and spec.endswith(".json"):
                    return "{}"
                raise bra.BuildError("base blob unavailable")
            raise RuntimeError(f"unexpected git call: {args}")

        return fake

    @contextlib.contextmanager
    def _patched(self, **overrides: object):
        patches: dict = {
            "git": mock.Mock(side_effect=self._git_calls()),
            "load_policy_from_path": mock.Mock(return_value={"schema": "policy"}),
            "load_policy_from_tree": mock.Mock(return_value={"schema": "policy"}),
            "default_classifier": mock.Mock(return_value=_classifier),
            "c0_paths_digest": mock.Mock(return_value=_C0_DIGEST),
            "policy_digest": mock.Mock(return_value=_POLICY_DIGEST),
            "secrets": SimpleNamespace(token_hex=lambda n: "a" * (n * 2)),
            "datetime": _FrozenDatetime,
        }
        patches.update(overrides)
        with contextlib.ExitStack() as stack:
            mocks = {}
            for name, value in patches.items():
                mocks[name] = stack.enter_context(mock.patch.object(bra, name, value))
            yield mocks

    def _build(self, **overrides: object):
        out_buf, err_buf = io.StringIO(), io.StringIO()
        with self._patched(**overrides) as mocks:
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                document, summary = bra.build(self._args(**overrides.pop("args", {})))
        return SimpleNamespace(document=document, summary=summary, err=err_buf.getvalue(), mocks=mocks)

    def test_lightweight_build_binds_explicit_epoch_and_overlay(self) -> None:
        result = self._build()
        self.assertEqual(result.document["epoch"], 1)
        self.assertEqual(result.document["policy_digest"], _POLICY_DIGEST)
        self.assertEqual(result.document["c0_paths_digest"], _C0_DIGEST)
        self.assertEqual(result.document["head_sha"], _HEAD)
        self.assertEqual(result.document["result_tree_sha"], _TREE)
        # The overlay is loaded via the path helper; the base-tree loader must
        # never run for a tree that does not carry a base policy.
        self.assertTrue(result.mocks["load_policy_from_path"].called)
        self.assertEqual(
            result.mocks["load_policy_from_path"].call_args.args[0].name,
            self.overlay.name,
        )
        result.mocks["load_policy_from_tree"].assert_not_called()
        self.assertEqual(result.summary["base_policy"], str(self.overlay.resolve()))
        self.assertEqual(result.summary["base_policy_path"], self.overlay.name)

    def test_half_specified_gates_only_is_rejected(self) -> None:
        with self._patched():
            with self.assertRaises(bra.BuildError) as ctx:
                bra.build(self._args(gates=self.base / "gates.lock"))
        self.assertIn("supplied together", str(ctx.exception))

    def test_half_specified_revocations_only_is_rejected(self) -> None:
        with self._patched():
            with self.assertRaises(bra.BuildError) as ctx:
                bra.build(self._args(revocations=self.base / "revocations.json"))
        self.assertIn("supplied together", str(ctx.exception))

    def test_lightweight_without_epoch_is_rejected(self) -> None:
        with self._patched():
            with self.assertRaises(bra.BuildError) as ctx:
                bra.build(self._args(epoch=None))
        self.assertIn("pass --epoch", str(ctx.exception))

    def test_cli_writes_document_for_lightweight_tree(self) -> None:
        argv = [
            "--repo", _REPO_NAME,
            "--base", _BASE,
            "--head", _HEAD,
            "--repo-dir", str(self.base),
            "--main", _MAIN_REF,
            "--policy", str(self.overlay),
            "--base-harness-ref", "a" * 40,
            "--key-id", "zeren-root-2026-11",
            "--epoch", "1",
            "--out", str(self.base / _DOCUMENT_NAME),
        ]
        out_buf, err_buf = io.StringIO(), io.StringIO()
        with self._patched():
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                rc = bra.main(argv)
        self.assertEqual(rc, 0)
        payload = json.loads(out_buf.getvalue())
        self.assertTrue(payload["ok"])
        written = json.loads((self.base / _DOCUMENT_NAME).read_text(encoding="utf-8"))
        self.assertEqual(written["epoch"], 1)
        self.assertEqual(written["root_key_id"], "zeren-root-2026-11")


if __name__ == "__main__":
    unittest.main()
