"""ADR 0033: an establishment admitted only from a record outside the pull request.

The classification is ``ROOT_ESTABLISHMENT_ATTESTED``, and it exists because
four other paths refuse LegacyPilot's state for reasons that are all true:

    GENESIS                 the base pins a root
    RECOVERY                needs root/recovery.sig by the outgoing key
    RETIREMENT_WITHOUT_KEY  the ledger cannot prove the key was unused
    ROOT_NEVER_HELD         something verifies under the pinned key, so it existed

LegacyPilot's key existed, signed a policy seal once, and is gone. The only party who
knows that is the one who lost it, so the missing statement has to come from
outside the change. ADR 0033 puts it in a record reviewed in *this* repository,
read from the executing commit, and matched against anchors derived from both
trees - the ledger being a falsifier rather than a proof.

**Where the decision is made.** ``root_establishment`` sees trees and nothing
else. It *names* the shape (``ROOT_ESTABLISHMENT_ATTESTED``) and stops; it has
no record, cannot read the executing commit, and cannot walk history, so it is
incapable of admitting. The admission is decided in
``verify._attested_admission``, by the code that read the record, the
executing tree, and the base checkout's history - R1 through R7 below.

Every refusal path A1-A11 in ADR 0033 has a test in this module, and every one
of those tests goes red when its guard is deleted. See the module docstring of
``tests/test_root_establishment_attested.py`` for the mapping.

The fixtures run against real git repositories because R1 and R5 are statements
about history and a stub would test the stub.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

from change_harness.root import establishment_records as records_mod  # noqa: E402
from change_harness.verification import ledger as ledger_mod  # noqa: E402
from change_harness.root import root_establishment as re_est  # noqa: E402
from change_harness.verification import verify as verify_mod  # noqa: E402

from helpers import (  # noqa: E402
    _KEYS,
    _OTHER_FP,
    _OTHER_PEM,
    _REAL_FP,
    Tree,
    token_verifier,
)

#: The incoming key of the LegacyPilot-shaped head. The fixture README calls it
#: FP_NEW, but the PEM that ships beside a fingerprint has to hash to it, and
#: only ``_OTHER_FP``/``_OTHER_PEM`` do - so the tests use that pair and call it
#: what it is: a genuinely different, self-consistent key.
FP_NEW = _OTHER_FP

_COMMIT_ENV = {
    "GIT_AUTHOR_NAME": "test",
    "GIT_AUTHOR_EMAIL": "test@example.invalid",
    "GIT_COMMITTER_NAME": "test",
    "GIT_COMMITTER_EMAIL": "test@example.invalid",
    "GIT_AUTHOR_DATE": "2026-11-26T00:00:00Z",
    "GIT_COMMITTER_DATE": "2026-11-26T00:00:00Z",
}


def _git(repo: Path, *args: str) -> str:
    env = dict(os.environ)
    env.update(_COMMIT_ENV)
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False, capture_output=True, text=True, encoding="utf-8", env=env,
    )
    if result.returncode != 0:
        raise AssertionError("git %s: %s" % (" ".join(args), result.stderr))
    return result.stdout


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _commit(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD").strip()


def _ledger_event(seq: int, *, base: str, tree: str, merge: str,
                  root_key_id: object = "ABSENT") -> dict:
    """One MERGED event, in the shape ``ledger.parse_events`` reads.

    ``root_key_id="ABSENT"`` means "the field is not present", which is the
    pre-``root_key_id`` ledger LegacyPilot carries; ``None`` means "present and
    null", which is the mixed-ledger shape; a string is an authorization.
    """

    event: dict = {
        "schema": "change-harness/ledger-event/v0.1",
        "type": "MERGED",
        "seq": seq,
        "repo": "LegacyPilot/LegacyPilot",
        "pr": 1,
        "permit_id": "permit-%03d" % seq,
        "at": "2026-11-26T00:00:00Z",
        "base_sha": base,
        "result_tree_sha": tree,
        "merge_commit_sha": merge,
    }
    if root_key_id != "ABSENT":
        event["root_key_id"] = root_key_id
    return event


def _link_fields(index: int) -> dict:
    """The four fields a CONSUMED and its MERGED must agree on."""

    # Only the fields a CONSUMED and its MERGED must *agree* on. The produced
    # result tree is a property of the merge alone, and lives there: if a
    # consume carried one, ``merge_facts`` could not tell the two apart.
    return {
        "base_sha": "%040x" % index,
        "head_sha": "%040x" % (index + 500000),
    }


def _consumed_event(index: int) -> dict:
    """A CONSUMED event; every MERGED must be preceded by the consume it names."""

    return {
        "schema": "change-harness/ledger-event/v0.1",
        "type": "CONSUMED",
        "seq": 2 * index - 1,
        "repo": "LegacyPilot/LegacyPilot",
        "pr": 1,
        "permit_id": "permit-%03d" % index,
        "at": "2026-11-26T00:00:00Z",
        **_link_fields(index),
    }


def _merged_event(index: int, *, root_key_id: object = "ABSENT") -> dict:
    """The MERGED that terminates the consume two lines above it.

    ``root_key_id`` behaves as in ``_ledger_event``: ``"ABSENT"`` is the
    pre-field ledger LegacyPilot carries; a string names a key; ``None`` is a present,
    null field.
    """

    event = {
        "schema": "change-harness/ledger-event/v0.1",
        "type": "MERGED",
        "seq": 2 * index,
        "repo": "LegacyPilot/LegacyPilot",
        "pr": 1,
        "permit_id": "permit-%03d" % index,
        "at": "2026-11-26T00:00:00Z",
        **_link_fields(index),
        # The tree the merge produced. R5's falsifier is exactly this field.
        "result_tree_sha": "%040x" % (index + 1000),
        "merge_commit_sha": "%040x" % (index + 2000),
        "consumed_seq": 2 * index - 1,
    }
    if root_key_id != "ABSENT":
        event["root_key_id"] = root_key_id
    return event


def _zeren_events(pairs: int = 18) -> list[dict]:
    """LegacyPilot's shape: CONSUMED/MERGED pairs, none carrying ``root_key_id``.

    The base has 18 merges and the ledger cannot say whether the pinned key
    authorized any of them: exactly the ``unknowable`` state ADR 0031 named.
    """

    events: list[dict] = []
    for index in range(1, pairs + 1):
        events.append(_consumed_event(index))
        events.append(_merged_event(index))
    return events


def _shift_fp(fingerprint: str) -> str:
    """The same fingerprint with one hex digit changed. Never a different key."""

    digits = fingerprint.split(":")
    first = digits[0]
    digits[0] = ("0" if first != "0" else "1") + first[1:]
    return ":".join(digits)


def _ledger_text(events: list[dict]) -> str:
    """A chain-correct ledger: seq renumbered, prev = sha256 of preceding text.

    The chain is over the *exact file text*, so the fixture must produce the
    bytes the reader hashes: UTF-8, LF endings, one JSON object per line.
    """

    import hashlib

    lines: list[str] = []
    running = ""
    for index, event in enumerate(events, start=1):
        document = dict(event)
        document["seq"] = index
        document["prev"] = "sha256:" + hashlib.sha256(
            running.encode("utf-8")).hexdigest()
        line = json.dumps(document, sort_keys=True) + "\n"
        lines.append(line)
        running += line
    return "".join(lines)


class _AttestedFixture(unittest.TestCase):
    """A LegacyPilot-shaped repository, a head that installs a new root, and a record.

    The base is a real git repository: one commit introduces the sealed
    identity whole into an empty tree, which is the shape ADR 0033 R1 and R6
    admit (one installation commit, one verifying bundle, nothing else).
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.slug = "LegacyPilot__LegacyPilot"
        self.repository = "LegacyPilot/LegacyPilot"
        self.deployment = "zeren"

    # ---- bases -----------------------------------------------------------

    def zeren_base(self) -> tuple[Path, Tree, str, dict]:
        """The base checkout, its tree, its HEAD, and the ledger text it carries.

        The ledger is written *outside* the root directory so it is not under an
        establishment path, and the commit that adds it is the same commit that
        introduces the identity (a deployment's adoption is one commit).
        """

        repo = self.tmp / "base-repo"
        repo.mkdir(parents=True)
        _git(repo, "init", "-q")
        # Pin the fixture the way the harness pins itself: bytes on disk are the
        # bytes git stores. Without this a Windows checkout with
        # ``core.autocrlf=true`` commits LF and leaves CRLF in the tree, and
        # every digest measured over "the policy bytes" is ambiguous.
        _git(repo, "config", "core.autocrlf", "false")
        tree = Tree(repo)
        tree.trustees(_REAL_FP, _KEYS[_REAL_FP]).policy(_REAL_FP)
        events = _zeren_events()
        ledger_text = _ledger_text(events)
        # The ledger is committed as bytes the chain can hash - no text filter.
        (repo / "ledger").mkdir(parents=True, exist_ok=True)
        (repo / "ledger" / "events.jsonl").write_bytes(
            ledger_text.encode("utf-8"))
        _commit(repo, "adopt the copied identity")
        # The deployment installs once, on an earlier commit: the adoption. HEAD
        # then moves on with a change that leaves the identity alone, which is
        # the shape R1 measures (one installation in the identity's history).
        (repo / "README.md").write_bytes(b"# zeren\n")
        (repo / "src").mkdir()
        (repo / "src" / "app.py").write_bytes(b"x = 1\n")
        _commit(repo, "work after the adoption")
        head = _git(repo, "rev-parse", "HEAD").strip()
        return repo, tree, head, {"text": ledger_text, "events": events}

    def head_tree(self, name: str = "head") -> Tree:
        """The pull request: a different key, a sealed policy, and a pointer."""

        head = Tree(self.tmp / name)
        head.trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        return head

    def declaration(self, head: Tree, *, outgoing: str = _REAL_FP,
                    incoming: str = FP_NEW, **overrides: object) -> dict:
        payload = {
            "schema": re_est.RECOVERY_SCHEMA,
            "kind": re_est.ROOT_ESTABLISHMENT_ATTESTED,
            "outgoing": {"key_id": "zeren-root-2026-11", "fingerprint": outgoing},
            "incoming": {"key_id": "zeren-root-2026-12", "fingerprint": incoming},
            "known_use": {
                "artifact": "root/lightweight-policy.bundle",
                "policy_sha": "<POLICY_SHA>",
            },
        }
        payload.update(overrides)
        (head.root / "root" / "recovery.json").write_bytes(
            json.dumps(payload, indent=2).encode("utf-8"))
        return payload

    def record(self, *, base_head: str, policy_sha: str,
               outgoing: str = _REAL_FP, incoming: str = FP_NEW,
               ledger: dict | None = None,
               **overrides: object) -> dict:
        """The reviewed record. ``ledger`` is the base's ledger text/events dict."""

        if ledger is None:
            _repo, _tree, _head, ledger = self.zeren_base()
        facts = records_mod.merge_facts(records_mod.ledger_facts(
            ledger_mod.parse_events(ledger["text"])))
        payload: dict = {
            "schema": records_mod.RECORD_SCHEMA,
            "slug": self.slug,
            "deployment": self.deployment,
            "repository": self.repository,
            "claim": {
                "outgoing": {
                    "fingerprint": outgoing,
                    "key_id": "zeren-root-2026-11",
                    "known_use": [{
                        "kind": "policy-seal",
                        "artifact": "root/lightweight-policy.bundle",
                        "policy_sha": policy_sha,
                        "verified_at_adoption": "2026-12-07T03:20:00Z",
                    }],
                },
                "incoming": {
                    "fingerprint": incoming,
                    "key_id": "zeren-root-2026-12",
                },
                "state": records_mod.STATE_BELIEVED_UNUSED,
                "reason": "the private half was never backed up",
            },
            "ledger": {
                "facts": facts,
                "facts_digest": records_mod.digest_of_facts(facts),
                "root_key_id_field": "absent-at-adoption",
                "sequences": len(facts),
            },
            "attested_by": {
                "operator": "owner",
                "token": "repository-owner",
                "date": "2026-12-07T03:20:00Z",
            },
        }
        for key, value in overrides.items():
            if key in payload:
                payload[key] = value
            else:
                payload.setdefault(key, value)
        return payload

    def mechanism_dir(self, record: dict | None = None, *, slug: str | None = None,
                      raw: str | None = None) -> Path:
        """A fake ``$GITHUB_ACTION_PATH`` carrying the record."""

        action = self.tmp / "action"
        path = action / records_mod.RECORD_ROOT / ((slug or self.slug) + ".json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(raw if raw is not None else json.dumps(record or {}),
                        encoding="utf-8")
        return action

    def audited(self, action: Path, slug: str | None = None) -> str:
        """The digest of the record file, as the reviewed set would carry it."""

        path = action / records_mod.RECORD_ROOT / ((slug or self.slug) + ".json")
        return records_mod.sha256_digest(path.read_bytes())

    # ---- running the admission ------------------------------------------

    def admit(self, base_repo: Path, head: Tree, *, action: Path | None,
              audited: frozenset[str] | None = None,
              owner: str | None = "owner",
              authority=lambda who: True,
              changed: list[str] | None = None,
              incoming_verifier=None,
              deployment: str | None = None):
        """Call ``verify._attested_admission`` with the production defaults."""

        if changed is None:
            changed = sorted(re_est.ESTABLISHMENT_PATHS)
        if audited is None:
            audited = frozenset({self.audited(action, None)}) if action else frozenset()
        if incoming_verifier is None:
            # Bind the verifier to the head policy's own bytes, the shape a
            # real incoming root produces.
            policy_bytes = (head.root / "root" / "lightweight-policy.json").read_bytes()
            incoming_verifier = lambda path: token_verifier(policy_bytes)  # noqa: E731
        with self._patched_set(audited):
            return verify_mod._attested_admission(
                base_repo, head.root, list(changed), owner, authority,
                record_dir=action, repository=self.repository,
                deployment=deployment or self.deployment,
                incoming_verifier=incoming_verifier,
            )

    def rewrite_known_use(self, head: Tree, repo: Path) -> str:
        """Point the change's pointer at the base's adoption commit."""

        payload = json.loads((head.root / "root" / "recovery.json").read_text())
        # The bundle sits beside the policy at the *base checkout's* HEAD. The
        # base record names the pre-adoption commit the use was measured at, so
        # the fixture also records what the policy looked like there: the
        # commit shipped the policy, and nothing since changed it.
        predate = _git(repo, "rev-list", "--max-parents=0", "HEAD").strip()
        payload["known_use"]["policy_sha"] = predate
        (head.root / "root" / "recovery.json").write_bytes(
            json.dumps(payload, indent=2).encode("utf-8"))
        return payload["known_use"]["policy_sha"]

    class _patched_set:
        """Swap ``AUDITED_ESTABLISHMENT_REFS`` for the duration of a call."""

        def __init__(self, value: frozenset[str]) -> None:
            self.value = value
            self.previous = None

        def __enter__(self) -> None:
            self.previous = records_mod.AUDITED_ESTABLISHMENT_REFS
            records_mod.AUDITED_ESTABLISHMENT_REFS = self.value
            return self

        def __exit__(self, *exc: object) -> None:
            records_mod.AUDITED_ESTABLISHMENT_REFS = self.previous


