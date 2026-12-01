"""The tiers a draft assigns must not depend on where the command was started.

A module checked out on its own and the same module checked out as a linked
worktree inside a larger repository are the same module. ``ch root policy``
reads a directory listing, so if it read the *starting point* rather than the
module, the two runs would disagree and the adopter's tiers would quietly
depend on the shell's ``cd``.

The linked worktree has its own ``.git``, so it already reads as a complete
repository; the case that used to be wrong is a subdirectory *of a module*,
which is what these tests exercise.

Written against ``unittest`` on purpose: CI runs ``python -m unittest discover``
and does not install pytest, so a pytest-only module here is a module that never
runs in the gate that is supposed to protect ``main``.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from change_harness import repo_root
from change_harness.cli import main

MODULE_SUBDIRS = ("deploy", "docs", "src", "scripts", "backend")
TIER_KEYS = ("c0", "r3", "r2", "r1", "r0", "default_risk", "risk_ceiling")


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        check=True,
        capture_output=True,
        text=True,
    )


def _module_tree(root: Path) -> None:
    # Every directory gets a file: git stores no empty directories, so a bare
    # mkdir would vanish on clone and the draft would describe a different tree.
    for name in MODULE_SUBDIRS:
        (root / name).mkdir(parents=True, exist_ok=True)
        (root / name / "index.txt").write_text(name + "\n", encoding="utf-8")
    (root / "src" / "app").mkdir(parents=True, exist_ok=True)
    (root / "src" / "app" / "main.py").write_text("print(1)\n", encoding="utf-8")
    (root / "README.md").write_text("# module\n", encoding="utf-8")


def _document(text: str) -> dict:
    return json.loads(text[text.index("{") :])


class _Chdir:
    """``monkeypatch.chdir`` without requiring pytest."""

    def __init__(self, path: Path) -> None:
        self._path = str(path)
        self._previous: str | None = None

    def __enter__(self) -> "_Chdir":
        self._previous = os.getcwd()
        os.chdir(self._path)
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._previous is not None:
            os.chdir(self._previous)


def _run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = main(argv)
    return rc, out.getvalue(), err.getvalue()


def _draft_from(start: Path) -> dict:
    with _Chdir(start):
        rc, out, err = _run(["root", "policy"])
    assert rc == 0, err
    return _document(out)


@unittest.skipIf(shutil.which("git") is None, "git is required to build the checkouts")
class RepoRootWorktreeTests(unittest.TestCase):
    """``ch root policy`` reads the module, not the directory it was started in."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_path = Path(self._tmp.name)
        self.standalone, self.nested, self.host = self._build_checkouts()

    def _build_checkouts(self) -> tuple[Path, Path, Path]:
        tmp_path = self.tmp_path
        home = tmp_path / "home"
        home.mkdir()
        _git("init", "-q", cwd=home)
        _git("config", "user.email", "t@example.invalid", cwd=home)
        _git("config", "user.name", "t", cwd=home)
        _module_tree(home)
        _git("add", ".", cwd=home)
        _git("commit", "-qm", "module", cwd=home)

        standalone = tmp_path / "standalone"
        _git("clone", "-q", str(home), str(standalone), cwd=tmp_path)
        _git("config", "user.email", "t@example.invalid", cwd=standalone)
        _git("config", "user.name", "t", cwd=standalone)

        host = tmp_path / "host"
        host.mkdir()
        # The host is deliberately *not* the module: only the linked worktree
        # below carries the module tree, so anything read from the host is a
        # different tree and cannot pass the tiers off as the module's.
        _git("init", "-q", cwd=host)
        _git("config", "user.email", "t@example.invalid", cwd=host)
        _git("config", "user.name", "t", cwd=host)
        (host / "README.md").write_text("# host\n", encoding="utf-8")
        (host / "modules").mkdir()
        (host / "modules" / "keep.txt").write_text("x\n", encoding="utf-8")
        _git("add", ".", cwd=host)
        _git("commit", "-qm", "host", cwd=host)

        # An ordinary worktree of the host, then the module tree laid over it:
        # git needs a branch name, and the module's files are copied afterwards.
        nested = host / "modules" / "payments"
        _git("worktree", "add", "-q", str(nested), "-b", "payments", cwd=host)
        for child in list(nested.iterdir()):
            if child.name == ".git":
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
        for child in home.iterdir():
            if child.name == ".git":
                continue
            target = nested / child.name
            if child.is_dir():
                shutil.copytree(child, target)
            else:
                shutil.copy2(child, target)
        return standalone, nested, host

    def test_draft_from_a_subdirectory_matches_the_root(self) -> None:
        """``cd src && ch root policy`` == ``cd . && ch root policy``."""
        for repo in (self.standalone, self.nested):
            at_root = _draft_from(repo)
            in_sub = _draft_from(repo / "src")
            self.assertEqual(
                {k: in_sub[k] for k in TIER_KEYS},
                {k: at_root[k] for k in TIER_KEYS},
                f"{repo}: a subdirectory draft changed the tiers",
            )
            self.assertEqual(in_sub["profile"], at_root["profile"])
            self.assertIn("docs/**", at_root["r0"])
            self.assertEqual(at_root["r3"], ["deploy/**"])

    def test_linked_worktree_tiers_match_the_same_module_checked_out_alone(
        self,
    ) -> None:
        from_own = _draft_from(self.standalone / "src")
        from_nested = _draft_from(self.nested / "src")
        # ``profile`` is the checkout's own directory name and may differ; the
        # classification must not.
        self.assertEqual(
            {k: from_nested[k] for k in TIER_KEYS},
            {k: from_own[k] for k in TIER_KEYS},
            "the same module drafted different tiers as a linked worktree",
        )

    def test_linked_worktree_module_is_found_from_outside_the_module(self) -> None:
        """A command started at the host still drafts the module, not the host."""
        at_host = _draft_from(self.host)
        # The host's directory is called `host`, the module `payments`; a draft
        # that names the host was built from the host's listing, not the module's.
        self.assertEqual(at_host["profile"], "payments")
        self.assertEqual(at_host["r3"], ["deploy/**"])
        self.assertIn("docs/**", at_host["r0"])

    def test_picking_the_module_is_announced(self) -> None:
        """Choosing the tree for the adopter must say so, not happen silently."""
        with _Chdir(self.host):
            rc, out, err = _run(["root", "policy"])
        self.assertEqual(rc, 0, err)
        self.assertIn("tiers read from:", err)
        self.assertIn("payments", err)
        self.assertIn('"profile": "payments"', out)

    def test_json_reports_the_tiers_root(self) -> None:
        with _Chdir(self.host):
            rc, out, err = _run(["root", "policy", "--json"])
        self.assertEqual(rc, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["tiers_root"].endswith("payments"))
        self.assertEqual(payload["policy"]["profile"], "payments")


