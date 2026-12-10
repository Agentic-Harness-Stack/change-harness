"""The merge-base baseline must pin ``base_sha`` to ``(base_input, head)``.

Background (review on #355, blocker 2). ``scripts/subject_evidence.py
--baseline merge-base`` writes both ``base_input_sha`` (what the caller asked
for) and ``base_sha`` (the commit the diff was actually taken against). The
consuming jobs in ``.github/workflows/verdict.yml`` and
``.github/workflows/change-harness-enforce.yml`` used to check only that
``base_sha`` is non-empty, so nothing tied it to ``(base_input_sha, head_sha)``.

That gap is exploitable: a forged ``base_sha`` pointing at some other ancestor
of the head makes ``files`` and ``patch_digest`` describe a smaller diff, and
the only remaining cross-check is ``len(files) == API changed_files``. Two
commits that happen to change the same number of files get past it.

The workflows must therefore assert, with git itself:

  * ``git merge-base <base_input_sha> <head_sha> == base_sha``
  * ``git merge-base --is-ancestor <base_sha> <head_sha>``

These tests run those exact git commands (no shell, no ``jq``) against the
evidence the script produced, and require the forged case to be rejected.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "scripts" / "subject_evidence.py"
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from subject_evidence import build_subject_evidence  # noqa: E402


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-c", "core.autocrlf=false", "-C", str(root), *args],
        check=check,
        capture_output=True,
    )


def write_and_commit(root: Path, message: str, files: dict[str, str]) -> str:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD").stdout.decode().strip()


def identity_repo(root: Path) -> None:
    git(root, "init", "-q")
    git(root, "config", "user.name", "Subject Binding Test")
    git(root, "config", "user.email", "subject-binding@example.test")
    git(root, "config", "commit.gpgsign", "false")
    git(root, "symbolic-ref", "HEAD", "refs/heads/main")


def stale_base_repo(root: Path) -> dict[str, str]:
    """Same shape as the #355 fixture: ``base`` is a sibling of ``head``.

      ``root``  -- common ancestor
      ``base``  -- another PR already merged into main (#341, 3 files)
      ``head``  -- the audited PR (#342), branched from ``root``, 1 file
    """

    identity_repo(root)
    root_commit = write_and_commit(root, "common ancestor", {"src/base.py": "base\n"})
    git(root, "checkout", "-q", "-b", "feature", root_commit)
    head = write_and_commit(root, "PR change", {"src/pr.py": "pr\n"})
    git(root, "checkout", "-q", "main")
    base = write_and_commit(
        root,
        "another PR merged into main after this PR opened",
        {"src/other1.py": "1\n", "src/other2.py": "2\n", "src/other3.py": "3\n"},
    )
    return {"root": root_commit, "base": base, "head": head}


def run_cli(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def merge_base(root: Path, left: str, right: str) -> str:
    return git(root, "merge-base", left, right).stdout.decode().strip()


def is_ancestor(root: Path, ancestor: str, descendant: str) -> bool:
    result = git(root, "merge-base", "--is-ancestor", ancestor, descendant, check=False)
    return result.returncode == 0


def consume(root: Path, evidence: dict, pr_head: str) -> None:
    """Apply the consuming-job assertions to one evidence payload.

    Ported verbatim from the ``Resolve PR authorization`` steps of
    verdict.yml / change-harness-enforce.yml so a regression in the evidence
    contract fails here rather than in a merge run.
    """

    subject_base = evidence.get("base_sha") or ""
    subject_base_input = evidence.get("base_input_sha") or ""
    if not subject_base:
        raise AssertionError("subject evidence baseline commit is missing")
    expected = merge_base(root, subject_base_input, pr_head)
    if expected != subject_base:
        raise AssertionError(
            "subject evidence base_sha is not merge-base(base, head): "
            f"{subject_base} vs {expected}"
        )
    if not is_ancestor(root, subject_base, pr_head):
        raise AssertionError(
            "subject evidence base_sha is not an ancestor of the PR head"
        )


class BaseShaBindingTests(unittest.TestCase):
    """``base_sha`` must be provably derived from ``(base_input_sha, head_sha)``."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root_dir = Path(self._tmp.name)
        self.shas = stale_base_repo(self.root_dir)
        self.base = self.shas["base"]
        self.head = self.shas["head"]

    def _evidence(self, base: str | None = None) -> dict:
        return build_subject_evidence(
            self.root_dir, base or self.base, self.head, baseline="merge-base"
        )

    def test_genuine_evidence_satisfies_the_binding(self) -> None:
        evidence = self._evidence()
        # The fixture's shape: base is a sibling of head, so the merge-base is
        # the common ancestor and is NOT the input base.
        self.assertNotEqual(evidence["base_sha"], evidence["base_input_sha"])
        consume(self.root_dir, evidence, self.head)

        # And it holds under ``given`` too: there base_sha == base_input_sha,
        # which is the merge-base only because the caller passed it explicitly.
        given = self._evidence(base=self.shas["root"])
        self.assertEqual(given["base_sha"], self.shas["root"])
        consume(self.root_dir, given, self.head)

    def test_forged_base_sha_with_the_same_file_count_is_rejected(self) -> None:
        """The attack: repoint base_sha at another commit with an equal count.

        Two independent reasons the forgery is rejected, and this case pins the
        second one:

        * ``files``/``patch_digest`` are still the genuine ones, computed from
          ``(base, head)``; they are not recomputed against the forged commit.
          So ``len(files)`` happens to stay 1 here — but that is a property of
          this payload, not something the test arranged.
        * the ``merge-base(base_input_sha, head_sha) == base_sha`` binding,
          which is the only check a *self-consistent* forgery (one that also
          rewrites ``files`` and ``patch_digest``) cannot satisfy, because it
          would still be missing a key that lets it predict the merge-base.
        """

        genuine = self._evidence()
        self.assertEqual(genuine["base_sha"], self.shas["root"])
        self.assertEqual(len(genuine["files"]), 1)

        # A *real ancestor* of the head, closer to it than the merge-base.
        # The forged payload keeps the genuine ``files`` (1 entry), so the count
        # cross-check sees nothing wrong; only the binding rejects it.
        git(self.root_dir, "checkout", "-q", self.head)
        ancestor = write_and_commit(
            self.root_dir, "one more file before the pr", {"src/earlier.py": "e\n"}
        )
        head2 = write_and_commit(
            self.root_dir, "pr change on top", {"src/pr2.py": "p\n"}
        )
        git(self.root_dir, "checkout", "-q", "main")

        evidence = self._evidence()
        forged = dict(evidence)
        forged["base_sha"] = ancestor
        # ``files`` was not recomputed against ``ancestor``; the count check
        # still passes, which is exactly why the binding has to exist.
        self.assertEqual(forged["files"], evidence["files"])
        self.assertEqual(len(forged["files"]), 1)  # count check passes
        self.assertTrue(
            is_ancestor(self.root_dir, ancestor, head2),
            "the forged base must still be a legitimate ancestor for the attack to look plausible",
        )

        with self.assertRaises(AssertionError) as caught:
            consume(self.root_dir, forged, head2)
        self.assertIn("is not merge-base(base, head)", str(caught.exception))
        self.assertNotEqual(head2, self.head)

    def test_forged_base_sha_outside_the_head_history_is_rejected(self) -> None:
        """A base_sha that is not an ancestor at all must also fail closed."""

        git(self.root_dir, "checkout", "-q", "--orphan", "island")
        island = write_and_commit(self.root_dir, "island root", {"docs/island.txt": "i\n"})

        forged = self._evidence()
        forged["base_sha"] = island

        with self.assertRaises(AssertionError) as caught:
            consume(self.root_dir, forged, self.head)
        message = str(caught.exception)
        # Either assertion may fire first; both are fail-closed.
        self.assertTrue(
            "is not merge-base(base, head)" in message
            or "is not an ancestor of the PR head" in message,
            message,
        )
        self.assertFalse(is_ancestor(self.root_dir, island, self.head))

    def test_cli_output_is_accepted_when_unmodified(self) -> None:
        """The end-to-end path the workflows run must satisfy the binding."""

        out = self.root_dir / "subject.json"
        result = run_cli(
            "--repo",
            str(self.root_dir),
            "--base",
            self.base,
            "--head",
            self.head,
            "--baseline",
            "merge-base",
            "--out",
            str(out),
            cwd=self.root_dir,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        evidence = json.loads(out.read_text(encoding="utf-8"))
        consume(self.root_dir, evidence, self.head)

    def test_forged_cli_payload_is_rejected_by_the_consumer(self) -> None:
        """Same forgery, applied to the on-disk artifact the jobs download."""

        out = self.root_dir / "subject.json"
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--repo",
                str(self.root_dir),
                "--base",
                self.base,
                "--head",
                self.head,
                "--baseline",
                "merge-base",
                "--out",
                str(out),
            ],
            cwd=self.root_dir,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        evidence = json.loads(out.read_text(encoding="utf-8"))
        evidence["base_sha"] = self.base
        out.write_text(json.dumps(evidence), encoding="utf-8")

        tampered = json.loads(out.read_text(encoding="utf-8"))
        with self.assertRaises(AssertionError):
            consume(self.root_dir, tampered, self.head)


if __name__ == "__main__":
    unittest.main()