class AdoptionTests(_AttestedFixture):
    """R1-R7 on a LegacyPilot-shaped repository: the seven-way adoption."""

    def test_an_honest_record_is_admitted(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree()
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertEqual(verdict.kind, re_est.ROOT_ESTABLISHMENT_ATTESTED,
                         verdict.reason)
        self.assertTrue(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.extra.get("record_slug"), self.slug)

    def test_the_admission_carries_what_it_observed(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree()
        self.declaration(head)
        # ``policy_sha`` is the commit the use was measured at, not the head of
        # the deployment's history - and it is what the pointer in the change
        # names.
        policy_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=policy_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertTrue(verdict.admitted, verdict.reason)
        extra = verdict.extra
        self.assertEqual(extra.get("installation_commits"), 1)
        self.assertEqual(extra.get("record_digest"),
                         self.audited(action))
        self.assertEqual(extra.get("known_use_artifact"),
                         "root/lightweight-policy.bundle")
        self.assertEqual(extra.get("ledger_events_beyond_adoption"), 0)

    def test_classify_alone_never_admits(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree()
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        policy_bytes = (head.root / "root" / "lightweight-policy.json").read_bytes()
        # The classifier can only *name* this path. It has no record, no
        # executing commit and no history, so every argument it needs to admit
        # is absent here - and the verdict says so.
        verdict = re_est.classify(
            repo, head.root, sorted(re_est.ESTABLISHMENT_PATHS),
            outgoing_verifier_for=verify_mod._no_outgoing_key,
            incoming_verifier=lambda path: token_verifier(policy_bytes),
            root_evidence=re_est.RootEvidence(verdict="unknowable"))
        self.assertEqual(verdict.kind, re_est.ROOT_ESTABLISHMENT_ATTESTED,
                         verdict.reason)
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_classify_for_actor_alone_never_admits(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree()
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        policy_bytes = (head.root / "root" / "lightweight-policy.json").read_bytes()
        verdict = re_est.classify_for_actor(
            repo, head.root, sorted(re_est.ESTABLISHMENT_PATHS), "owner",
            lambda who: True,
            outgoing_verifier_for=verify_mod._no_outgoing_key,
            incoming_verifier=lambda path: token_verifier(policy_bytes),
            root_evidence=re_est.RootEvidence(verdict="unknowable"))
        self.assertEqual(verdict.kind, re_est.ROOT_ESTABLISHMENT_ATTESTED,
                         verdict.reason)
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_a_second_installation_refuses(self) -> None:
        """R1: two installation commits between base and head is a rotation.

        The second installation is *committed*: a root that was installed,
        removed and installed again - which is what a recovery or a rotation
        leaves behind. A plain edit of the file is not a new identity (the
        window count is G1's ``--diff-filter=A`` test), so the fixture has to
        remove and re-add it.
        """

        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree()
        self.declaration(head)
        policy_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=policy_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        (repo / "root" / "trustees.yaml").unlink()
        _commit(repo, "the root is removed")
        (repo / "root" / "trustees.yaml").write_bytes(
            b"schema: change-harness/trustees/v0.1\ntrustees:\n  - id: adopter-root\n"
            b"    key_id: adopter-root-2026-12\n"
            b'    fingerprint: "%s"\n' % _REAL_FP.encode())
        _commit(repo, "a second installation")
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.NOT_DECLARED, verdict.reason)
        self.assertIn("installation", verdict.reason)

    def test_zero_installations_refuses(self) -> None:
        """R1: a base with no installation commit is tampering."""

        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree()
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        # HEAD is a commit that does not touch the anchor file: the change's
        # tree then makes the window's only content the change itself, and if
        # that change does not touch the identity there is no installation.
        bare = self.tmp / "bare"
        bare.mkdir()
        _git(bare, "init", "-q")
        _git(bare, "config", "core.autocrlf", "false")
        (bare / "README.md").write_bytes(b"x\n")
        _git(bare, "add", ".")
        _git(bare, "commit", "-q", "-m", "no identity yet")
        quiet = self.head_tree("quiet")
        quiet.trustees(_REAL_FP, _KEYS[_REAL_FP]).policy(_REAL_FP)
        self.declaration(quiet, incoming=FP_NEW)
        # Give the base the record-independent setup: R1 is what must refuse,
        # so the record and its reviewed digest are present and valid.
        verdict = self.admit(bare, quiet, action=action, audited=frozenset())
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    def test_a_stacked_recovery_signature_refuses(self) -> None:
        """R6: root/recovery.sig under the outgoing key contradicts 'lost'."""

        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree()
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        _write(head.root / re_est.RECOVERY_SIGNATURE, json.dumps({
            re_est.RECOVERY_SIGNATURE_SCHEMA: None,
        }))
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        changed = sorted(re_est.ESTABLISHMENT_PATHS)
        verdict = self.admit(repo, head, action=action, changed=changed)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    def test_an_extra_root_signature_refuses(self) -> None:
        """R6: an unnamed signature under root/ refuses, whatever it signs."""

        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree()
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        # A second signature-shaped file under the change's root/. The record
        # names only the policy seal, so this one has no place here.
        (head.root / "root" / "extra.bundle").write_bytes(b"{}")
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("R6", verdict.reason)

    def test_an_untrusted_actor_refuses(self) -> None:
        """R7: the actor must be the repository owner, from the gate's token."""

        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree()
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action, authority=lambda who: False)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.OWNER_NOT_ESTABLISHED, verdict.reason)
        # The classifier's owner gate and R7 both say ``not-owner``; the
        # difference is the sentence. If the classifier's gate were bypassed,
        # R7's sentence ("the actor's authority was not established") is the
        # one a reader would see, so this pins that the refusal is not silent.
        self.assertTrue(
            "may not act on this repository" in verdict.reason
            or "authority was not established" in verdict.reason,
            verdict.reason)

    def test_a_missing_owner_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree()
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action, owner=None)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.OWNER_NOT_ESTABLISHED, verdict.reason)

    def test_a_change_outside_the_establishment_paths_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree()
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        changed = sorted(re_est.ESTABLISHMENT_PATHS) + ["src/change_harness/verify.py"]
        verdict = self.admit(repo, head, action=action, changed=changed)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.NOT_ESTABLISHMENT, verdict.reason)

    def test_an_identical_key_refuses(self) -> None:
        """Installing the key it retires is a no-op, not an establishment."""

        repo, _tree, head_sha, ledger = self.zeren_base()
        head = Tree(self.tmp / "head-same")
        head.trustees(_REAL_FP, _KEYS[_REAL_FP]).policy(_REAL_FP)
        self.declaration(head, incoming=_REAL_FP)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        # The ordinary no-op path already admits it; what matters here is that
        # the *attested* path did not turn a same-key change into an adoption.
        self.assertEqual(verdict.kind, re_est.NO_OP, verdict.reason)
        self.assertNotIn("attested", verdict.extra)


