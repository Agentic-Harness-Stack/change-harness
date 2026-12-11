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


def ledger_line(sha: str, seq: int, prev: str, permit_id: str = "permit-{seq}") -> str:
    return json.dumps(
        {
            "schema": "change-harness/ledger-event/v0.1",
            "seq": seq,
            "prev": prev,
            "type": "MERGED",
            "repo": "owner/repo",
            "pr": seq,
            "permit_id": permit_id.format(seq=seq),
            "merge_commit_sha": sha,
            "result_tree_sha": "0" * 40,
            "at": "2026-11-25T00:00:00Z",
        }
    )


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
        for index, pr in enumerate(recorded, start=1):
            text += ledger_line(self.merges[pr], index, "") + "\n"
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
        text = ledger_line(self.merges["#1"], 1, "", "root-bypass-1-{seq}")
        self.events.write_text(text + "\n", encoding="utf-8")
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
            json.dumps(
                {
                    "schema": "change-harness/ledger-event/v0.1",
                    "seq": 1,
                    "prev": "",
                    "type": "CONSUMED",
                    "permit_id": "permit-1",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        report = reconcile_ledger.reconcile(
            repo=self.repo,
            branch="main",
            events_text=self.events.read_text(encoding="utf-8"),
        )
        self.assertEqual(report["recorded"], 0)
        self.assertEqual(report["unrecorded"], 3)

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