@unittest.skipIf(shutil.which("git") is None, "git is required")
class UnrecognisedLayoutTests(unittest.TestCase):
    def test_two_modules_is_a_choice_the_command_refuses_to_make(self) -> None:
        """Two candidates is ambiguous, so the host's own listing stands.

        Reaching a module from the host is only allowed when it is the *only*
        candidate. If two modules sit under container directories, picking one
        would silently decide the adopter's tiers from a coin flip.
        """
        with tempfile.TemporaryDirectory() as tmp:
            host = Path(tmp) / "host"
            host.mkdir()
            _git("init", "-q", cwd=host)
            _git("config", "user.email", "t@example.invalid", cwd=host)
            _git("config", "user.name", "t", cwd=host)
            (host / "README.md").write_text("# host\n", encoding="utf-8")
            for name in ("payments", "ledger"):
                module = host / "modules" / name
                module.mkdir(parents=True)
                _module_tree(module)
            _git("add", ".", cwd=host)
            _git("commit", "-qm", "host", cwd=host)
            self.assertIsNone(repo_root.sole_nested_module(host.resolve()))
            draft = _draft_from(host)
            self.assertEqual(draft["profile"], "host")
            self.assertEqual(draft["r3"], [])

    def test_unrecognised_layout_is_not_guessed(self) -> None:
        """Without a container directory the host's own listing is what is used."""
        with tempfile.TemporaryDirectory() as tmp:
            host = Path(tmp) / "elsewhere"
            host.mkdir()
            (host / "thing").mkdir()
            (host / "thing" / "keep.txt").write_text("x\n", encoding="utf-8")
            _git("init", "-q", cwd=host)
            _git("config", "user.email", "t@example.invalid", cwd=host)
            _git("config", "user.name", "t", cwd=host)
            _git("add", ".", cwd=host)
            _git("commit", "-qm", "x", cwd=host)
            draft = _draft_from(host)
            self.assertEqual(draft["profile"], "elsewhere")
            self.assertEqual(draft["r3"], [])


class NoGitTests(unittest.TestCase):
    def test_nested_module_without_toplevel_is_its_own(self) -> None:
        """No git, no second opinion: the flag scope stays the draft scope."""
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "plain"
            _module_tree(plain)
            self.assertEqual(repo_root.drafter_scope(plain), (plain.resolve(), None))


if __name__ == "__main__":
    unittest.main()
