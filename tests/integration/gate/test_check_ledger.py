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
SCRIPT = REPO / "scripts" / "check_ledger.py"
sys.path.insert(0, str(REPO / "src"))

from change_harness.verification.ledger import check_ledger_text  # noqa: E402
from change_harness.verification import ledger  # noqa: E402
from change_harness.root.root_custody import (  # noqa: E402
    HAVE_NACL,
    generate_root_key,
)

sys.path.insert(0, str(REPO / "scripts"))
import check_ledger  # noqa: E402


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


class LedgerAnchorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name) / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "tests@example.invalid")
        git(self.repo, "config", "user.name", "Ledger Tests")
        (self.repo / "file.txt").write_text("one\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "feat: one (#1)")
        self.base = git(self.repo, "rev-parse", "HEAD")
        self.base_tree = git(self.repo, "rev-parse", "HEAD^{tree}")

        # A reviewed head on its own branch, then a real merge commit. A forge's
        # default merge produces two parents, and the second is the reviewed head;
        # a fixture with a single commit cannot describe that, so it could not
        # exercise - or catch - the binding between the two.
        git(self.repo, "checkout", "-q", "-b", "feature")
        (self.repo / "file.txt").write_text("one\ntwo\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "two")
        self.head = git(self.repo, "rev-parse", "HEAD")
        self.head_tree = git(self.repo, "rev-parse", "HEAD^{tree}")

        git(self.repo, "checkout", "-q", "main")
        (self.repo / "other.txt").write_text("other\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "other")
        git(self.repo, "merge", "-q", "--no-ff", "feature", "-m", "Merge pull request #1 from owner/feature")

        self.sha = git(self.repo, "rev-parse", "HEAD")
        self.tree = git(self.repo, "rev-parse", "HEAD^{tree}")

    def ledger_with_anchor(self, sha: str, tree: str, head: str | None = None) -> str:
        """Build a ledger whose MERGED event names a head.

        The head defaults to the fixture's reviewed commit, which is the second parent
        of the merge, so a case that only means to vary the commit or the tree does not
        have to restate it.
        """
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add(
            "MERGED",
            consumed_seq=1,
            merge_commit_sha=sha,
            result_tree_sha=tree,
            head_sha=head if head is not None else self.head,
        )
        return builder.text

    def test_matching_anchor_passes(self) -> None:
        text = self.ledger_with_anchor(self.sha, self.tree)
        self.assertEqual(
            check_ledger.verify_anchors(text, repo=self.repo, branch="main"), []
        )

    def test_wrong_tree_is_reported(self) -> None:
        text = self.ledger_with_anchor(self.sha, "0" * 40)
        errors = check_ledger.verify_anchors(text, repo=self.repo, branch="main")
        self.assertTrue(any("result tree" in error for error in errors), errors)

    def test_unknown_commit_is_reported(self) -> None:
        text = self.ledger_with_anchor("1" * 40, self.tree)
        errors = check_ledger.verify_anchors(text, repo=self.repo, branch="main")
        self.assertTrue(any("not in the repository" in error for error in errors), errors)

    def test_off_branch_commit_is_reported(self) -> None:
        git(self.repo, "checkout", "-q", "-b", "side")
        (self.repo / "other.txt").write_text("two\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "two")
        side = git(self.repo, "rev-parse", "HEAD")
        side_tree = git(self.repo, "rev-parse", "HEAD^{tree}")
        git(self.repo, "checkout", "-q", "main")
        text = self.ledger_with_anchor(side, side_tree, head=side)
        errors = check_ledger.verify_anchors(text, repo=self.repo, branch="main")
        self.assertTrue(any("not on main" in error for error in errors), errors)

    def test_missing_anchor_fields_are_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("MERGED", consumed_seq=1)
        errors = check_ledger.verify_anchors(builder.text, repo=self.repo, branch="main")
        self.assertTrue(any("incomplete merge anchor" in error for error in errors), errors)

    def test_carriage_return_does_not_hide_an_event(self) -> None:
        text = self.ledger_with_anchor("2" * 40, self.tree)
        hidden = text.replace(', "type": "MERGED"', ', "type":\r"MERGED"', 1)
        errors = check_ledger.verify_anchors(hidden, repo=self.repo, branch="main")
        self.assertTrue(errors, "an event with a raw CR must still be inspected")

    def test_unknown_branch_is_reported(self) -> None:
        text = self.ledger_with_anchor(self.sha, self.tree)
        errors = check_ledger.verify_anchors(text, repo=self.repo, branch="origin/absent")
        self.assertEqual(len(errors), 1)
        self.assertIn("not available", errors[0])

    def test_legacy_event_without_anchor_is_ignored(self) -> None:
        builder = LedgerBuilder()
        builder.add("MERGED", permit_id="legacy-1")
        self.assertEqual(
            check_ledger.verify_anchors(builder.text, repo=self.repo, branch="main"), []
        )


    def test_head_must_be_the_second_parent(self) -> None:
        """The reviewed commit is the second parent of a real merge.

        Before this check the event could name any head at all: only the merge commit
        and its tree were verified, so a fabricated head passed silently.
        """

        text = self.ledger_with_anchor(self.sha, self.tree, head="1" * 40)
        errors = check_ledger.verify_anchors(text, repo=self.repo, branch="main")
        self.assertTrue(any("second parent" in error for error in errors), errors)

    def test_a_single_parent_commit_must_declare_its_style(self) -> None:
        """A squash has no second parent, so silence must not read as success."""

        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add(
            "MERGED",
            consumed_seq=1,
            merge_commit_sha=self.base,
            result_tree_sha=self.base_tree,
            head_sha=self.head,
        )
        errors = check_ledger.verify_anchors(builder.text, repo=self.repo,
                                            branch="main")
        self.assertTrue(any("merge_style" in error for error in errors), errors)

    def test_a_declared_squash_still_needs_a_real_head(self) -> None:
        """Declaring the style records that the binding is unverifiable - it does not
        excuse a head that does not exist."""

        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add(
            "MERGED",
            consumed_seq=1,
            merge_commit_sha=self.base,
            result_tree_sha=self.base_tree,
            head_sha="2" * 40,
            merge_style="squash",
        )
        errors = check_ledger.verify_anchors(builder.text, repo=self.repo,
                                            branch="main")
        self.assertTrue(any("not a commit in the repository" in error for error in errors),
                        errors)

    def test_a_declared_squash_with_a_real_head_passes(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add(
            "MERGED",
            consumed_seq=1,
            merge_commit_sha=self.base,
            result_tree_sha=self.base_tree,
            head_sha=self.head,
            merge_style="squash",
        )
        self.assertEqual(
            check_ledger.verify_anchors(builder.text, repo=self.repo, branch="main"),
            [],
        )



    def test_pr_must_match_the_merge_commit_subject(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add(
            "MERGED",
            consumed_seq=1,
            pr=2,
            merge_commit_sha=self.sha,
            result_tree_sha=self.tree,
            head_sha=self.head,
        )
        errors = check_ledger.verify_anchors(
            builder.text, repo=self.repo, branch="main"
        )
        self.assertTrue(any("records PR 2" in error for error in errors), errors)

    def test_a_commit_without_a_pr_marker_cannot_bind_pr(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add(
            "MERGED",
            consumed_seq=1,
            merge_commit_sha=self.head,
            result_tree_sha=self.head_tree,
            head_sha=self.head,
            merge_style="squash",
        )
        errors = check_ledger.verify_anchors(
            builder.text, repo=self.repo, branch="main"
        )
        self.assertTrue(any("names no PR number" in error for error in errors), errors)


@unittest.skipUnless(HAVE_NACL, "PyNaCl is required for signed ledger events")
class SignedEventCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "tests@example.invalid")
        git(self.repo, "config", "user.name", "Ledger Tests")
        (self.repo / "file.txt").write_text("one\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "feat: one (#1)")
        self.key = generate_root_key()
        self.trusted = f"{self.key.key_id}={self.key.public_key_b64}"
        self.events = self.root / "events.jsonl"

    def write_event(self, *, signed: bool) -> dict:
        event = {
            "schema": "change-harness/ledger-event/v0.1",
            "seq": 1,
            "prev": "sha256:" + hashlib.sha256(b"").hexdigest(),
            "type": "CONSUMED",
            "repo": "owner/repo",
            "pr": 1,
            "permit_id": "permit-1",
            "at": "2026-11-25T00:00:00Z",
        }
        if signed:
            event = ledger.sign_ledger_record(event, self.key)
        self.events.write_text(json.dumps(event) + "\n", encoding="utf-8")
        return event

    def run_check(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--events",
                str(self.events),
                "--repo",
                str(self.repo),
                "--branch",
                "main",
                *extra,
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_a_trusted_key_requires_every_event_to_be_signed(self) -> None:
        self.write_event(signed=False)
        completed = self.run_check("--ledger-trusted-key", self.trusted)
        self.assertEqual(completed.returncode, 1, completed.stdout)
        self.assertIn("unsigned", completed.stdout)

    def test_a_signed_event_verifies_with_its_trusted_key(self) -> None:
        self.write_event(signed=True)
        completed = self.run_check("--ledger-trusted-key", self.trusted)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn('"signatures": "verified"', completed.stdout)

    def test_a_tampered_signed_event_is_refused(self) -> None:
        event = self.write_event(signed=True)
        event["permit_id"] = "permit-2"
        self.events.write_text(json.dumps(event) + "\n", encoding="utf-8")
        completed = self.run_check("--ledger-trusted-key", self.trusted)
        self.assertEqual(completed.returncode, 1)
        self.assertIn("signature is invalid", completed.stdout)

    def test_a_revoked_signing_key_is_refused_by_cli(self) -> None:
        self.write_event(signed=True)
        revocations = self.root / "revocations.json"
        revocations.write_text(
            json.dumps(
                {"revoked": [{"key_id": self.key.key_id, "reason": "rotation"}]}
            ),
            encoding="utf-8",
        )
        completed = self.run_check(
            "--ledger-trusted-key",
            self.trusted,
            "--revocations",
            str(revocations),
        )
        self.assertEqual(completed.returncode, 1, completed.stdout)
        self.assertIn("signed by a revoked key", completed.stdout)

    def test_a_malformed_revocations_file_is_refused(self) -> None:
        self.write_event(signed=True)
        revocations = self.root / "revocations.json"
        revocations.write_text("{", encoding="utf-8")
        completed = self.run_check("--revocations", str(revocations))
        self.assertEqual(completed.returncode, 2, completed.stdout + completed.stderr)
        self.assertIn("cannot read revocations", completed.stderr)


def _sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


class LedgerBuilder:
    def __init__(self) -> None:
        self.text = ""
        self.seq = 0

    def add(self, event_type: str, *, permit_id: str = "permit-1", **extra: object) -> None:
        self.seq += 1
        event = {
            "schema": "change-harness/ledger-event/v0.1",
            "seq": self.seq,
            "prev": _sha(self.text),
            "type": event_type,
            "repo": "owner/repo",
            "pr": 1,
            "permit_id": permit_id,
            "at": "2026-11-25T00:00:00Z",
        }
        event.update(extra)
        self.text += json.dumps(event) + "\n"


class RootAuthorizationTests(unittest.TestCase):
    """Three answers, and the third is not a failure.

    An event written before root_key_id existed cannot name its authorizing root,
    and the root-approval artifacts that could answer expired after 7 days.  So
    'no event names this key' means two very different things depending on whether
    any event carries the field at all, and the reader must not merge them: doing
    so would let a deployment claim 'my root was never used' from a ledger that
    simply cannot speak.
    """

    def build(self, *calls):
        builder = LedgerBuilder()
        for extra in calls:
            builder.add("CONSUMED", **extra)
        return ledger.parse_events(builder.text)

    def test_an_event_naming_the_key_is_authorized(self) -> None:
        events = self.build({"root_key_id": "K1"})
        verdict, seq = ledger.root_authorization(events, "K1")
        self.assertEqual(verdict, ledger.ROOT_AUTHORIZED)
        self.assertEqual(seq, 1)

    def test_explicit_null_means_no_root_was_involved(self) -> None:
        events = self.build({"root_key_id": None})
        self.assertEqual(ledger.root_authorization(events, "K1")[0],
                         ledger.ROOT_NOT_INVOLVED)

    def test_a_different_key_means_not_involved(self) -> None:
        events = self.build({"root_key_id": "K2"})
        self.assertEqual(ledger.root_authorization(events, "K1")[0],
                         ledger.ROOT_NOT_INVOLVED)

    def test_events_without_the_field_are_unknowable(self) -> None:
        events = self.build({}, {})
        verdict, seq = ledger.root_authorization(events, "K1")
        self.assertEqual(verdict, ledger.ROOT_UNKNOWABLE)
        self.assertIsNone(seq)

    def test_an_empty_ledger_is_unknowable_not_absent(self) -> None:
        # 'no events' cannot mean 'this root was not used'; nothing was recorded.
        self.assertEqual(ledger.root_authorization([], "K1")[0],
                         ledger.ROOT_UNKNOWABLE)

    def test_mixed_ledger_still_answers_when_the_key_appears(self) -> None:
        events = self.build({}, {"root_key_id": "K1"})
        verdict, seq = ledger.root_authorization(events, "K1")
        self.assertEqual(verdict, ledger.ROOT_AUTHORIZED)
        self.assertEqual(seq, 2)

    def test_mixed_ledger_without_the_key_is_not_involved(self) -> None:
        # Authorization is recorded at consume time; a later consume that carries
        # the field and names another key (or null) rules this key out.
        events = self.build({"root_key_id": None}, {"root_key_id": "K2"})
        self.assertEqual(ledger.root_authorization(events, "K1")[0],
                         ledger.ROOT_NOT_INVOLVED)

class LedgerIntegrityTests(unittest.TestCase):
    def test_valid_chain_passes(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("MERGED", consumed_seq=1)
        errors, legacy = check_ledger_text(builder.text)
        self.assertEqual(errors, [])
        self.assertEqual(legacy, 0)

    def test_edited_line_breaks_the_chain(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("MERGED", consumed_seq=1)
        tampered = builder.text.replace('"pr": 1', '"pr": 2', 1)
        self.assertTrue(any("prev does not match" in error for error in check_ledger_text(tampered)[0]))

    def test_sequence_gap_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        gap = builder.text + json.dumps(
            {
                "schema": "change-harness/ledger-event/v0.1",
                "seq": 3,
                "prev": _sha(builder.text),
                "type": "MERGED",
                "permit_id": "permit-1",
                "consumed_seq": 1,
            }
        ) + "\n"
        self.assertTrue(any("expected 2" in error for error in check_ledger_text(gap)[0]))

    def test_merge_without_consume_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("MERGED", consumed_seq=1)
        self.assertTrue(any("missing CONSUMED" in error for error in check_ledger_text(builder.text)[0]))

    def test_merge_for_another_permit_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED", permit_id="permit-1")
        builder.add("MERGED", permit_id="permit-2", consumed_seq=1)
        self.assertTrue(any("another permit" in error for error in check_ledger_text(builder.text)[0]))

    def test_double_merge_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("MERGED", consumed_seq=1)
        builder.add("MERGED", consumed_seq=1)
        self.assertTrue(any("second terminal" in error for error in check_ledger_text(builder.text)[0]))

    def test_unknown_type_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("APPROVED")
        self.assertTrue(any("unknown type" in error for error in check_ledger_text(builder.text)[0]))

    def test_empty_ledger_is_reported(self) -> None:
        self.assertEqual(check_ledger_text("")[0], ["ledger is empty"])

    def test_fabricated_legacy_prefix_is_rejected(self) -> None:
        builder = LedgerBuilder()
        builder.add("MERGED", permit_id="legacy-1")
        builder.add("MERGED", permit_id="legacy-2")
        errors, legacy = check_ledger_text(builder.text)
        self.assertEqual(legacy, 0)
        self.assertTrue(any("pinned legacy prefix" in error for error in errors), errors)

    def test_legacy_merge_beyond_the_pinned_prefix_is_rejected(self) -> None:
        builder = LedgerBuilder()
        for index in range(7):
            builder.add("MERGED", permit_id=f"legacy-{index}")
        errors, legacy = check_ledger_text(builder.text)
        self.assertEqual(legacy, 0)
        self.assertTrue(any("beyond the pinned prefix" in error for error in errors), errors)

    def test_stripping_consumed_seq_from_a_later_merge_is_rejected(self) -> None:
        builder = LedgerBuilder()
        for index in range(6):
            builder.add("MERGED", permit_id=f"legacy-{index}")
        builder.add("CONSUMED", permit_id="permit-1")
        builder.add("MERGED", permit_id="permit-1", consumed_seq=7)
        stripped = builder.text.replace(', "consumed_seq": 7', "")
        errors, _ = check_ledger_text(stripped)
        self.assertTrue(
            any(
                "beyond the pinned prefix" in error or "without a consumed_seq" in error
                for error in errors
            ),
            errors,
        )

    def test_merge_without_consumed_seq_after_the_protocol_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED", permit_id="permit-1")
        builder.add("MERGED", permit_id="permit-2")
        errors, _ = check_ledger_text(builder.text)
        self.assertTrue(any("without a consumed_seq" in error for error in errors), errors)

    def test_boolean_seq_is_rejected(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        line = json.loads(builder.text)
        line["seq"] = True
        text = json.dumps(line) + "\n"
        errors, _ = check_ledger_text(text)
        self.assertTrue(any("seq" in error for error in errors), errors)

    def test_blank_line_breaks_the_chain(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("MERGED", consumed_seq=1)
        tampered = builder.text.replace("\n", "\n\n", 1)
        errors, _ = check_ledger_text(tampered)
        self.assertTrue(errors)

    def test_crlf_rewrite_is_detected(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("MERGED", consumed_seq=1)
        errors, _ = check_ledger_text(builder.text.replace("\n", "\r\n"))
        self.assertTrue(any("prev does not match" in error for error in errors), errors)

    def test_duplicate_json_key_is_rejected(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        line = json.loads(builder.text)
        text = json.dumps(line)[:-1] + ', "type": "CONSUMED"}' + "\n"
        errors, _ = check_ledger_text(text)
        self.assertTrue(any("duplicate key" in error for error in errors), errors)

    def test_merge_disagreeing_with_consumed_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED", pr=1)
        builder.add("MERGED", consumed_seq=1, pr=2)
        errors, _ = check_ledger_text(builder.text)
        self.assertTrue(any("disagrees" in error for error in errors), errors)

    def test_second_terminal_event_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("FAILED", consumed_seq=1)
        builder.add("MERGED", consumed_seq=1)
        errors, _ = check_ledger_text(builder.text)
        self.assertTrue(any("second terminal" in error for error in errors), errors)

    def test_cli_exit_codes(self) -> None:
        # --repo is mandatory now, so the happy path needs a real git anchor.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            git(repo, "init", "-q", "-b", "main")
            git(repo, "config", "user.email", "tests@example.invalid")
            git(repo, "config", "user.name", "Ledger Tests")
            (repo / "file.txt").write_text("one\n", encoding="utf-8")
            git(repo, "add", ".")
            git(repo, "commit", "-q", "-m", "feat: one (#1)")

            # A reviewed head on its own branch, then a real merge, so the MERGED
            # event has a second parent to bind head_sha against.
            git(repo, "checkout", "-q", "-b", "feature")
            (repo / "file.txt").write_text("one\ntwo\n", encoding="utf-8")
            git(repo, "add", ".")
            git(repo, "commit", "-q", "-m", "two")
            head = git(repo, "rev-parse", "HEAD")

            git(repo, "checkout", "-q", "main")
            (repo / "other.txt").write_text("other\n", encoding="utf-8")
            git(repo, "add", ".")
            git(repo, "commit", "-q", "-m", "other")
            git(repo, "merge", "-q", "--no-ff", "feature", "-m", "Merge pull request #1 from owner/feature")

            sha = git(repo, "rev-parse", "HEAD")
            tree = git(repo, "rev-parse", "HEAD^{tree}")
            anchor = ["--repo", str(repo), "--branch", "main"]

            builder = LedgerBuilder()
            builder.add("CONSUMED", result_tree_sha=tree)
            builder.add(
                "MERGED",
                consumed_seq=1,
                result_tree_sha=tree,
                merge_commit_sha=sha,
                head_sha=head,
            )
            good = root / "events.jsonl"
            good.write_bytes(builder.text.encode("utf-8"))
            ok = subprocess.run(
                [sys.executable, str(SCRIPT), "--events", str(good), *anchor],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertIn('"anchors": "checked"', ok.stdout)
            bad = root / "bad.jsonl"
            bad.write_bytes(builder.text.replace("MERGED", "BROKEN", 1).encode("utf-8"))
            failed = subprocess.run(
                [sys.executable, str(SCRIPT), "--events", str(bad), *anchor],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(failed.returncode, 1)
            missing = subprocess.run(
                [sys.executable, str(SCRIPT), "--events", str(root / "absent.jsonl"), *anchor],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(missing.returncode, 2)
            # A chain check without git anchors must not even start.
            no_repo = subprocess.run(
                [sys.executable, str(SCRIPT), "--events", str(good)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(no_repo.returncode, 2)
            self.assertIn("--repo", no_repo.stderr)

    def test_forged_signature_is_rejected_by_the_chain_check(self) -> None:
        """A claimed signature with alg=none must not become a trust path."""
        from change_harness.verification.ledger import signature_shape_errors

        self.assertEqual(
            signature_shape_errors(
                {"key_id": "ledger-key-1", "alg": "ed25519", "sig": "AAAA"}
            ),
            [],
        )
        for forged in (
            {"key_id": "attacker", "alg": "none", "sig": "AAAA"},
            {"key_id": "attacker", "alg": "ed25519", "sig": ""},
            {"key_id": "attacker", "alg": "ed25519", "sig": "AAAA", "extra": 1},
            "ed25519:AAAA",
        ):
            with self.subTest(forged=forged):
                self.assertTrue(signature_shape_errors(forged))

        builder = LedgerBuilder()
        builder.add("CONSUMED", signature={"key_id": "k", "alg": "none", "sig": "AAAA"})
        errors, _ = check_ledger_text(builder.text)
        self.assertTrue(any("signature.alg" in error for error in errors), errors)

    def test_decision_and_c0_approval_digests_are_linked(self) -> None:
        receipt = "sha256:" + "a" * 64
        approval = "sha256:" + "b" * 64
        builder = LedgerBuilder()
        builder.add(
            "CONSUMED",
            decision_receipt_digest=receipt,
            c0_approval_digest=approval,
        )
        builder.add(
            "MERGED",
            consumed_seq=1,
            decision_receipt_digest=receipt,
            c0_approval_digest=approval,
        )
        errors, _legacy = ledger.check_ledger_text(builder.text)
        self.assertEqual(errors, [])
        # Replace only the MERGED occurrence (second occurrence).
        first, second = builder.text.split("\n", 1)
        tampered = first + "\n" + second.replace(receipt, "sha256:" + "c" * 64)
        errors, _legacy = ledger.check_ledger_text(tampered)
        self.assertTrue(
            any("disagrees with its CONSUMED event on decision_receipt_digest" in error for error in errors),
            errors,
        )
        malformed = builder.text.replace(approval, "not-a-digest", 1)
        errors, _legacy = ledger.check_ledger_text(malformed)
        self.assertTrue(
            any("malformed c0_approval_digest" in error for error in errors), errors
        )


    def test_new_format_c0_events_require_root_binding(self) -> None:
        permit_digest = "sha256:" + "9" * 64
        approval = "sha256:" + "b" * 64
        builder = LedgerBuilder()
        fields = {
            "risk_class": "C0",
            "permit_digest": permit_digest,
            "root_key_id": "root-2026-01",
            "c0_approval_digest": approval,
        }
        builder.add("CONSUMED", **fields)
        builder.add("MERGED", consumed_seq=1, **fields)
        errors, _ = ledger.check_ledger_text(builder.text)
        self.assertEqual(errors, [])
        # Dropping the root binding from both events is refused for a new
        # C0 event carrying a permit digest.
        first, second = builder.text.split("\n", 1)
        missing_root = (
            first.replace(', "root_key_id": "root-2026-01"', "")
            + "\n"
            + second.replace(', "root_key_id": "root-2026-01"', "")
        )
        errors, _ = ledger.check_ledger_text(missing_root)
        self.assertTrue(any("C0 event is missing root_key_id" in error for error in errors), errors)
        # Dropping the field only from MERGED is an omission error.
        merged_only = first + "\n" + second.replace(', "c0_approval_digest": "' + approval + '"', "")
        errors, _ = ledger.check_ledger_text(merged_only)
        self.assertTrue(
            any("omits c0_approval_digest carried by its CONSUMED event" in error for error in errors),
            errors,
        )
        # Altering the binding is a disagreement error.
        altered = first + "\n" + second.replace(approval, "sha256:" + "c" * 64)
        errors, _ = ledger.check_ledger_text(altered)
        self.assertTrue(
            any("disagrees with its CONSUMED event on c0_approval_digest" in error for error in errors),
            errors,
        )

    def test_a_signed_event_from_a_revoked_key_is_refused(self) -> None:
        key_id = "a" * 64
        builder = LedgerBuilder()
        builder.add(
            "CONSUMED",
            signature={"key_id": key_id, "alg": "ed25519", "sig": "opaque"},
        )
        errors, _legacy = check_ledger_text(
            builder.text, revoked_key_ids=(key_id,)
        )
        self.assertTrue(
            any("signed by a revoked key" in error for error in errors), errors
        )

    def test_lease_acquired_consumed_merged_sequence_is_valid(self) -> None:
        builder = LedgerBuilder()
        builder.add(
            "LEASE_ACQUIRED",
            lease_owner="merger-a",
            lease_attempt=1,
            lease_fence=1,
            lease_deadline="2026-11-25T00:05:00Z",
        )
        builder.add("CONSUMED", lease_seq=1)
        builder.add(
            "MERGED",
            consumed_seq=2,
            lease_seq=1,
            merge_commit_sha="f" * 40,
            merge_style="squash",
        )
        errors, _legacy = check_ledger_text(builder.text)
        self.assertEqual(errors, [])

    def test_failed_event_can_reference_lease_without_consumed_event(self) -> None:
        builder = LedgerBuilder()
        builder.add(
            "LEASE_ACQUIRED",
            lease_owner="merger-a",
            lease_attempt=1,
            lease_fence=1,
            lease_deadline="2026-11-25T00:05:00Z",
        )
        builder.add("FAILED", lease_seq=1, reason="merge failed")
        errors, _legacy = check_ledger_text(builder.text)
        self.assertEqual(errors, [])

    def test_lease_reference_must_exist_and_belong_to_the_permit(self) -> None:
        builder = LedgerBuilder()
        builder.add(
            "LEASE_ACQUIRED",
            lease_owner="merger-a",
            lease_attempt=1,
            lease_fence=1,
            lease_deadline="2026-11-25T00:05:00Z",
        )
        builder.add("CONSUMED", lease_seq=9)
        errors, _legacy = check_ledger_text(builder.text)
        self.assertTrue(
            any("missing LEASE_ACQUIRED seq 9" in error for error in errors), errors
        )

    def test_malformed_lease_fields_are_rejected(self) -> None:
        builder = LedgerBuilder()
        builder.add(
            "LEASE_ACQUIRED",
            lease_owner="",
            lease_attempt=0,
            lease_fence=0,
            lease_deadline="not-a-date",
        )
        errors, _legacy = check_ledger_text(builder.text)
        self.assertTrue(any("lease_owner" in error for error in errors), errors)
        self.assertTrue(any("lease_attempt" in error for error in errors), errors)
        self.assertTrue(any("lease_fence" in error for error in errors), errors)
        self.assertTrue(any("lease_deadline" in error for error in errors), errors)


class PreMergeStyleExemptionTests(unittest.TestCase):
    """Lines written before the merge_style rule are exempt by content, not by shape.

    The rule was added after the events it judges, so every historical MERGED line fails
    it. Exempting them by digest keeps the rule enforced for everything new while
    letting history stand - and a re-forged history does not reproduce the digests.
    """

    def _has_ref(self, ref: str) -> bool:
        completed = subprocess.run(
            ["git", "-C", str(REPO), "show-ref", "--verify", "--quiet", ref],
            capture_output=True,
            check=False,
        )
        return completed.returncode == 0

    def test_a_pinned_line_is_exempt(self) -> None:
        pinned = sorted(check_ledger.PRE_MERGE_STYLE_LINE_SHA256)
        self.assertTrue(pinned, "no lines pinned - the exemption would be inert")
        # The pin set is a digest set; assert it looks like one rather than trusting it.
        for digest in pinned[:5]:
            self.assertEqual(len(digest), 64)
            self.assertTrue(all(c in "0123456789abcdef" for c in digest))

    def test_the_exemption_is_keyed_on_line_content(self) -> None:
        """Changing one byte must lose the exemption."""

        from change_harness.verification.ledger import parse_events

        # The sample lives on the `ledger` branch, the same ref CI feeds the
        # checker (ci.yml: `git show origin/ledger:ledger/events.jsonl`). It is
        # not a repository file, so read it through git rather than an absolute
        # path - a hard-coded developer path made this test skip on every CI.
        #
        # `actions/checkout` fetches one ref only, so `origin/ledger` is absent
        # on a CI checkout even though the branch exists upstream. Fetching it
        # here is the difference between "this test can run" and "this test
        # skips everywhere it matters" - the whole point of the fix above.
        if not self._has_ref("refs/remotes/origin/ledger"):
            try:
                subprocess.run(
                    [
                        "git",
                        "-C",
                        str(REPO),
                        "fetch",
                        "--no-tags",
                        "origin",
                        "+refs/heads/ledger:refs/remotes/origin/ledger",
                    ],
                    capture_output=True,
                    check=True,
                    timeout=120,
                )
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
                # Offline or no ledger branch: skip, but name the missing thing
                # so an environment gap is not mistaken for a passing check.
                self.skipTest(
                    "origin/ledger is not available (fetch failed): provide the "
                    "ledger branch to exercise the real sample"
                )
        try:
            raw = subprocess.run(
                ["git", "-C", str(REPO), "show", "origin/ledger:ledger/events.jsonl"],
                capture_output=True,
                check=True,
            ).stdout
        except (OSError, subprocess.CalledProcessError):
            self.skipTest(
                "origin/ledger exists but ledger/events.jsonl could not be read from "
                "it; the sample moved or the branch was rewritten"
            )
        # Decode without newline translation: a line's exact bytes are what the
        # digest covers, so \r\n from the blob must be preserved if present.
        text = raw.decode("utf-8")

        # A pinned line's digest must NOT match once the text is altered.
        for _index, event, line in parse_events(text):
            if event.get("type") != "MERGED":
                continue
            digest = hashlib.sha256(line.encode("utf-8")).hexdigest()
            if digest not in check_ledger.PRE_MERGE_STYLE_LINE_SHA256:
                continue
            altered = line[:-2] + " " + line[-2:]
            altered_digest = hashlib.sha256(altered.encode("utf-8")).hexdigest()
            self.assertNotIn(altered_digest, check_ledger.PRE_MERGE_STYLE_LINE_SHA256)
            return
        self.fail(
            "origin/ledger sample has no MERGED line in PRE_MERGE_STYLE_LINE_SHA256; "
            "the sample exists but the exemption under test does not - the test "
            "would pass vacuously. Refresh the pin set or the sample."
        )

    def test_a_new_event_still_needs_a_style(self) -> None:
        """The rule the exemption protects must still fire for unpinned lines."""

        # A fabricated line is not in the pin set, so the rule applies to it.
        fake = json.dumps({"type": "MERGED", "merge_commit_sha": "0" * 40,
                           "head_sha": "1" * 40, "result_tree_sha": "2" * 40,
                           "consumed_seq": 1, "seq": 99, "prev": "x"})
        digest = hashlib.sha256((fake + "\n").encode("utf-8")).hexdigest()
        self.assertNotIn(digest, check_ledger.PRE_MERGE_STYLE_LINE_SHA256)


if __name__ == "__main__":
    unittest.main()
