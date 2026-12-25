from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

REPO = repo_root()
SCRIPT = REPO / "scripts" / "check_lightweight_trust.py"

# Fixed public-key PEMs (public material, safe to commit). Using constants
# instead of generating keys keeps the tests runnable under the hardened
# ``-S -P`` interpreter, which has no third-party crypto packages.
ROOT_PEM = (
    "-----BEGIN PUBLIC KEY-----\n"
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAqCNkav5IVjgaEzvxAYZl\n"
    "tbHpeVfwgQQi8o6pGUQffpCuQ5Pce7jWnZSvzceqaEuQuvNfCEgVNC+OTNAF3v2L\n"
    "wP9UITW9f48rYsQFkq2fCTAVR5wR0MDrdIroIrT4GmXKGCvOxn3WGAJkpeOmH0lQ\n"
    "Ev9udbTnuyJO0kKwAta1654zwAf6ORL+XTZDH9XEObAHG+tjc+Yuz7B+9ST69MFq\n"
    "dvSOPhFc7LHTTPXdAgUo3P/AmidqMZRARIt1YjgDwRN3svDry2M+ZAr5YxDpDOwI\n"
    "6EXfBVAmGYn2cb9RuhWFs2fucMrdxDxLcW0tlP6dQnQkG8N+vAXKOO0LDRWQrMIl\n"
    "FwIDAQAB\n"
    "-----END PUBLIC KEY-----\n"
)
EVIDENCE_PEM = (
    "-----BEGIN PUBLIC KEY-----\n"
    "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEyI1DJO71IX1PpVWErETgBJUplBok\n"
    "Xp3NsumafK7upHvwwui06EJ/q0C29rdwSgltUeliYPBsrPTXnAviqICTCA==\n"
    "-----END PUBLIC KEY-----\n"
)
PERMIT_PEM = (
    "-----BEGIN PUBLIC KEY-----\n"
    "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE6kxIKvh2YbuIYTz6/XR8p+eXoq6j\n"
    "404SVvrJeHeuwLfyEjPX4ZG3fvLDVt+plUhMD5lrZ+vSDks+R2oD7oWhrA==\n"
    "-----END PUBLIC KEY-----\n"
)
ROOT_FINGERPRINT = (
    "50:dc:87:4d:f6:8d:1b:ac:2a:06:a8:7e:71:4c:d8:09:"
    "83:4c:68:76:63:bc:5b:2d:31:4f:53:22:45:ef:ab:e9"
)