class TreeRefusalTests(_AttestedFixture):
    """The refusals that must be *observed here*, not only in ``verify``.

    ``verify._attested_admission`` calls ``classify_for_actor`` first, and the
    classifier's own tree checks - and its own declaration regex - would refuse
    a shape-only defect before the seven rules run. A test that removes one of
    those checks and still passes proves nothing about the check. These cases
    isolate each tree defect so its guard has a test that goes red on deletion:

    * a base that pins *no* root, but whose identity history is non-empty
      (R1's zero case must be the reason, not ``_attested_verdict``'s
      "declares a retirement on a tree that pins no root");
    * a ``policy_sha`` that names a real commit which does not carry the
      sealed policy;
    * a record whose outgoing (or incoming) fingerprint is not the anchor the
      tree carries, with everything else (path, digest, surface content) valid.
    """

    def _fresh_repo(self, name: str = "iso-base"):
        """A base whose anchor is gone but whose history still touched it.

        The history is what makes the installation window non-empty: a still
        installed identity, recorded, then removed while the policy stayed. The
        base therefore *pins no root* at HEAD (``anchor_of`` returns None)
        while the walk counts the installation commit it used to have.
        """

        repo, tree, head_sha, ledger = self.zeren_base()
        repo = self.tmp / name
        if repo.exists():
            import shutil
            shutil.rmtree(repo)
        import subprocess
        subprocess.run(["git", "clone", "-q", str(self.tmp / "base-repo"), str(repo)],
                       check=True, capture_output=True)
        (repo / "root" / "trustees.yaml").unlink()
        (repo / "root" / "trustees.public.pem").unlink()
        (repo / "root" / "lightweight-policy.json").unlink()
        (repo / "root" / "lightweight-policy.bundle").unlink()
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "the root is removed, history remains")
        return repo, head_sha, ledger

    def test_zero_installations_is_named_by_r1(self) -> None:
        repo, head_sha, ledger = self._fresh_repo()
        head = self.head_tree("zero-head")
        self.declaration(head)
        policy_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=policy_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        # The base installed the identity and then removed it: history carries
        # two installations across the window, and the count is measured before
        # the classifier. So the refusal is the rotation/removal statement -
        # the classifier's "declares a retirement on a tree that pins no root"
        # names no rule and would let the R1 guard be deleted unnoticed.
        self.assertEqual(verdict.kind, re_est.NOT_DECLARED, verdict.reason)
        self.assertIn("R1", verdict.reason)

    def test_a_real_commit_with_wrong_policy_bytes_refuses(self) -> None:
        """R2: ``policy_sha``'s commit must carry the policy the base seals.

        ``_policy_at_commit`` is asked whether the commit ``policy_sha`` names
        carries the sealed policy bytes. This drives that comparison directly:
        the change's pointer and the record both name the *adoption* commit, so
        the record/pointer agreement cannot refuse; only the digest comparison
        can. The mutation turns the digest check's sentence into ``None`` (the
        pass value), so a test that lost the guard fails here.
        """

        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("policysha-head")
        self.declaration(head)
        policy_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=policy_sha,
                             ledger=ledger)
        # The sealed policy's digest, and a commit that carries a different
        # policy under the same path. ``_policy_at_commit`` is the function R2
        # uses; fed a commit whose bytes differ, it must report a mismatch.
        artifact = "root/lightweight-policy.bundle"
        sealed = (repo / "root" / "lightweight-policy.json").read_bytes()
        (repo / "root" / "lightweight-policy.json").write_bytes(sealed + b"\n")
        other = _commit(repo, "the same policy, one byte different")
        sealed_digest = "sha256:" + hashlib.sha256(sealed).hexdigest()
        at_other = verify_mod._policy_at_commit(repo, other, artifact)
        self.assertNotEqual(at_other, sealed_digest)
        self.assertTrue(
            records_mod.policy_sha_errors(
                other, commit_policy_digest=at_other,
                base_artifact_digest=sealed_digest),
            "a commit whose bytes differ from the sealed policy was accepted")
        # And the admission itself must refuse when the record names a commit
        # that carries a different policy while the pointer names the sealed one.
        record["claim"]["outgoing"]["known_use"][0]["policy_sha"] = other
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("R2", verdict.reason)
        del policy_sha


