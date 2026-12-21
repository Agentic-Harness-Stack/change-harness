from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from change_harness.cli import onboard
from change_harness.local_ui import api
from change_harness.local_ui.workspace import RepoEntry


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


class SetupProgressTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        write(
            self.root / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            "repo: acme/progress\n"
            "mode: shadow\n"
            "layout: lightweight\n"
            "autonomy: R0\n"
            "profile: profiles/r2.json\n",
        )
        write(
            self.root / "profiles" / "r2.json",
            json.dumps(
                {
                    "schema": "change-harness/verification-profile/v0.1",
                    "project": "acme",
                    "phases": {
                        "static": {"command": "true", "timeout": 30},
                        "tests": {"command": "true", "timeout": 30},
                    },
                    "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
                    "risks": {"R0": ["static"], "R1": ["static", "tests"]},
                    "capability": {},
                    "autonomy_ceiling": "R0",
                }
            )
            + "\n",
        )
        self.entry = RepoEntry(
            repo_id="r-progress",
            full_name="acme/progress",
            path=str(self.root),
            display_name="progress",
        )

    def test_configured_custom_profile_is_not_reported_as_missing(self) -> None:
        plan = onboard.run(self.root, apply=False, repo="acme/progress", strict=False)
        writes = list(plan.get("would_write") or [])
        self.assertNotIn("profiles/change-harness.json", writes)

    def test_locally_configured_root_is_pending_verification_not_operator_action(self) -> None:
        write(
            self.root / "root" / "lightweight-policy.json",
            json.dumps({"schema": "change-harness/lightweight-policy/v0.1", "epoch": 1}) + "\n",
        )
        document = api.build_setup(self.entry)
        phases = {phase["id"]: phase for phase in document["phases"]}
        root_task = next(task for task in phases["root"]["tasks"] if task["id"] == "root")
        self.assertEqual(root_task["status"], "pending_verification")
        self.assertEqual(root_task["action"]["kind"], "refresh")
        self.assertEqual(phases["root"]["status"], "pending_verification")
        progress = document["progress"]
        self.assertIn("counts", progress)
        total_tasks = sum(len(phase["tasks"]) for phase in document["phases"])
        self.assertEqual(progress["counts"]["total"], total_tasks)
        self.assertGreater(progress["counts"]["pending_verification"], 0)
        self.assertIsInstance(progress["next_step"], dict)

    def test_setup_progress_picks_earliest_incomplete_phase_before_verify_blockers(self) -> None:
        # Build a synthetic completed prefix with a reviewer action in identity
        # and a blocked verify task; the next step must stay in identity.
        phases = [
            {"id": "prepare", "status": "done", "tasks": [{"id": "detect", "status": "done"}]},
            {
                "id": "identity",
                "status": "doing",
                "tasks": [
                    {"id": "apps", "status": "done"},
                    {"id": "reviewer_primary_reviewer", "status": "needs_operator", "title": "主评审席", "action": {"kind": "terminal", "command": "ch reviewer test"}},
                ],
            },
            {
                "id": "verify",
                "status": "blocked",
                "tasks": [{"id": "rules", "status": "blocked", "title": "rules", "action": {"kind": "terminal", "command": "apply"}}],
            },
        ]
        progress = api._setup_progress(phases, phases[1])
        self.assertEqual(progress["next_step"]["phase_id"], "identity")
        self.assertEqual(progress["next_step"]["task_id"], "reviewer_primary_reviewer")
        self.assertEqual(progress["counts"]["needs_operator"], 1)
        self.assertEqual(progress["counts"]["blocked"], 1)


class ReviewerSelfTestActionTests(unittest.TestCase):
    def test_helper_injects_secrets_only_in_child_env_and_redacts_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "change-harness.yaml", "schema: change-harness/consumer/v0.1\nrepo: acme/demo\n")
            write(
                root / ".change-harness" / "reviewer-plan.json",
                json.dumps(
                    {
                        "schema": "change-harness/reviewer-plan/v0.1",
                        "seats": [
                            {"seat": "primary_reviewer", "provider": "kilo-cloud"},
                        ],
                    }
                ),
            )
            entry = RepoEntry(
                repo_id="r-demo",
                full_name="acme/demo",
                path=str(root),
                display_name="demo",
            )
            secret_value = "sk-test-secret-value"
            private_value = "-----BEGIN PRIVATE KEY-----\ntest\n-----END PRIVATE KEY-----"
            refs = {
                "reviewer/r-demo/primary_reviewer/private-key": private_value,
                "change-harness/provider/kilo-api-key": secret_value,
            }

            class Store:
                def read(self, ref):
                    return refs[ref.name]

            class Keys:
                def reference_for(self, repo_id, seat):
                    class Ref:
                        name = f"reviewer/{repo_id}/{seat}/private-key"
                    return Ref()

            captured = {}

            def fake_run(root_arg, **kwargs):
                captured["root"] = root_arg
                captured.update(kwargs)
                return {
                    "ok": True,
                    "key_id": "abc",
                    "checks": {"findings": True, "attestation": True},
                    "errors": [],
                    "warnings": [],
                    "state_path": ".change-harness/state/reviewer-tests.json",
                }

            with mock.patch.object(api.reviewer_testing, "run_fixture_test", side_effect=fake_run):
                result = api.run_reviewer_self_test(
                    entry,
                    seat="primary_reviewer",
                    secret_store=Store(),
                    reviewer_keys=Keys(),
                    identity_secret_store=Store(),
                    timeout=30,
                )
            self.assertTrue(result["ok"])
            self.assertTrue(result["test_only"])
            self.assertNotIn(secret_value, json.dumps(result))
            self.assertNotIn(private_value, json.dumps(result))
            command = captured["command"]
            self.assertIn("--provider kilo-cloud", command)
            self.assertIn("--signing-backend", command)
            self.assertIn('"$CH_REVIEW_DIFF"', command)
            self.assertNotIn(secret_value, command)
            self.assertNotIn(private_value, command)
            env = captured["environment"]
            self.assertEqual(env["CHANGE_HARNESS_KILO_API_KEY"], secret_value)
            self.assertEqual(
                env["CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_PRIVATE_KEY"],
                private_value,
            )

    def test_helper_fails_closed_without_provider_api_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(
                root / ".change-harness" / "reviewer-plan.json",
                json.dumps(
                    {
                        "seats": [
                            {"seat": "primary_reviewer", "provider": "kilo-cloud"},
                        ]
                    }
                ),
            )
            entry = RepoEntry(repo_id="r-demo", full_name="acme/demo", path=str(root), display_name="demo")

            class Store:
                def read(self, ref):
                    if "private-key" in ref.name:
                        return "key"
                    raise ValueError("missing")

            class Keys:
                def reference_for(self, repo_id, seat):
                    class Ref:
                        name = f"reviewer/{repo_id}/{seat}/private-key"
                    return Ref()

            with self.assertRaises(api.ReviewerVerifyError) as caught:
                api.run_reviewer_self_test(
                    entry,
                    seat="primary_reviewer",
                    secret_store=Store(),
                    reviewer_keys=Keys(),
                    identity_secret_store=Store(),
                )
            self.assertEqual(caught.exception.code, "ui.reviewer.provider_key_missing")


if __name__ == "__main__":
    unittest.main()
