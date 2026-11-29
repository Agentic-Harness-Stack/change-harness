"""Behavioural tests for ``ch onboard`` (steps 2-4 of the new-adopter path).

Every test runs the real CLI in a subprocess against a throwaway tree, because
the command's contract is what a fresh adopter sees: the stage list it prints,
the files it writes, and the fact that a second run writes nothing. Asserting on
a helper's return value would pass even if the parser never reached it.

The suite covers both directions of the idempotency probe: a run must report
``skipped`` when the work is done (the tests here) and must report and write when
it is not (which a deleted probe would regress into a re-copy that these tests
catch, since the second run would then report ``applied``).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CASES = Path(__file__).resolve().parent / "test_onboard_cases.py"

SCAFFOLDED = {
    "root/apps.yaml",
    "root/authority.yaml",
    "root/gates.lock",
    "root/seat-registry.example.json",
    "root/standing-grants.example.json",
    "root/trustees.yaml",
    "profiles/change-harness.json",
}


def cli(root: Path, argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "change_harness.cli", *argv],
        cwd=root,
        capture_output=True,
        text=True,
        env=dict(os.environ),
    )


def files(root: Path) -> set[str]:
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.parts
    }


class OnboardCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(
            ["git", "remote", "add", "origin", "https://github.com/acme/doc-harness.git"],
            cwd=self.root,
            check=True,
        )

    def onboard(self, *argv: str) -> subprocess.CompletedProcess[str]:
        return cli(self.root, ["onboard", *argv])

    def document(self, process: subprocess.CompletedProcess[str]) -> dict:
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        return json.loads(process.stdout)

    def document_with(self, expect: int, process: subprocess.CompletedProcess[str]) -> dict:
        """Parse the JSON even when the run is expected to report a failure.

        Only a genuine failure (a stage that could not complete) exits non-zero.
        A plan on a fresh tree has no profile only because nothing has been
        written yet; that is deferred, not failed, so the default run exits 0.
        This helper is kept for the runs that must still exit 1.
        """
        self.assertEqual(expect, process.returncode, process.stdout + process.stderr)
        return json.loads(process.stdout)
    def stage(self, document: dict, name: str) -> dict:
        for stage in document["stages"]:
            if stage["name"] == name:
                return stage
        raise AssertionError(f"no stage {name!r} in {document['stages']}")

    # -- plan is the default and writes nothing ---------------------------
    def test_plan_is_default_and_writes_nothing(self) -> None:
        before = files(self.root)
        # The default plan on a brand-new tree is the first command an adopter
        # runs, so it must succeed: nothing has failed, work is merely deferred.
        document = self.document(self.onboard("--json"))
        self.assertEqual(document["mode"], "plan")
        self.assertTrue(document["ok"], document["errors"])
        self.assertEqual(document["errors"], [])
        self.assertEqual(files(self.root), before)
        scaffold = self.stage(document, "root-scaffold")
        self.assertEqual(scaffold["action"], "planned")
        self.assertEqual(set(scaffold["files"]), SCAFFOLDED - {"profiles/change-harness.json"})
        profile = self.stage(document, "profile")
        self.assertEqual(profile["action"], "planned")
        self.assertEqual(profile["files"], ["profiles/change-harness.json"])
        # The readiness stage cannot decide a tree whose profile does not exist
        # yet; it reports deferred, not blocked, and does not fail the run.
        readiness = self.stage(document, "readiness")
        self.assertEqual(readiness["action"], "planned")
        self.assertIn("deferred", readiness["detail"])
        # No stage that writes or reads readiness may block; the only blocked
        # stages are the report-only audits with nothing to inspect yet.
        blocking = {
            s["name"] for s in document["stages"] if s["action"] == "blocked"
        }
        self.assertLessEqual(blocking, {"placeholders", "policy-bundle"}, blocking)
        # Only writing stages are announced as the plan's write set.
        self.assertEqual(
            set(document["would_write"]),
            SCAFFOLDED,
            "plan must announce exactly the files --apply would create",
        )

    # -- apply writes the scaffold, then a second run is a no-op ----------
    def test_apply_writes_then_reports_every_stage_skipped(self) -> None:
        applied = self.document(self.onboard("--apply", "--json"))
        self.assertEqual(applied["mode"], "apply")
        self.assertTrue(applied["ok"], applied["errors"])
        self.assertEqual(set(applied["written"]), SCAFFOLDED)
        self.assertEqual(files(self.root), SCAFFOLDED)
        self.assertEqual(self.stage(applied, "root-scaffold")["action"], "applied")
        self.assertEqual(self.stage(applied, "profile")["action"], "applied")
        # The readiness stage runs the doctor's local layer and passes.
        self.assertEqual(self.stage(applied, "readiness")["action"], "skipped")
        self.assertIn("local readiness PASS", self.stage(applied, "readiness")["detail"])
        # The profile now exists, so a later plan is clean too (readiness runs,
        # not deferred): the only work left is the offline placeholder filling.
        later_plan = self.document(self.onboard("--json"))
        self.assertTrue(later_plan["ok"], later_plan["errors"])
        self.assertNotEqual(
            self.stage(later_plan, "readiness")["action"], "planned"
        )

        snapshot = {name: (self.root / name).read_bytes() for name in SCAFFOLDED}
        again = self.document(self.onboard("--apply", "--json"))
        self.assertTrue(again["ok"], again["errors"])
        self.assertEqual(again["written"], [], "a second apply must not write")
        self.assertEqual(self.stage(again, "root-scaffold")["action"], "skipped")
        self.assertEqual(self.stage(again, "profile")["action"], "skipped")
        # Byte-identical: the retry must not re-render the profile or the root.
        self.assertEqual(
            snapshot, {name: (self.root / name).read_bytes() for name in SCAFFOLDED}
        )

        # And plan mode after apply says it would write nothing as well.
        plan = self.document(self.onboard("--json"))
        self.assertEqual(plan["would_write"], [])
        self.assertEqual(self.stage(plan, "root-scaffold")["action"], "skipped")
        self.assertEqual(self.stage(plan, "profile")["action"], "skipped")

    # -- the placeholder audit names what still needs a human -------------
    def test_placeholder_audit_lists_open_tokens_without_writing(self) -> None:
        document = self.document(self.onboard("--apply", "--json"))
        audit = self.stage(document, "placeholders")
        self.assertEqual(audit["action"], "planned")
        self.assertIn("root/trustees.yaml:REPLACE_WITH_YOUR_TRUSTEE_ID", document["open"])
        self.assertIn("root/gates.lock:REPLACE_WITH_ROOT_FINGERPRINT", document["open"])
        # The audit is report-only: it must not appear in the written set.
        self.assertEqual(set(document["written"]), SCAFFOLDED)
        self.assertTrue(
            any("fill the open placeholders" in action for action in document["next"]),
            document["next"],
        )

    # -- a filled tree stops asking --------------------------------------
    def test_filled_placeholders_and_bundle_are_reported_done(self) -> None:
        self.document(self.onboard("--apply", "--json"))
        subprocess.run([sys.executable, str(CASES), "fill", str(self.root)], check=True)
        document = self.document(self.onboard("--json"))
        self.assertEqual(self.stage(document, "placeholders")["action"], "skipped")
        self.assertEqual(
            self.stage(document, "placeholders")["detail"], "no placeholders remain"
        )
        self.assertIn("sidecar bundle present", self.stage(document, "policy-bundle")["detail"])

    # -- a policy without a bundle says so -------------------------------
    def test_policy_without_sidecar_bundle_is_reported_not_signed(self) -> None:
        self.document(self.onboard("--apply", "--json"))
        subprocess.run(
            [sys.executable, str(CASES), "fill", str(self.root), "--no-bundle"], check=True
        )
        document = self.document(self.onboard("--json"))
        bundle = self.stage(document, "policy-bundle")
        self.assertEqual(bundle["action"], "planned")
        self.assertIn("ch root sign", bundle["detail"])

    # -- this deployment's own tree is refused ---------------------------
    def test_self_hosted_tree_is_refused(self) -> None:
        (self.root / "root").mkdir()
        (self.root / "root" / "self-hosted.json").write_text(
            json.dumps({"schema": "change-harness/self-hosted/v0.1", "kind": "deployment"}),
            encoding="utf-8",
        )
        process = self.onboard("--apply", "--json")
        self.assertEqual(process.returncode, 1, process.stderr)
        document = json.loads(process.stdout)
        self.assertFalse(document["ok"])
        self.assertEqual(document["refused"], "root/self-hosted.json")
        self.assertIn("deployment instance", " ".join(document["errors"]))
        self.assertEqual(document["stages"], [])
        self.assertFalse((self.root / "profiles").exists())

    def test_missing_repo_refuses_to_guess(self) -> None:
        subprocess.run(
            ["git", "remote", "remove", "origin"], cwd=self.root, check=True
        )
        process = self.onboard("--json")
        self.assertEqual(process.returncode, 2)
        self.assertIn("cannot infer --repo", process.stderr)

    # -- the deferral is plan-only; --apply must still fail ------------------
    def test_readiness_still_fails_under_apply_on_a_missing_profile(self) -> None:
        """A missing profile is deferred only when the run does not write.

        The plan deferral must not leak into ``--apply``: there, a missing
        profile is the very failure ``--apply`` exists to fix, so the readiness
        stage still counts it as a hard failure. Asserted on ``stage_doctor``
        directly so the invariant is pinned without depending on an artificial
        unwritable path.
        """
        from change_harness import onboard as onboard_module

        self.assertFalse(onboard_module.profile_path(self.root).is_file())
        stage, failed = onboard_module.stage_doctor(
            self.root, "acme/widget-engine", strict=False, apply=True
        )
        self.assertTrue(failed, "under --apply a missing profile must fail")
        self.assertEqual(stage.action, "blocked")
        self.assertIn("profile is missing", stage.detail)

        # And plan mode on the same tree defers instead of failing.
        plan_stage, plan_failed = onboard_module.stage_doctor(
            self.root, "acme/widget-engine", strict=False, apply=False
        )
        self.assertFalse(plan_failed, "in plan mode a missing profile is deferred")
        self.assertEqual(plan_stage.action, "planned")
        self.assertIn("deferred", plan_stage.detail)

    # -- the doctor FAIL is surfaced, not swallowed ----------------------
    def test_local_readiness_failure_blocks_the_run(self) -> None:
        self.document(self.onboard("--apply", "--json"))
        profile = self.root / "profiles" / "change-harness.json"
        payload = json.loads(profile.read_text(encoding="utf-8"))
        del payload["phases"]["tests"]
        profile.write_text(json.dumps(payload), encoding="utf-8")
        process = self.onboard("--json")
        self.assertEqual(process.returncode, 1)
        document = json.loads(process.stdout)
        readiness = self.stage(document, "readiness")
        self.assertEqual(readiness["action"], "blocked")
        self.assertIn("local readiness FAIL", readiness["detail"])
        self.assertTrue(any("readiness FAIL" in error for error in document["errors"]))


if __name__ == "__main__":
    unittest.main()