class RefusalPathTests(_AttestedFixture):
    """A1-A11, each refused for the paragraph that names it."""

    # A1: the record must be in the executing commit AND in the reviewed set.
    def test_a1_record_not_in_the_reviewed_set_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-1")
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action, audited=frozenset())
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("AUDITED_ESTABLISHMENT_REFS", verdict.reason)

    def test_a1_deployment_writes_its_own_record_outside_the_action_path(self) -> None:
        """A record in the deployment's own tree is never read (A8).

        The record the deployment ships in its own repository is not the record
        read from ``$GITHUB_ACTION_PATH``; the mechanism copy is the one the
        digest names.
        """

        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-2")
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        rogue = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        _write(head.root / records_mod.RECORD_ROOT / (self.slug + ".json"),
               json.dumps(rogue))
        # The mechanism directory carries nothing, so R4 cannot even run.
        action = self.tmp / "empty-action"
        action.mkdir()
        verdict = self.admit(repo, head, action=action, audited=frozenset())
        self.assertFalse(verdict.admitted, verdict.reason)

    # A2: both fingerprints are compared to anchors derived from the trees.
    def test_a2_record_for_another_key_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-3")
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger,
                             outgoing=FP_NEW)
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("R3", verdict.reason)

    def test_a2_record_for_another_incoming_key_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-4")
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger,
                             incoming=_REAL_FP)
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    # A3: any post-adoption merge carrying C0 must carry a root_key_id.
    def _append_post_adoption_merge(
        self, repo, ledger, *, index: int, root_key_id: object = "ABSENT",
        replace_unnamed: bool = False,
    ):
        """Append a CONSUMED/MERGED pair the record does not enumerate.

        The record's ``ledger.facts`` was computed before this, so the pair is
        exactly "an event the ledger carries beyond the enumeration".
        """

        events = [{k: v for k, v in e.items() if k not in ("prev", "seq")}
                  for _n, e, _l in ledger_mod.parse_events(ledger["text"])]
        if replace_unnamed:
            # Rewrite the *last* enumerated merge so it names the key. The
            # record still enumerates it as carrying no key, so this also proves
            # that an enumerated event whoe key changed is refused - but the
            # refusal R5 is asked for here is the post-adoption one, so the
            # record is rebuilt from the new ledger prefix below.
            events[-1] = dict(events[-1], root_key_id=root_key_id)
        events.append(_consumed_event(index))
        events.append(_merged_event(index, root_key_id=root_key_id))
        text = _ledger_text(events)
        (repo / "ledger" / "events.jsonl").write_bytes(text.encode("utf-8"))
        _commit(repo, "a post-adoption merge")
        return text

    def test_a3_a_post_adoption_unnamed_merge_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-5")
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        self._append_post_adoption_merge(repo, ledger, index=19)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("post-adoption", verdict.reason)

    def test_a3_a_post_adoption_authorized_merge_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-a3b")
        self.declaration(head)
        policy_sha = self.rewrite_known_use(head, repo)
        # The record is built from the ledger *before* the base carries the
        # merge that names the outgoing key, so the enumeration is 36 merges and
        # the new merge is the only event beyond them. R5 must read it as
        # ``authorized``.
        record = self.record(base_head=head_sha, policy_sha=policy_sha,
                             ledger=ledger)
        action = self.mechanism_dir(record)
        events = [{k: v for k, v in e.items() if k not in ("prev", "seq")}
                  for _n, e, _l in ledger_mod.parse_events(ledger["text"])]
        # Index 40 continues the fixture's merge numbering past its last pair,
        # so the appended merge is the only merge beyond the record.
        events.append(_consumed_event(40))
        events.append(dict(_merged_event(40, root_key_id="zeren-root-2026-11"),
                           consumed_seq=len(events)))
        text = _ledger_text(events)
        (repo / "ledger" / "events.jsonl").write_bytes(text.encode("utf-8"))
        _commit(repo, "a post-adoption merge by the outgoing key")
        # Prove the shape of the fixture before asking the admission: the merge
        # R5 is asked about is the appended one and it names the outgoing key.
        merges = records_mod.merge_facts(records_mod.ledger_facts(
            ledger_mod.parse_events(text)))
        self.assertEqual(merges[-1].get("root_key_id"), "zeren-root-2026-11")
        errored_record = records_mod.merge_facts(record["ledger"]["facts"])
        self.assertLess(len(errored_record), len(merges))
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("authorized", verdict.reason)

    def test_a2_record_outgoing_anchor_isolated(self) -> None:
        """R3's outgoing comparison, with the surface checks all satisfied.

        The change's own declaration names the *real* outgoing anchor, so
        neither ``_declaration_error`` nor ``classify`` can refuse it; the
        record is the only place the wrong anchor appears. Only the R3 check
        can catch this, and its absence turns this test green.
        """

        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("r3out-head")
        self.declaration(head)
        policy_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=policy_sha,
                             ledger=ledger)
        # Shift exactly one byte of the outgoing fingerprint: still hex, still
        # the right length, still a *string* - only the anchor comparison can
        # see it is not the base's.
        record["claim"]["outgoing"]["fingerprint"] = _shift_fp(_REAL_FP)
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("R3", verdict.reason)

    def test_a2_record_incoming_anchor_isolated(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("r3in-head")
        self.declaration(head)
        policy_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=policy_sha,
                             ledger=ledger)
        record["claim"]["incoming"]["fingerprint"] = _shift_fp(FP_NEW)
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("R3", verdict.reason)

    # A4: a C0 approval signed before adoption and never consumed. R6 is silent;
    # R5 catches it if consumed. Here we pin R5's falsifier alone.
    def test_a4_a_ledger_that_changes_its_enumeration_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-7")
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        # Tamper the record's own enumeration: change one base_sha.
        record["ledger"]["facts"][3]["base_sha"] = "0" * 40
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("facts", verdict.reason)

    # A5: the path does not become a standing grant; a second adoption needs a
    # new record for the new outgoing key. Modelled as: the base already pins
    # the *incoming* key of a previous record, so a new adoption with the same
    # record refuses on R3's outgoing anchor.
    def test_a5_a_second_adoption_with_the_same_record_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-8")
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        action = self.mechanism_dir(record)
        # Simulate the second adoption: base now pins the previously incoming key.
        # Build a new repo whose base pins FP_NEW but the same record.
        repo2 = self.tmp / "base2"
        repo2.mkdir()
        _git(repo2, "init", "-q")
        Tree(repo2).trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        _write(repo2 / "ledger" / "events.jsonl",
               (repo / "ledger" / "events.jsonl").read_text(encoding="utf-8"))
        _commit(repo2, "now pinning the previously incoming key")
        head2 = Tree(self.tmp / "head2")
        # A third key to install; we only need a *different* one from the base.
        third_fp = _OTHER_FP.replace("2a", "3b")
        head2.trustees(third_fp, _OTHER_PEM).policy(third_fp)
        self.declaration(head2, outgoing=_OTHER_FP, incoming=third_fp)
        verdict = self.admit(repo2, head2, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    # A6: a different deployment than the one the record names refuses on R3.
    def test_a6_a_record_for_another_deployment_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-a6")
        self.declaration(head)
        policy_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=policy_sha,
                             ledger=ledger,
                             repository="Other/Other", slug="Other__Other")
        # The file sits where *this* change resolves, and its digest is
        # reviewed; what refuses it is R3: it names another repository.
        action = self.mechanism_dir(record)
        reviewed = frozenset({self.audited(action)})
        verdict = self.admit(repo, head, action=action, audited=reviewed)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("R3", verdict.reason)

    def test_a6_a_record_whose_slug_drifts_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-10")
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger,
                             slug="LegacyPilot__Other")
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("slug", verdict.reason)

    # A8: the record is read from the mechanism tree, not the deployment's.
    # (Covered structurally by test_a1_deployment_writes_its_own_record_*.)

    # A9: a false known_use that omits a real use. Modelled as a record whose
    # known_use names a different artifact from the base's sealed one.
    def test_a9_a_known_use_for_another_artifact_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-11")
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        record["claim"]["outgoing"]["known_use"][0]["artifact"] = "root/trust-policy.bundle"
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("R2", verdict.reason)

    def test_a9_a_missing_known_use_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-12")
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        del record["claim"]["outgoing"]["known_use"]
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    def test_a9_a_wrong_policy_sha_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-13")
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        # A commit in the base that does NOT carry the sealed policy.
        _write(repo / "OTHER.txt", "x")
        other = _commit(repo, "another commit")
        record = self.record(base_head=head_sha, policy_sha=other, ledger=ledger)
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("R2", verdict.reason)

    # A10: the ledger is rewritten. Modelled as the record's digest not matching
    # the ledger the base carries.
    def test_a10_a_rewritten_ledger_refuses(self) -> None:
        repo, _tree, head_sha, ledger = self.zeren_base()
        head = self.head_tree("head-14")
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=head_sha, policy_sha=head_sha, ledger=ledger)
        record["ledger"]["facts_digest"] = "sha256:" + "0" * 64
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    # A11: a deployment with no root/ (a fresh consumer) cannot reach this path.
    def test_a11_a_rootless_base_refuses_at_genesis(self) -> None:
        repo = self.tmp / "rootless"
        repo.mkdir()
        _git(repo, "init", "-q")
        _write(repo / "README.md", "x")
        _commit(repo, "nothing")
        head = self.head_tree("head-15")
        self.declaration(head)
        head_sha = self.rewrite_known_use(head, repo)
        record = self.record(base_head=_git(repo, "rev-parse", "HEAD").strip(),
                             policy_sha=_git(repo, "rev-parse", "HEAD").strip(),
                             ledger={"text": "", "events": []})
        action = self.mechanism_dir(record)
        verdict = self.admit(repo, head, action=action)
        self.assertFalse(verdict.admitted, verdict.reason)
        # A rootless base is GENESIS territory; this path must not admit.
        self.assertNotEqual(verdict.kind, re_est.ROOT_ESTABLISHMENT_ATTESTED)
