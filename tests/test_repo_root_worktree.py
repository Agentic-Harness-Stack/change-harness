"""The tiers a draft assigns must not depend on where the command was started.

A module checked out on its own and the same module checked out as a linked
worktree inside a larger repository are the same module. ``ch root policy``
reads a directory listing, so if it read the *starting point* rather than the
module, the two runs would disagree and the adopter's tiers would quietly
depend on the shell's ``cd``.

The linked worktree has its own ``.git``, so it already reads as a complete
repository; the case that used to be wrong is a subdirectory *of a module*,
which is what these tests exercise.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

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


def _draft_from(monkeypatch, capsys, start: Path) -> dict:
    monkeypatch.chdir(start)
    rc = main(["root", "policy"])
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    return _document(captured.out)


@pytest.fixture()
def checkouts(tmp_path: Path):
    """A module on its own, and the same module as a linked worktree."""
    if shutil.which("git") is None:
        pytest.skip("git is required to build the two checkouts")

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
    # The host is deliberately *not* the module: only the linked worktree below
    # carries the module tree, so anything read from the host is a different
    # tree and cannot pass the tiers off as the module's.
    _git("init", "-q", cwd=host)
    _git("config", "user.email", "t@example.invalid", cwd=host)
    _git("config", "user.name", "t", cwd=host)
    (host / "README.md").write_text("# host\n", encoding="utf-8")
    (host / "modules").mkdir()
    (host / "modules" / "keep.txt").write_text("x\n", encoding="utf-8")
    _git("add", ".", cwd=host)
    _git("commit", "-qm", "host", cwd=host)

    # An ordinary worktree of the host, then the module tree laid over it: git
    # needs a branch name, and the module's files are copied in afterwards.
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


def test_draft_from_a_subdirectory_matches_the_root(
    checkouts, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``cd src && ch root policy`` == ``cd . && ch root policy``."""
    standalone, nested, _ = checkouts
    for repo in (standalone, nested):
        at_root = _draft_from(monkeypatch, capsys, repo)
        in_sub = _draft_from(monkeypatch, capsys, repo / "src")
        assert {k: in_sub[k] for k in TIER_KEYS} == {
            k: at_root[k] for k in TIER_KEYS
        }, f"{repo}: a subdirectory draft changed the tiers"
        assert in_sub["profile"] == at_root["profile"]
        assert "docs/**" in at_root["r0"]
        assert at_root["r3"] == ["deploy/**"]


def test_linked_worktree_tiers_match_the_same_module_checked_out_alone(
    checkouts, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    standalone, nested, _ = checkouts
    from_own = _draft_from(monkeypatch, capsys, standalone / "src")
    from_nested = _draft_from(monkeypatch, capsys, nested / "src")
    # ``profile`` is the checkout's own directory name and may differ; the
    # classification must not.
    assert {k: from_nested[k] for k in TIER_KEYS} == {
        k: from_own[k] for k in TIER_KEYS
    }, "the same module drafted different tiers as a linked worktree"


def test_linked_worktree_module_is_found_from_outside_the_module(
    checkouts, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A command started at the host still drafts the module, not the host."""
    standalone, nested, host = checkouts
    at_host = _draft_from(monkeypatch, capsys, host)
    # The host's directory is called `host`, the module `payments`; a draft that
    # names the host was built from the host's listing instead of the module's.
    assert at_host["profile"] == "payments", at_host["profile"]
    assert at_host["r3"] == ["deploy/**"]
    assert "docs/**" in at_host["r0"]


def test_unrecognised_layout_is_not_guessed(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a container directory the host's own listing is what is used."""
    if shutil.which("git") is None:
        pytest.skip("git is required")
    host = tmp_path / "elsewhere"
    host.mkdir()
    (host / "thing").mkdir()
    (host / "thing" / "keep.txt").write_text("x\n", encoding="utf-8")
    _git("init", "-q", cwd=host)
    _git("config", "user.email", "t@example.invalid", cwd=host)
    _git("config", "user.name", "t", cwd=host)
    _git("add", ".", cwd=host)
    _git("commit", "-qm", "x", cwd=host)
    draft = _draft_from(monkeypatch, capsys, host)
    assert draft["profile"] == "elsewhere"
    assert draft["r3"] == []


def test_picking_the_module_is_announced(
    checkouts, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Choosing the tree for the adopter must say so, not happen silently."""
    standalone, nested, host = checkouts
    monkeypatch.chdir(host)
    rc = main(["root", "policy"])
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    assert "tiers read from:" in captured.err
    assert "payments" in captured.err
    assert '"profile": "payments"' in captured.out


def test_json_reports_the_tiers_root(
    checkouts, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    standalone, nested, host = checkouts
    monkeypatch.chdir(host)
    rc = main(["root", "policy", "--json"])
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    payload = json.loads(captured.out)
    assert payload["tiers_root"].endswith("payments")
    assert payload["policy"]["profile"] == "payments"


def test_nested_module_without_toplevel_is_its_own(tmp_path: Path) -> None:
    """No git, no second opinion: the flag scope stays the draft scope."""
    plain = tmp_path / "plain"
    _module_tree(plain)
    assert repo_root.drafter_scope(plain) == (plain.resolve(), None)
