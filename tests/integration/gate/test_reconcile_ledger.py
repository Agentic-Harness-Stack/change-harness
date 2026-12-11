from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
SCRIPT = REPO / "scripts" / "reconcile_ledger.py"
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))

import reconcile_ledger  # noqa: E402


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _line(text: str, payload: dict) -> str:
    event = {
        "schema": "change-harness/ledger-event/v0.1",
        "seq": len(text.splitlines()) + 1,
        "prev": "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }
    event.update(payload)
    return json.dumps(event) + "\n"


def ledger_pair(
    sha: str, pr: int, permit_id: str | None = None, *, prefix: str = ""
) -> str:
    permit_id = permit_id or f"permit-{pr}"
    text = prefix + _line(
        prefix,
        {
            "type": "CONSUMED",
            "repo": "owner/repo",
            "pr": pr,
            "permit_id": permit_id,
            "at": "2026-11-25T00:00:00Z",
        },
    )
    text += _line(
        text,
        {
            "type": "MERGED",
            "repo": "owner/repo",
            "pr": pr,
            "permit_id": permit_id,
            "merge_commit_sha": sha,
            "result_tree_sha": "0" * 40,
            "consumed_seq": len(prefix.splitlines()) + 1,
            "at": "2026-11-25T00:00:00Z",
        },
    )
    return text


class ReconcileLedgerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name) / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "tests@example.invalid")
        git(self.repo, "config", "user.name", "Ledger Tests")
        self.merges: dict[str, str] = {}
        for pr in (1, 2, 3):
            (self.repo / f"file{pr}.txt").write_text("x\n", encoding="utf-8")
            git(self.repo, "add", ".")
            git(self.repo, "commit", "-q", "-m", f"feat: change {pr} (#{pr})")
            self.merges[f"#{pr}"] = git(self.repo, "rev-parse", "HEAD")
        (self.repo / "plain.txt").write_text("x\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "chore: direct commit")
        self.events = Path(self._tmp.name) / "events.jsonl"

    def write_events(self, recorded: tuple[str, ...]) -> None:
        text = ""
        for pr in recorded:
            text = ledger_pair(
                self.merges[pr], int(pr.lstrip("#")), prefix=text
            )
        self.events.write_text(text, encoding="utf-8")

    def test_counts_recorded_and_unrecorded_squash_merges(self) -> None:
        self.write_events(("#1",))
        report = reconcile_ledger.reconcile(
            repo=self.repo,
            branch="main",
            events_text=self.events.read_text(encoding="utf-8"),
        )
        self.assertEqual(report["squash_merges"], 3)
        self.assertEqual(report["recorded"], 1)
        self.assertEqual(report["unrecorded"], 2)
        self.assertEqual(report["gate_authorized_ratio"], 0.3333)

    def test_plain_commits_are_not_counted(self) -> None:
        self.write_events(("#1", "#2", "#3"))
        report = reconcile_ledger.reconcile(
            repo=self.repo,
            branch="main",
            events_text=self.events.read_text(encoding="utf-8"),
        )
        self.assertEqual(report["squash_merges"], 3)
        self.assertEqual(report["unrecorded"], 0)

    def test_bypass_records_are_not_counted_as_gate_authority(self) -> None:
        self.write_events(())
        self.events.write_text(
            ledger_pair(self.merges["#1"], 1, "root-bypass-1-aaaaaaaaaaaa"),
            encoding="utf-8",
        )
        report = reconcile_ledger.reconcile(
            repo=self.repo,
            branch="main",
            events_text=self.events.read_text(encoding="utf-8"),
        )
        self.assertEqual(report["recorded"], 1)
        self.assertEqual(report["gate_authorized"], 0)
        self.assertEqual(report["bypass_recorded"], 1)
        self.assertEqual(report["gate_authorized_ratio"], 0.0)
        self.assertEqual(report["bypass_ratio"], 0.3333)

    def test_missing_anchor_field_does_not_crash(self) -> None:
        self.events.write_text(
            _line(
                "",
                {
                    "type": "CONSUMED",
                    "permit_id": "permit-1",
                },
            ),
            encoding="utf-8",
        )
        report = reconcile_ledger.reconcile(
            repo=self.repo,
            branch="main",
            events_text=self.events.read_text(encoding="utf-8"),
        )
        self.assertEqual(report["recorded"], 0)
        self.assertEqual(report["unrecorded"], 3)

    def test_a_ledger_that_fails_its_chain_is_not_counted(self) -> None:
        self.write_events(("#1",))
        broken = self.events.read_text(encoding="utf-8").replace(
            '"type": "MERGED"', '"type": "BROKEN"'
        )
        self.events.write_text(broken, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "does not validate"):
            reconcile_ledger.reconcile(
                repo=self.repo,
                branch="main",
                events_text=broken,
            )

    def test_cli_refuses_an_invalid_ledger(self) -> None:
        self.write_events(("#1",))
        broken = self.events.read_text(encoding="utf-8").replace(
            '"consumed_seq": 1', '"consumed_seq": 2'
        )
        self.events.write_text(broken, encoding="utf-8")
        completed = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--repo",
                str(self.repo),
                "--branch",
                "main",
                "--events",
                str(self.events),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 1, completed.stderr)
        self.assertIn("does not validate", completed.stderr)

    def test_cli_fails_on_unrecorded_when_asked(self) -> None:
        self.write_events(("#1",))
        ok = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--repo",
                str(self.repo),
                "--branch",
                "main",
                "--events",
                str(self.events),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        strict = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--repo",
                str(self.repo),
                "--branch",
                "main",
                "--events",
                str(self.events),
                "--fail-on-unrecorded",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(strict.returncode, 1)

    def test_cli_reports_unreadable_events_as_exit_two(self) -> None:
        code = reconcile_ledger.main(
            [
                "--repo",
                str(self.repo),
                "--branch",
                "main",
                "--events",
                str(Path(self._tmp.name) / "absent.jsonl"),
            ]
        )
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