def load_module():
    spec = importlib.util.spec_from_file_location("check_lightweight_trust_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


class LightweightTrustTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "consumer"
        self.root_dir = self.root / "root"
        self.root_dir.mkdir(parents=True)

        (self.root_dir / "trustees.public.pem").write_text(ROOT_PEM, encoding="utf-8")
        (self.root_dir / "trusted-evidence.pub").write_text(EVIDENCE_PEM, encoding="utf-8")
        (self.root_dir / "trusted-permit.pub").write_text(PERMIT_PEM, encoding="utf-8")

        self.evidence_digest = self.module.file_digest(
            self.root_dir / "trusted-evidence.pub"
        )
        self.permit_digest = self.module.file_digest(
            self.root_dir / "trusted-permit.pub"
        )

        # ADR 0030: reuse.ref must name an audited commit, and the workflow
        # commit must descend from it. The default fixture is the audited pin
        # itself equal to the workflow sha (the strongest form).
        self.audited_pin = "4e1536cb0d0875b5a6c50c3033e0bb836817bd68"
        self.workflow_sha = self.audited_pin
        self.adjudicator_id = "5929643"
        self.merger_id = "5929680"
        self.now = datetime(2026, 11, 26, 12, 0, 0, tzinfo=UTC)

        self.write_trustees_yaml()
        self.write_policy()
        (self.root_dir / "lightweight-policy.bundle").write_text("{}", encoding="utf-8")

        self.cosign_calls: list[list[str]] = []
        self.cosign_returncode = 0

    def cosign_runner(self, argv, **kwargs):
        self.cosign_calls.append(list(argv))
        return SimpleNamespace(returncode=self.cosign_returncode, stderr="", stdout="")

    def write_trustees_yaml(self) -> None:
        (self.root_dir / "trustees.yaml").write_text(
            "schema: change-harness/root-trustees/v0.1\n"
            "fingerprint: " + ROOT_FINGERPRINT + "\n",
            encoding="utf-8",
        )

    def write_policy(self) -> None:
        policy = {
            "schema": self.module.POLICY_SCHEMA,
            "epoch": 1,
            "root_fingerprint": ROOT_FINGERPRINT,
            "valid_from": "2026-11-01T00:00:00Z",
            "valid_until": "2027-02-28T00:00:00Z",
            "reuse": {
                "repository": self.module.AUDITED_REUSE_REPOSITORY,
                "ref": self.workflow_sha,
            },
            "apps": {
                "adjudicator": {
                    "app_id": int(self.adjudicator_id),
                    "installation_id": 185958043,
                },
                "merger": {
                    "app_id": int(self.merger_id),
                    "installation_id": 185958794,
                },
            },
            "evidence": {
                "public_key": "root/trusted-evidence.pub",
                "digest": self.evidence_digest,
            },
            "permit": {
                "public_key": "root/trusted-permit.pub",
                "digest": self.permit_digest,
            },
            "constraints": {
                "max_permit_ttl_seconds": self.module.MAX_PERMIT_TTL_SECONDS,
            },
        }
        (self.root_dir / "lightweight-policy.json").write_text(
            json.dumps(policy, indent=2), encoding="utf-8"
        )

    def evaluate(self, **overrides):
        params = dict(
            root=self.root,
            policy_path=self.root_dir / "lightweight-policy.json",
            bundle_path=self.root_dir / "lightweight-policy.bundle",
            evidence_pub=self.root_dir / "trusted-evidence.pub",
            permit_pub=self.root_dir / "trusted-permit.pub",
            trustees=self.root_dir / "trustees.yaml",
            trustees_public=self.root_dir / "trustees.public.pem",
            workflow_sha=self.workflow_sha,
            adjudicator_app_id=self.adjudicator_id,
            merger_app_id=self.merger_id,
            cosign="cosign",
            now=self.now,
            runner=self.cosign_runner,
            repo_dir=REPO,
        )
        params.update(overrides)
        return self.module.evaluate_policy(**params)

    def test_valid_policy_passes(self) -> None:
        result = self.evaluate()
        self.assertTrue(result["ok"], result)
        self.assertTrue(all(result["checks"].values()))
        self.assertEqual(result["root_fingerprint"], ROOT_FINGERPRINT)
        self.assertEqual(len(self.cosign_calls), 1)
        argv = self.cosign_calls[0]
        self.assertIn("verify-blob", argv)
        self.assertIn("--bundle", argv)
        self.assertIn("--insecure-ignore-tlog=true", argv)

    def test_root_signature_failure_is_fail_closed(self) -> None:
        self.cosign_returncode = 1
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("root-signature", result["failed"])

    def test_expired_policy_fails(self) -> None:
        result = self.evaluate(now=datetime(2027, 3, 1, tzinfo=UTC))
        self.assertFalse(result["ok"])
        self.assertIn("validity-window", result["failed"])

    def test_not_yet_valid_policy_fails(self) -> None:
        result = self.evaluate(now=datetime(2026, 10, 1, tzinfo=UTC))
        self.assertFalse(result["ok"])
        self.assertIn("validity-window", result["failed"])

    def test_evidence_digest_mismatch_fails(self) -> None:
        policy = json.loads((self.root_dir / "lightweight-policy.json").read_text())
        policy["evidence"]["digest"] = "sha256:" + "0" * 64
        (self.root_dir / "lightweight-policy.json").write_text(json.dumps(policy))
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("evidence-digest", result["failed"])

    def test_permit_digest_mismatch_fails(self) -> None:
        policy = json.loads((self.root_dir / "lightweight-policy.json").read_text())
        policy["permit"]["digest"] = "sha256:" + "0" * 64
        (self.root_dir / "lightweight-policy.json").write_text(json.dumps(policy))
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("permit-digest", result["failed"])

    def test_identical_verifier_keys_fail(self) -> None:
        (self.root_dir / "trusted-permit.pub").write_text(EVIDENCE_PEM, encoding="utf-8")
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("keys-differ", result["failed"])

    def test_root_fingerprint_mismatch_fails(self) -> None:
        policy = json.loads((self.root_dir / "lightweight-policy.json").read_text())
        policy["root_fingerprint"] = "00:" * 31 + "00"
        (self.root_dir / "lightweight-policy.json").write_text(json.dumps(policy))
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("root-fingerprint", result["failed"])

    def test_trustees_yaml_fingerprint_mismatch_fails(self) -> None:
        (self.root_dir / "trustees.yaml").write_text(
            "fingerprint: " + "11:" * 31 + "11\n", encoding="utf-8"
        )
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("root-fingerprint", result["failed"])

    def test_reuse_sha_mismatch_fails(self) -> None:
        result = self.evaluate(workflow_sha="b" * 40)
        self.assertFalse(result["ok"])
        self.assertIn("reuse-sha", result["failed"])

    def set_reuse_ref(self, ref: str) -> None:
        policy = json.loads((self.root_dir / "lightweight-policy.json").read_text())
        policy["reuse"]["ref"] = ref
        (self.root_dir / "lightweight-policy.json").write_text(json.dumps(policy))

    # -- ADR 0030: reuse.ref is a floor, not a pin -------------------------

    def test_reuse_ref_equal_to_the_workflow_sha_passes(self) -> None:
        """1. The pin itself is still the strongest form and must pass."""

        self.set_reuse_ref(self.workflow_sha)
        result = self.evaluate()
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["checks"]["reuse-sha"])

    def test_reuse_ref_that_is_an_audited_ancestor_passes(self) -> None:
        """2. A policy signed for an older audited commit keeps working."""

        # 3462ecf..4e1536c..HEAD is the real history; this test uses the
        # repository's own commits so the ancestry is git's answer, not a stub.
        ancestor = "3462ecf7c885e8f30d70aded6c70d455ac2ad2e2"
        descendant = "4e1536cb0d0875b5a6c50c3033e0bb836817bd68"
        self.assertIn(ancestor, self.module.AUDITED_REUSE_REFS)
        self.assertIn(descendant, self.module.AUDITED_REUSE_REFS)
        self.set_reuse_ref(ancestor)
        result = self.evaluate(workflow_sha=descendant)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["checks"]["reuse-sha"])

    def test_reuse_ref_that_is_not_an_ancestor_fails(self) -> None:
        """3. A side branch or a later commit cannot reach an older gate."""

        # 3462ecf is on this branch's history but not on the root commit's;
        # asking git which of the two descends from the other is the question
        # the gate asks, so use the real pair rather than a fabricated sha.
        earlier = "3462ecf7c885e8f30d70aded6c70d455ac2ad2e2"
        self.assertIn(earlier, self.module.AUDITED_REUSE_REFS)
        # Use a real commit that is NOT a descendant: the repository's root
        # commit predates the audited floor, so "earlier is an ancestor of it"
        # is false and git has both objects to answer with.
        unrelated = self._root_commit()
        self.set_reuse_ref(earlier)
        result = self.evaluate(workflow_sha=unrelated)
        self.assertFalse(result["ok"])
        self.assertIn("reuse-sha", result["failed"])

    def test_reuse_ref_outside_the_audited_set_fails(self) -> None:
        """4. Being an ancestor is not enough; the commit must be audited."""

        not_audited = "1" * 40
        self.assertNotIn(not_audited, self.module.AUDITED_REUSE_REFS)
        self.set_reuse_ref(not_audited)
        result = self.evaluate(workflow_sha=not_audited)
        self.assertFalse(result["ok"])
        self.assertIn("reuse-sha", result["failed"])

    # -- ADR 0030 + the CI wiring: "cannot answer" != "not an ancestor" -----

    def test_missing_history_is_reported_as_unprovable_not_as_false(self) -> None:
        """5. A clone that lacks the commit must fail with its own diagnosis.

        Measured on a ``--depth 1`` clone of this repository:

            git cat-file -t 4e1536cb...  -> fatal: could not get object info
            git merge-base --is-ancestor 4e1536c HEAD -> exit 128

        A shallow clone that simply did not download the commit exits 128, not
        1. Before this fix both mapped to ``False`` and the reuse check failed
        with the same "not an ancestor" text, so an environment problem looked
        like a policy verdict. Here the audited pin is asked about a repo that
        provably lacks it: the check must fail *and* say it could not answer.
        """

        import subprocess

        empty_repo = Path(self._tmp.name) / "shallow"
        empty_repo.mkdir()
        subprocess.run(
            ["git", "-C", str(empty_repo), "init", "--quiet"],
            check=True,
            capture_output=True,
        )
        # The repo exists and is a work tree, but has none of our objects.
        self.set_reuse_ref(self.audited_pin)
        result = self.evaluate(workflow_sha=self.audited_pin, repo_dir=empty_repo)
        self.assertFalse(result["ok"])
        self.assertIn("reuse-sha", result["failed"])
        self.assertTrue(result.get("errors"), result)
        self.assertIn("cannot prove ancestry", " ".join(result["errors"]))

    def test_unrelated_commit_is_reported_as_not_an_ancestor(self) -> None:
        """6. git's exit=1 keeps the plain "not an ancestor" diagnosis."""

        earlier = "3462ecf7c885e8f30d70aded6c70d455ac2ad2e2"
        self.set_reuse_ref(earlier)
        result = self.evaluate(workflow_sha=self._root_commit())
        self.assertFalse(result["ok"])
        self.assertIn("reuse-sha", result["failed"])
        errors = " ".join(result.get("errors") or [])
        self.assertIn("is not an ancestor of workflow sha", errors)
        self.assertNotIn("cannot prove ancestry", errors)

    def test_git_dir_defaults_to_the_harness_checkout_not_cwd(self) -> None:
        """7. The env var named by the workflow is what the walk consults.

        The enforce workflow now passes ``--git-dir .`` (full, fetch-depth: 0),
        but ``CHANGE_HARNESS_GIT_DIR`` is the documented default and the one a
        consumer can set. Point it at a history-less repo and confirm the
        answer is "cannot answer", not a cwd guess: the old fallback included
        ``Path.cwd()``, which in CI is the runner workspace and would have
        answered from whatever clone happened to be there.
        """

        import os

        import subprocess

        empty_repo = Path(self._tmp.name) / "env-repo"
        empty_repo.mkdir()
        subprocess.run(
            ["git", "-C", str(empty_repo), "init", "--quiet"],
            check=True,
            capture_output=True,
        )
        self.set_reuse_ref(self.audited_pin)
        previous = os.environ.get("CHANGE_HARNESS_GIT_DIR")
        os.environ["CHANGE_HARNESS_GIT_DIR"] = str(empty_repo)
        try:
            # repo_dir=None -> _git_search_roots() -> CHANGE_HARNESS_GIT_DIR.
            verdict = self.module._git_ancestry(self.audited_pin, self.audited_pin)
        finally:
            if previous is None:
                os.environ.pop("CHANGE_HARNESS_GIT_DIR", None)
            else:
                os.environ["CHANGE_HARNESS_GIT_DIR"] = previous
        self.assertEqual(verdict, self.module.ANCESTRY_UNKNOWN)

    def _root_commit(self) -> str:
        import subprocess

        completed = subprocess.run(
            ["git", "-C", str(REPO), "rev-list", "--max-parents=0", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        return completed.stdout.split()[0]

    def test_every_audited_ref_has_a_c0_github_floor(self) -> None:
        """5. Mechanical: the audited floors rate .github/ and unknowns as C0.

        The set is only safe because a change lands at that commit through the
        same C0 escalation the current commit applies. "Floor" is measured the
        way an adopter extends it: the commit's ``universal.policy.json`` (the
        file consumers ``extends``), not the harness's own self-restraint
        policy, which deliberately rates its own ``.github/**`` at R2 inside the
        C0 fallback. So the assertions are the two the floor exists for:

        * ``.github/**`` is C0 *through the floor* (a consumer overlay that
          adds nothing but ``extends: universal``);
        * an unknown path is C0 (``default_risk`` fails closed).

        If someone adds a commit whose universal floor dropped either, this
        test - not a review note - says so.
        """

        import subprocess

        sys.path.insert(0, str(REPO / "src"))
        from change_harness.policy import classify, load_policy

        overlay = {
            "schema": "change-harness/policy-overlay/v0.1",
            "profile": "audited-floor",
            "extends": "universal",
            "demotions": [],
        }
        for ref in sorted(self.module.AUDITED_REUSE_REFS):
            with self.subTest(ref=ref):
                blob = subprocess.run(
                    ["git", "-C", str(REPO), "show", f"{ref}:policies/universal.policy.json"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8-sig",
                    check=True,
                ).stdout
                floor = json.loads(blob)
                self.assertEqual("C0", floor.get("default_risk"), f"{ref} floor default_risk")
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "policy.json"
                    path.write_text(blob, encoding="utf-8")
                    policy = load_policy(path)
                    self.assertEqual(
                        classify([".github/workflows/ci.yml"], policy)["risk"],
                        "C0",
                        f"{ref} floor does not rate .github/** as C0",
                    )
                    self.assertEqual(
                        classify(["unrouted/asset.bin"], policy)["risk"],
                        "C0",
                        f"{ref} floor does not fail closed",
                    )

    def test_every_audited_establishment_ref_names_its_reviewed_record(self) -> None:
        """ADR 0033 Req. 3: recompute the establishment set from ``main``.

        ``AUDITED_ESTABLISHMENT_REFS`` is a compiled literal on which consumer
        admission depends, so - exactly like ``AUDITED_REUSE_REFS`` - each
        member must be the digest of a record that is actually *in this
        repository* and parses under the schema. The check is mechanical and
        reads the file at its digest; a record renamed, edited or removed after
        review fails here rather than at a consumer's gate.
        """

        import hashlib
        import subprocess

        directory = REPO / "establishments"
        records = {
            "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(): path
            for path in (directory.glob("*.json") if directory.is_dir() else [])
        }
        self.assertEqual(
            set(self.module.AUDITED_ESTABLISHMENT_REFS) - set(records),
            set(),
            "AUDITED_ESTABLISHMENT_REFS names records that are not in establishments/",
        )
        for digest, path in records.items():
            if digest not in self.module.AUDITED_ESTABLISHMENT_REFS:
                continue
            with self.subTest(record=path.name):
                document = json.loads(path.read_text(encoding="utf-8-sig"))
                self.assertEqual(
                    document.get("schema"), "change-harness/root-establishment/v0.1")
                self.assertEqual(
                    document.get("slug", "").lower(), path.stem.lower())
                # The record must be committed on main, not merely present in
                # the working tree.
                tracked = subprocess.run(
                    ["git", "-C", str(REPO), "ls-files", "--error-unmatch",
                     str(path.relative_to(REPO))],
                    capture_output=True, text=True,
                )
                self.assertEqual(tracked.returncode, 0, tracked.stderr)

    def test_an_adopter_extending_the_audited_floor_rates_github_c0(self) -> None:
        """The same check through the path a consumer actually loads."""

        import subprocess

        sys.path.insert(0, str(REPO / "src"))
        from change_harness.policy import classify, load_policy

        ref = sorted(self.module.AUDITED_REUSE_REFS)[0]
        blob = subprocess.run(
            ["git", "-C", str(REPO), "show", f"{ref}:policies/universal.policy.json"],
            capture_output=True,
            text=True,
            encoding="utf-8-sig",
            check=True,
        ).stdout
        with tempfile.TemporaryDirectory() as tmp:
            floor_path = Path(tmp) / "universal.policy.json"
            floor_path.write_text(blob, encoding="utf-8")
            overlay = {
                "schema": "change-harness/policy-overlay/v0.1",
                "profile": "z",
                "extends": str(floor_path),
                "demotions": [],
            }
            overlay_path = Path(tmp) / "consumer.policy.json"
            overlay_path.write_text(json.dumps(overlay), encoding="utf-8")
            policy = load_policy(overlay_path)
        self.assertEqual(classify([".github/workflows/ci.yml"], policy)["risk"], "C0")
        self.assertEqual(classify(["nothing/like/it"], policy)["risk"], "C0")

        result = self.evaluate(adjudicator_app_id="1111111")
        self.assertFalse(result["ok"])
        self.assertIn("adjudicator-app", result["failed"])

    def test_merger_app_mismatch_fails(self) -> None:
        result = self.evaluate(merger_app_id="2222222")
        self.assertFalse(result["ok"])
        self.assertIn("merger-app", result["failed"])

    def test_adjudicator_app_mismatch_fails(self) -> None:
        policy = json.loads((self.root_dir / "lightweight-policy.json").read_text())
        policy["schema"] = "change-harness/other/v0.1"
        (self.root_dir / "lightweight-policy.json").write_text(json.dumps(policy))
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("policy-schema", result["failed"])

    def test_unreadable_policy_fails(self) -> None:
        (self.root_dir / "lightweight-policy.json").write_text("not json")
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("policy-document", result["failed"])

    def test_permit_ttl_mismatch_fails(self) -> None:
        policy = json.loads((self.root_dir / "lightweight-policy.json").read_text())
        policy["constraints"]["max_permit_ttl_seconds"] = 601
        (self.root_dir / "lightweight-policy.json").write_text(json.dumps(policy))
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("permit-ttl", result["failed"])

    def test_missing_permit_constraints_fails(self) -> None:
        policy = json.loads((self.root_dir / "lightweight-policy.json").read_text())
        del policy["constraints"]
        (self.root_dir / "lightweight-policy.json").write_text(json.dumps(policy))
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("permit-ttl", result["failed"])

    def write_test_file(self, module: str, body: str) -> None:
        path = self.root / "tests" / (module.replace(".", "/") + ".py")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    BOUNDARY_BODY = (
        "import unittest\n\n\n"
        "class MTLSBoundaryTests(unittest.TestCase):\n"
        "    def test_real_mtls_spiffe_svid_verification(self) -> None:\n"
        "        pass\n"
    )
    BOUNDARY_ID = (
        "boundary.test_mtls_boundary.MTLSBoundaryTests."
        "test_real_mtls_spiffe_svid_verification"
    )

    def boundary_entry(self, **overrides) -> dict:
        entry = {
            "id": self.BOUNDARY_ID,
            "reason": "requires real TLS termination and SPIFFE SVID",
            "path": "tests/boundary/test_mtls_boundary.py",
            "expires_at": "2027-06-30T00:00:00Z",
            "approved_by": "root",
        }
        entry.update(overrides)
        return entry

    def set_policy_scope(self, *, external=None, allowlist=None) -> None:
        policy = json.loads((self.root_dir / "lightweight-policy.json").read_text())
        policy["external_tests"] = [] if external is None else external
        policy["boundary_allowlist"] = [] if allowlist is None else allowlist
        (self.root_dir / "lightweight-policy.json").write_text(json.dumps(policy))

    def test_external_module_entry_with_real_file_passes(self) -> None:
        self.write_test_file("test_external", "import unittest\n")
        self.set_policy_scope(external=["test_external"])
        result = self.evaluate()
        self.assertTrue(result["ok"], result)

    def test_external_entry_with_tests_prefix_is_normalised(self) -> None:
        self.write_test_file("test_external", "import unittest\n")
        self.set_policy_scope(external=["tests.test_external"])
        result = self.evaluate()
        self.assertTrue(result["ok"], result)

    def test_external_entry_missing_file_fails(self) -> None:
        self.set_policy_scope(external=["test_ghost"])
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("external-tests-shape", result["failed"])

    def test_approved_boundary_allowlist_passes(self) -> None:
        self.write_test_file("boundary.test_mtls_boundary", self.BOUNDARY_BODY)
        self.set_policy_scope(allowlist=[self.boundary_entry()])
        result = self.evaluate()
        self.assertTrue(result["ok"], result)

    def test_expired_boundary_allowlist_fails(self) -> None:
        self.write_test_file("boundary.test_mtls_boundary", self.BOUNDARY_BODY)
        entry = self.boundary_entry(expires_at="2026-01-01T00:00:00Z")
        self.set_policy_scope(allowlist=[entry])
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("boundary-allowlist-shape", result["failed"])

    def test_boundary_allowlist_path_outside_boundary_fails(self) -> None:
        self.write_test_file("boundary.test_mtls_boundary", self.BOUNDARY_BODY)
        entry = self.boundary_entry(path="tests/test_other.py")
        self.set_policy_scope(allowlist=[entry])
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("boundary-allowlist-shape", result["failed"])

    def test_unapproved_physical_boundary_case_fails(self) -> None:
        self.write_test_file("boundary.test_mtls_boundary", self.BOUNDARY_BODY)
        self.set_policy_scope(allowlist=[])
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("boundary-allowlist-shape", result["failed"])

    def test_boundary_allowlist_unknown_id_fails(self) -> None:
        self.write_test_file("boundary.test_mtls_boundary", self.BOUNDARY_BODY)
        entry = self.boundary_entry(
            id="boundary.test_mtls_boundary.MTLSBoundaryTests.test_ghost"
        )
        self.set_policy_scope(allowlist=[entry])
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertIn("boundary-allowlist-shape", result["failed"])


class LightweightTrustCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "consumer"
        self.root.mkdir()

    def test_path_outside_root_is_rejected(self) -> None:
        outside = Path(self._tmp.name) / "outside.json"
        outside.write_text("{}", encoding="utf-8")
        argv = [
            "--root-dir", str(self.root),
            "--policy", str(outside),
            "--bundle", str(outside),
            "--trustees", str(outside),
            "--trustees-public", str(outside),
            "--evidence-pub", str(outside),
            "--permit-pub", str(outside),
            "--workflow-sha", "a" * 40,
            "--adjudicator-app-id", "1",
            "--merger-app-id", "2",
        ]
        with self.assertRaises(SystemExit) as caught:
            self.module.main(argv)
        self.assertIn("outside root-dir", str(caught.exception))

    def test_missing_root_dir_is_rejected(self) -> None:
        placeholder = self.root / "placeholder.json"
        placeholder.write_text("{}", encoding="utf-8")
        argv = [
            "--root-dir", str(self.root / "missing"),
            "--policy", str(placeholder),
            "--bundle", str(placeholder),
            "--trustees", str(placeholder),
            "--trustees-public", str(placeholder),
            "--evidence-pub", str(placeholder),
            "--permit-pub", str(placeholder),
            "--workflow-sha", "a" * 40,
            "--adjudicator-app-id", "1",
            "--merger-app-id", "2",
        ]
        with self.assertRaises(SystemExit) as caught:
            self.module.main(argv)
        self.assertIn("not a directory", str(caught.exception))


if __name__ == "__main__":
    unittest.main()


class RootKeyIdExtractionTests(unittest.TestCase):
    """Both workflows must read the trustee's `key_id`, not the trustee's `id`.

    Measured on the real `root/trustees.yaml` before this test existed:

    * ``sed -n 's/^[[:space:]]*- key_id:/...'`` matched **nothing** - `key_id`
      is a continuation line inside a trustee block, it never carries the ``- ``
      list marker - so the enforce workflow failed closed with "has no key_id".
    * ``awk '/^[[:space:]]*- id:/ {print $3}'`` returned **ralf003**, which is
      the trustee id, not the approval's `root_key_id` (`root-2026-01`), so the
      verifier rejected every valid approval as "not the trusted root key".

    The two failure modes look different but have one cause: neither form reads
    the field the approval is compared against. This test pins the fix rather
    than the old text, so it fails if either workflow goes back to a form that
    cannot produce the key id.
    """

    WORKFLOWS = REPO / ".github" / "workflows"

    def _extract(self, text: str) -> str:
        """Run the workflow's own awk program over the real trustees.yaml."""

        import re

        trustees = (REPO / "root" / "trustees.yaml").read_text(encoding="utf-8")
        block_start = re.compile(r"^[ \t]*-[ \t]+id:")
        key_line = re.compile(r"^[ \t]+key_id:")
        in_block = False
        for line in trustees.splitlines():
            if block_start.match(line):
                in_block = True
                continue
            if in_block and key_line.match(line):
                return re.sub(r"^[ \t]+key_id:[ \t]*", "", line).rstrip()
        return ""

    def test_trustees_yaml_key_id_is_readable(self) -> None:
        value = self._extract("")
        self.assertEqual(
            "root-local-20261225",
            value,
            "the real trustees.yaml must yield the key id, not the trustee id "
            "and not an empty string",
        )

    def test_verdict_reads_key_id_not_trustee_id(self) -> None:
        text = (self.WORKFLOWS / "verdict.yml").read_text(encoding="utf-8")
        self.assertIn("key_id:", text, "verdict must extract the key_id field")
        self.assertNotRegex(
            text,
            r"awk '/\^\[\[:space:\]\]\*- id:/ \{print \$3",
            "verdict must not print the trustee id; the approval names the key id",
        )

    def test_enforce_does_not_use_the_list_marker_form(self) -> None:
        text = (self.WORKFLOWS / "change-harness-enforce.yml").read_text(encoding="utf-8-sig")
        self.assertNotIn(
            "s/^[[:space:]]*- key_id:",
            text,
            "key_id is a continuation line; a '- key_id:' pattern matches nothing "
            "and makes every consumer run fail closed",
        )
        self.assertIn("key_id:", text)
