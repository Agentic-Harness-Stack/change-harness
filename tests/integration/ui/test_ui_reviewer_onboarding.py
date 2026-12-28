"""Contract tests for the dual-seat reviewer onboarding UI/API flow."""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from change_harness.local_ui import server as ui_server

ROOT = Path(__file__).resolve().parents[3]
TOKEN = "ui-reviewer-onboarding-token"
REPO_SLUG = "acme/dual-reviewer"
HARNESS_SHA = "a" * 40
CONFIG = (
    "schema: change-harness/consumer/v0.1\n"
    "repo: {repo}\n"
    "mode: shadow\n"
    "layout: lightweight\n"
    "autonomy: R0\n"
    "profile: profiles/change-harness.json\n"
)
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "dual-reviewer",
    "phases": {
        "static": {"command": "true", "timeout": 30},
        "tests": {"command": "true", "timeout": 30},
    },
    "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
    "risks": {"R0": ["static"], "R1": ["static", "tests"]},
    "capability": {},
    "autonomy_ceiling": "R0",
}

PUBLIC_KEY_A = """-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAESldSi/08p2KiXOvKL98SrXU2Qrwf
/Y99bXveujJVfKlHfwxehFQaKu3gZXKcT2YqK0T/2PVM4EklvepYP6vBmQ==
-----END PUBLIC KEY-----
"""
PUBLIC_KEY_B = """-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAETAlcSthvpPfnzUWvDN7GGisUqQLy
7/hbbwFPaftqgcIUk5iGS4KmV2x9zDiuqrbDfpNLCajjIZ5kCW2KJlYPVQ==
-----END PUBLIC KEY-----
"""
PUBLIC_KEY_C = (
    "-----BEGIN PUBLIC KEY-----\n"
    + base64.b64encode(b"\x30" + bytes(range(1, 64))).decode("ascii")
    + "\n-----END PUBLIC KEY-----\n"
)
PRIVATE_KEY = """-----BEGIN PRIVATE KEY-----
MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgsecretmaterial
-----END PRIVATE KEY-----
"""


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def key_id(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def seat(
    name: str,
    *,
    agent: str,
    vendor: str,
    model_family: str,
    framework: str,
    context: str,
) -> dict[str, str]:
    return {
        "seat": name,
        "owner": "acme",
        "agent": agent,
        "principal": f"agent:{agent}",
        "vendor": vendor,
        "model_family": model_family,
        "framework": framework,
        "context": context,
        "execution": "command",
        "signing": "runtime",
    }


def dual_plan(**overrides: object) -> dict:
    value: dict = {
        "schema": "change-harness/reviewer-plan/v0.1",
        "assurance": "dual",
        "reviewer_count": 2,
        "seats": [
            seat(
                "primary_reviewer",
                agent="kilo",
                vendor="kilo-vendor",
                model_family="kilo-model",
                framework="kilo-framework",
                context="kilo-context",
            ),
            seat(
                "adversarial_reviewer",
                agent="workbuddy",
                vendor="workbuddy-vendor",
                model_family="workbuddy-model",
                framework="workbuddy-framework",
                context="workbuddy-context",
            ),
        ],
    }
    value.update(overrides)
    return value


def triple_plan(**overrides: object) -> dict:
    value: dict = {
        "schema": "change-harness/reviewer-plan/v0.1",
        "assurance": "triple",
        "reviewer_count": 3,
        "seats": [
            seat(
                "primary_reviewer",
                agent="primary",
                vendor="v-primary",
                model_family="m-primary",
                framework="f-primary",
                context="c-primary",
            ),
            seat(
                "adversarial_reviewer",
                agent="adversarial",
                vendor="v-adversarial",
                model_family="m-adversarial",
                framework="f-adversarial",
                context="c-adversarial",
            ),
            seat(
                "contracts_reviewer",
                agent="contracts",
                vendor="v-contracts",
                model_family="m-contracts",
                framework="f-contracts",
                context="c-contracts",
            ),
        ],
    }
    value.update(overrides)
    return value


def setup_plan(**overrides: object) -> dict:
    value: dict = {
        "schema": "change-harness/setup-plan/v0.1",
        "repo": REPO_SLUG,
        "root_principal": "human:acme",
        "harness_sha": HARNESS_SHA,
        "profile": "acme-r2",
        "base_ref_check": "base-ref",
        "required_checks": [
            "quality (3.12)",
            "base-ref",
            "change-harness/verdict",
            "change-harness/root-approval",
        ],
        "test_command": "python -m pytest",
        "assurance": "dual",
        "reviewer_count": 2,
        "reviewers": dual_plan()["seats"],
    }
    value.update(overrides)
    return value


class ReviewerOnboardingServerBase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        write(self.root / "change-harness.yaml", CONFIG.format(repo=REPO_SLUG))
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(PROFILE, indent=2, sort_keys=True) + "\n",
        )
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(
            ["git", "config", "user.email", "ui@example.com"], cwd=self.root, check=True
        )
        subprocess.run(
            ["git", "config", "user.name", "UI Test"], cwd=self.root, check=True
        )
        subprocess.run(["git", "add", "."], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=self.root, check=True)
        self.state = Path(self.tmp.name) / "state"
        self.state.mkdir()
        self.server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=self.state / "workspace.json",
        )
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.port = self.server.server_address[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        entry = self.server.workspace.active()
        assert entry is not None
        self.repo_id = entry.repo_id

    def _stop(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=3)

    def request(
        self,
        path: str,
        payload: dict | None = None,
        *,
        origin: str | None = None,
    ) -> tuple[int, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Authorization": f"Bearer {TOKEN}"}
        if payload is None:
            connection.request("GET", path, headers=headers)
        else:
            headers.update(
                {
                    "Content-Type": "application/json",
                    "Origin": origin if origin is not None else self.origin,
                }
            )
            connection.request(
                "POST",
                path,
                body=json.dumps(payload).encode("utf-8"),
                headers=headers,
            )
        response = connection.getresponse()
        body = response.read()
        connection.close()
        return response.status, json.loads(body)

    def preview(
        self,
        plan: dict,
        public_keys: list[dict] | None = None,
        *,
        force: bool = False,
    ) -> tuple[int, dict]:
        return self.request(
            f"/api/v1/repos/{self.repo_id}/actions/reviewers",
            {
                "preview": True,
                "force": force,
                "plan": plan,
                "public_keys": public_keys or [],
            },
        )

    def confirm(
        self,
        plan: dict,
        public_keys: list[dict] | None = None,
        *,
        token: str,
        force: bool = False,
    ) -> tuple[int, dict]:
        return self.request(
            f"/api/v1/repos/{self.repo_id}/actions/reviewers",
            {
                "preview": False,
                "force": force,
                "plan": plan,
                "public_keys": public_keys or [],
                "preview_token": token,
            },
        )

    def preview_and_write(
        self,
        plan: dict,
        public_keys: list[dict] | None = None,
    ) -> tuple[dict, dict]:
        status, preview = self.preview(plan, public_keys)
        self.assertEqual(status, 200, preview)
        status, written = self.confirm(
            plan, public_keys, token=preview["preview_token"]
        )
        self.assertEqual(status, 200, written)
        return preview, written

    def snapshot(self) -> dict[str, bytes]:
        return {
            path.relative_to(self.root).as_posix(): path.read_bytes()
            for path in sorted(self.root.rglob("*"))
            if path.is_file() and ".git" not in path.parts and not path.is_symlink()
        }


class ReviewerOnboardingActionTests(ReviewerOnboardingServerBase):
    def test_default_triple_contract_and_plan_defaults(self) -> None:
        status, document = self.request(f"/api/v1/repos/{self.repo_id}/setup")
        self.assertEqual(status, 200, document)
        defaults = document["plan_defaults"]
        self.assertEqual(defaults["assurance"], "triple")
        self.assertEqual(defaults["reviewer_count"], 3)
        self.assertEqual(len(defaults["reviewers"]), 3)
        reviewers = document["identity"]["reviewers"]
        self.assertEqual(reviewers["assurance"], "triple")
        self.assertEqual(reviewers["reviewer_count"], 3)
        self.assertEqual(reviewers["required_seats"], 3)
        self.assertTrue(reviewers["dual_supported"])
        self.assertFalse(reviewers["single_supported"])
        self.assertFalse(reviewers["c0_blocked"])
        self.assertTrue(reviewers["c0_requires_triple"])
        self.assertEqual(len(reviewers["seats"]), 3)
        self.assertIn("默认 triple", reviewers["limitation"])
        self.assertIn("dual", reviewers["limitation"])
        self.assertIn("C0", reviewers["limitation"])
        self.assertIn("R1/pilot", reviewers["limitation"])
        self.assertNotIn("ch reviewer setup", json.dumps(document))
        self.assertNotIn("ch reviewer add", json.dumps(document))

    def test_dual_preview_is_read_only_and_confirm_writes_plan_and_public_keys(
        self,
    ) -> None:
        plan = dual_plan()
        public_keys = [
            {"seat": "primary_reviewer", "public_key": PUBLIC_KEY_A},
            {"seat": "adversarial_reviewer", "public_key": PUBLIC_KEY_B},
        ]
        before = self.snapshot()
        status, preview = self.preview(plan, public_keys)
        self.assertEqual(status, 200, preview)
        self.assertTrue(preview["preview"])
        self.assertFalse(preview["writes_repository"])
        self.assertEqual(preview["assurance"], "dual")
        self.assertEqual(preview["reviewer_count"], 2)
        self.assertEqual(preview["target_risk"], "R2")
        self.assertEqual(preview["missing_public_keys"], [])
        self.assertTrue(preview["c0"]["blocked"])
        self.assertEqual(preview["c0"]["requires_seats"], 3)
        self.assertIn("3-of-3", preview["c0"]["quorum"])
        self.assertIn("preview_token", preview)
        self.assertNotIn(PUBLIC_KEY_A, json.dumps(preview))
        self.assertNotIn("PRIVATE KEY", json.dumps(preview))
        self.assertIn(
            ".change-harness/reviewer-plan.json", preview["would_write"]
        )
        self.assertEqual(
            [item["key_id"] for item in preview["public_keys"]],
            [key_id(PUBLIC_KEY_A), key_id(PUBLIC_KEY_B)],
        )
        self.assertEqual(self.snapshot(), before)

        status, error = self.request(
            f"/api/v1/repos/{self.repo_id}/actions/reviewers",
            {
                "preview": False,
                "force": False,
                "plan": plan,
                "public_keys": public_keys,
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_required")

        status, written = self.confirm(
            plan, public_keys, token=preview["preview_token"]
        )
        self.assertEqual(status, 200, written)
        self.assertTrue(written["writes_repository"])
        self.assertNotIn("preview_token", json.dumps(written))
        self.assertEqual(written["missing_public_keys"], [])
        self.assertEqual(
            written["status"]["overall_state"], "test_pending"
        )
        self.assertNotIn("PRIVATE KEY", json.dumps(written))
        self.assertNotIn(PUBLIC_KEY_A, json.dumps(written))

        stored_plan = json.loads(
            (self.root / ".change-harness" / "reviewer-plan.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(stored_plan["assurance"], "dual")
        self.assertEqual(stored_plan["reviewer_count"], 2)
        self.assertEqual(
            [item["seat"] for item in stored_plan["seats"]],
            ["primary_reviewer", "adversarial_reviewer"],
        )
        self.assertEqual(
            (self.root / "root" / "reviewer-pubkeys" / "kilo.pub").read_text(
                encoding="utf-8"
            ),
            PUBLIC_KEY_A,
        )
        self.assertEqual(
            (self.root / "root" / "reviewer-pubkeys" / "workbuddy.pub").read_text(
                encoding="utf-8"
            ),
            PUBLIC_KEY_B,
        )
        roster = json.loads(
            (self.root / "root" / "seat-roster.json").read_text(encoding="utf-8")
        )
        self.assertEqual(sorted(roster), ["kilo", "workbuddy"])
        self.assertEqual(roster["kilo"]["seat"], "primary_reviewer")
        self.assertEqual(roster["workbuddy"]["seat"], "adversarial_reviewer")
        created = set(self.snapshot()) - set(before)
        self.assertEqual(
            created,
            {
                ".change-harness/reviewer-plan.json",
                "root/reviewer-pubkeys/kilo.pub",
                "root/reviewer-pubkeys/workbuddy.pub",
                "root/seat-roster.json",
            },
        )

        status, setup = self.request(f"/api/v1/repos/{self.repo_id}/setup")
        self.assertEqual(status, 200, setup)
        reviewers = setup["identity"]["reviewers"]
        self.assertTrue(reviewers["plan_present"])
        self.assertEqual(reviewers["assurance"], "dual")
        self.assertEqual(reviewers["reviewer_count"], 2)
        self.assertEqual(reviewers["required_seats"], 2)
        self.assertTrue(reviewers["c0_blocked"])
        self.assertEqual(
            [(item["seat"], item["label"]) for item in reviewers["seats"]],
            [
                ("primary_reviewer", "主 reviewer"),
                ("adversarial_reviewer", "对抗 reviewer"),
            ],
        )
        for item in reviewers["seats"]:
            self.assertEqual(item["public_key_state"], "present")
            self.assertTrue(
                all("ch reviewer add" not in command and "ch reviewer setup" not in command for command in item["commands"])
            )
            self.assertIsNotNone(item["key_id"])

    def test_plan_only_write_leaves_missing_public_keys_visible(self) -> None:
        plan = dual_plan()
        status, preview = self.preview(plan)
        self.assertEqual(status, 200, preview)
        self.assertEqual(
            preview["missing_public_keys"],
            ["primary_reviewer", "adversarial_reviewer"],
        )
        self.assertTrue(
            any("public keys not provided" in warning for warning in preview["warnings"])
        )
        self.assertTrue(
            any("C0 blocked" in warning for warning in preview["warnings"])
        )
        status, written = self.confirm(
            plan, token=preview["preview_token"]
        )
        self.assertEqual(status, 200, written)
        self.assertEqual(
            written["missing_public_keys"],
            ["primary_reviewer", "adversarial_reviewer"],
        )
        self.assertEqual(written["status"]["overall_state"], "identity_pending")
        self.assertTrue((self.root / ".change-harness" / "reviewer-plan.json").is_file())
        self.assertFalse((self.root / "root" / "seat-roster.json").exists())
        self.assertFalse((self.root / "root" / "reviewer-pubkeys").exists())

    def test_private_key_and_invalid_public_key_inputs_are_rejected_without_writes(
        self,
    ) -> None:
        before = self.snapshot()
        plan = dual_plan()
        cases = [
            (
                [{"seat": "primary_reviewer", "public_key": PRIVATE_KEY}],
                "ui.reviewer.private_key",
            ),
            (
                [{"seat": "primary_reviewer", "public_key": "not-a-public-key"}],
                "ui.reviewer.invalid_public_key",
            ),
            (
                [
                    {"seat": "primary_reviewer", "public_key": PUBLIC_KEY_A},
                    {"seat": "adversarial_reviewer", "public_key": PUBLIC_KEY_A},
                ],
                "ui.reviewer.invalid_public_key",
            ),
            (
                [
                    {
                        "seat": "primary_reviewer",
                        "private_key": PRIVATE_KEY,
                    }
                ],
                "ui.reviewer.secret_material",
            ),
            (
                [{"seat": "contracts_reviewer", "public_key": PUBLIC_KEY_A}],
                "ui.reviewer.invalid",
            ),
        ]
        for public_keys, code in cases:
            with self.subTest(code=code, keys=public_keys):
                status, error = self.preview(plan, public_keys)
                self.assertEqual(status, 400, error)
                self.assertEqual(error["error"]["code"], code)
                serialized = json.dumps(error)
                self.assertNotIn("secretmaterial", serialized)
                self.assertNotIn("PRIVATE KEY", serialized)
                self.assertNotIn("not-a-public-key", serialized)
                self.assertEqual(self.snapshot(), before)

        for plan_override in (
            {"private_key": PRIVATE_KEY},
            {"context": "password=hunter2"},
        ):
            with self.subTest(plan_override=plan_override):
                candidate = dual_plan()
                if "context" in plan_override:
                    candidate["seats"][0]["context"] = plan_override["context"]
                else:
                    candidate.update(plan_override)
                status, error = self.preview(candidate)
                self.assertEqual(status, 400, error)
                self.assertIn(
                    error["error"]["code"],
                    {"ui.reviewer.secret_material", "ui.reviewer.invalid"},
                )
                self.assertNotIn("secretmaterial", json.dumps(error))
                self.assertNotIn("hunter2", json.dumps(error))
                self.assertEqual(self.snapshot(), before)

    def test_single_and_count_mismatches_are_rejected_consistently(self) -> None:
        before = self.snapshot()
        cases = [
            dual_plan(assurance="single", reviewer_count=1, seats=dual_plan()["seats"][:1]),
            dual_plan(assurance="triple", reviewer_count=2),
            dual_plan(reviewer_count=3),
            dual_plan(target_risk="R3"),
        ]
        for candidate in cases:
            with self.subTest(assurance=candidate.get("assurance")):
                status, error = self.preview(candidate)
                self.assertEqual(status, 400, error)
                self.assertEqual(error["error"]["code"], "ui.reviewer.invalid")
                self.assertNotIn("preview_token", error)
                self.assertEqual(self.snapshot(), before)

    def test_preview_token_binds_plan_public_keys_and_force(self) -> None:
        plan = dual_plan()
        public_keys = [
            {"seat": "primary_reviewer", "public_key": PUBLIC_KEY_A},
            {"seat": "adversarial_reviewer", "public_key": PUBLIC_KEY_B},
        ]
        status, preview = self.preview(plan, public_keys)
        self.assertEqual(status, 200, preview)
        token = preview["preview_token"]

        changed_plan = dual_plan()
        changed_plan["seats"][0]["context"] = "changed-context"
        status, error = self.confirm(changed_plan, public_keys, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")

        changed_keys = [
            {"seat": "primary_reviewer", "public_key": PUBLIC_KEY_C},
            public_keys[1],
        ]
        status, error = self.confirm(plan, changed_keys, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")

        status, error = self.confirm(plan, public_keys, token=token, force=True)
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")

        status, written = self.confirm(plan, public_keys, token=token)
        self.assertEqual(status, 200, written)

    def test_default_triple_reviewer_plan_is_still_supported(self) -> None:
        plan = triple_plan()
        public_keys = [
            {"seat": "primary_reviewer", "public_key": PUBLIC_KEY_A},
            {"seat": "adversarial_reviewer", "public_key": PUBLIC_KEY_B},
            {"seat": "contracts_reviewer", "public_key": PUBLIC_KEY_C},
        ]
        status, preview = self.preview(plan, public_keys)
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview["assurance"], "triple")
        self.assertEqual(preview["reviewer_count"], 3)
        self.assertEqual(preview["target_risk"], "R3")
        self.assertFalse(preview["c0"]["blocked"])
        status, written = self.confirm(
            plan, public_keys, token=preview["preview_token"]
        )
        self.assertEqual(status, 200, written)
        self.assertEqual(written["status"]["overall_state"], "test_pending")
        self.assertEqual(
            [item["seat"] for item in written["status"]["seats"]],
            ["primary_reviewer", "adversarial_reviewer", "contracts_reviewer"],
        )
        status, setup = self.request(f"/api/v1/repos/{self.repo_id}/setup")
        reviewers = setup["identity"]["reviewers"]
        self.assertEqual(reviewers["assurance"], "triple")
        self.assertEqual(reviewers["reviewer_count"], 3)
        self.assertEqual(reviewers["required_seats"], 3)
        self.assertFalse(reviewers["c0_blocked"])

    def test_existing_plan_or_roster_needs_force_but_same_plan_import_is_idempotent(
        self,
    ) -> None:
        plan = dual_plan()
        keys = [
            {"seat": "primary_reviewer", "public_key": PUBLIC_KEY_A},
            {"seat": "adversarial_reviewer", "public_key": PUBLIC_KEY_B},
        ]
        self.preview_and_write(plan, keys)
        before = self.snapshot()

        status, preview = self.preview(plan, keys)
        self.assertEqual(status, 200, preview)
        status, error = self.confirm(
            plan, keys, token=preview["preview_token"]
        )
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.failed")
        self.assertIn("force", error["error"]["message"])
        self.assertEqual(self.snapshot(), before)

        changed = dual_plan()
        changed["seats"][1]["context"] = "workbuddy-context-2"
        status, preview = self.preview(changed, keys, force=True)
        self.assertEqual(status, 200, preview)
        self.assertTrue(any("force" in warning for warning in preview["warnings"]))
        status, written = self.confirm(
            changed, keys, token=preview["preview_token"], force=True
        )
        self.assertEqual(status, 200, written)
        stored = json.loads(
            (self.root / ".change-harness" / "reviewer-plan.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(stored["seats"][1]["context"], "workbuddy-context-2")


class SetupPlanDualSeatTests(ReviewerOnboardingServerBase):
    def test_setup_plan_accepts_dual_and_keeps_c0_blocked(self) -> None:
        status, preview = self.request(
            f"/api/v1/repos/{self.repo_id}/actions/setup",
            {"preview": True, "force": False, "plan": setup_plan()},
        )
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview["assurance"], "dual")
        self.assertEqual(preview["reviewer_count"], 2)
        self.assertTrue(preview["c0_blocked"])
        self.assertEqual(preview["reviewers"]["assurance"], "dual")
        self.assertEqual(preview["reviewers"]["reviewer_count"], 2)
        self.assertEqual(len(preview["reviewers"]["seats"]), 2)
        self.assertEqual(preview["policy"]["default_risk"], "C0")
        self.assertTrue(preview["policy"]["c0"])
        self.assertIn(
            "two reviewer public keys and runner owners",
            preview["external_actions"],
        )
        self.assertIn(
            ".change-harness/reviewer-plan.json", preview["would_write"]
        )
        status, written = self.request(
            f"/api/v1/repos/{self.repo_id}/actions/setup",
            {
                "preview": False,
                "force": False,
                "plan": setup_plan(),
                "preview_token": preview["preview_token"],
            },
        )
        self.assertEqual(status, 200, written)
        self.assertTrue(written["c0_blocked"])
        candidate_config = (
            self.root / "change-harness.candidate.yaml"
        ).read_text(encoding="utf-8")
        self.assertIn("assurance: dual", candidate_config)
        reviewer_plan = json.loads(
            (self.root / ".change-harness" / "reviewer-plan.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(reviewer_plan["assurance"], "dual")
        self.assertEqual(reviewer_plan["reviewer_count"], 2)
        self.assertEqual(len(reviewer_plan["seats"]), 2)
        policy = json.loads(
            (self.root / "policies" / "consumer.policy.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(policy.get("default_risk"), "C0")
        self.assertTrue(policy.get("c0"))
        setup_markdown = (self.root / "SETUP.md").read_text(encoding="utf-8")
        self.assertIn("Reviewer 公钥与席位", setup_markdown)
        self.assertNotIn("ch reviewer add", setup_markdown)
        self.assertNotIn("ch reviewer setup", setup_markdown)

    def test_setup_plan_accepts_two_seats_from_reviewer_count_without_assurance(
        self,
    ) -> None:
        inferred_dual = setup_plan()
        inferred_dual.pop("assurance")
        inferred_dual["reviewer_count"] = 2
        status, preview = self.request(
            f"/api/v1/repos/{self.repo_id}/actions/setup",
            {"preview": True, "force": False, "plan": inferred_dual},
        )
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview["assurance"], "dual")
        self.assertEqual(preview["reviewer_count"], 2)
        self.assertTrue(preview["c0_blocked"])

        inferred_triple = setup_plan(
            assurance="triple",
            reviewer_count=3,
            reviewers=triple_plan()["seats"],
        )
        inferred_triple.pop("assurance")
        status, preview = self.request(
            f"/api/v1/repos/{self.repo_id}/actions/setup",
            {"preview": True, "force": False, "plan": inferred_triple},
        )
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview["assurance"], "triple")
        self.assertEqual(preview["reviewer_count"], 3)
        self.assertFalse(preview["c0_blocked"])

    def test_setup_plan_rejects_single_and_mismatched_seat_counts(self) -> None:
        before = self.snapshot()
        cases = [
            setup_plan(
                assurance="single",
                reviewer_count=1,
                reviewers=dual_plan()["seats"][:1],
            ),
            setup_plan(assurance="triple", reviewer_count=2),
            setup_plan(reviewer_count=3),
        ]
        for candidate in cases:
            with self.subTest(assurance=candidate.get("assurance")):
                status, error = self.request(
                    f"/api/v1/repos/{self.repo_id}/actions/setup",
                    {"preview": True, "force": False, "plan": candidate},
                )
                self.assertEqual(status, 400, error)
                self.assertEqual(error["error"]["code"], "ui.setup.invalid")
                self.assertNotIn("preview_token", error)
                self.assertEqual(self.snapshot(), before)

    def test_dual_config_exposes_two_seat_plan_defaults(self) -> None:
        write(
            self.root / "change-harness.yaml",
            CONFIG.format(repo=REPO_SLUG)
            + "assurance: dual\n"
            + "reviewers:\n"
            + "  - seat: primary_reviewer\n"
            + "  - seat: adversarial_reviewer\n",
        )
        status, document = self.request(f"/api/v1/repos/{self.repo_id}/setup")
        self.assertEqual(status, 200, document)
        defaults = document["plan_defaults"]
        self.assertEqual(defaults["assurance"], "dual")
        self.assertEqual(defaults["reviewer_count"], 2)
        self.assertEqual(
            [item["seat"] for item in defaults["reviewers"]],
            ["primary_reviewer", "adversarial_reviewer"],
        )
        reviewers = document["identity"]["reviewers"]
        self.assertEqual(reviewers["assurance"], "dual")
        self.assertEqual(reviewers["reviewer_count"], 2)
        self.assertEqual(reviewers["required_seats"], 2)
        self.assertTrue(reviewers["c0_blocked"])
        self.assertEqual(
            [(item["seat"], item["label"]) for item in reviewers["seats"]],
            [
                ("primary_reviewer", "主 reviewer"),
                ("adversarial_reviewer", "对抗 reviewer"),
            ],
        )


class ReviewerUiAssetContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.script = (ROOT / "src" / "change_harness" / "local_ui" / "assets" / "app.js").read_text(
            encoding="utf-8"
        )
        cls.styles = (
            ROOT / "src" / "change_harness" / "local_ui" / "assets" / "styles.css"
        ).read_text(encoding="utf-8")

    def test_ui_has_explicit_assurance_selector_with_default_triple_and_dual(self) -> None:
        for needle in (
            '"setup-assurance"',
            '"reviewer-assurance"',
            "SETUP_ASSURANCE_OPTIONS",
            '["triple", "triple · 3 个评审席（默认）"]',
            '["dual", "dual · 2 个自动评审席（provider 可选）"]',
            "SETUP_DUAL_SEATS",
            "REVIEWER_PROVIDER_PRESETS",
            'id: "local-agent"',
            'id: "vendor-managed-agent"',
            'id: "raw-model-api"',
            'id: "local-agent-kilo-cli"',
            'id: "kilo-cloud"',
            'id: "workbuddy-managed-agent"',
            "SETUP_REVIEWER_REQUIRED_FIELDS",
            "REVIEWER_SINGLE_ASSURANCE_NOTE",
            "R1/pilot",
            "不能用于 R2",
            "C0 在 dual 模式下受阻",
            "C0 仍需要 3 个独立评审席与 root（3-of-3）",
            "不会自动创建 human/import 席位",
            "不会自动创建 human 或 import 席位",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.script)

    def test_dual_mode_uses_automated_seat_defaults_and_options(self) -> None:
        for needle in (
            "SETUP_AUTOMATED_EXECUTION_OPTIONS",
            "SETUP_AUTOMATED_SIGNING_OPTIONS",
            '["command", "命令（自动评审）"]',
            '["http-json", "HTTP JSON（自动评审）"]',
            '["runtime", "运行时签名"]',
            '["external-signer", "外部签名器"]',
            '["tool-held", "工具托管"]',
            "assuranceMeta.executionOptions",
            "assuranceMeta.signingOptions",
            'defaultReviewerProviderFor',
            'return "kilo-cloud"',
            'return "workbuddy-code-cli"',
            'return "local-agent"',
            "reviewerProviderField",
            "reviewerRunnerLocationField",
            "applyReviewerProviderPreset",
            "allowedRunners",
            "normalizeReviewerRunnerForProvider",
            "GitHub Actions（推荐，cloud API）",
            "不会自动创建 human 或 import 席位",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.script)
        # Human and import execution stay available for triple, not dual.
        self.assertIn('["human", "人工"]', self.script)
        self.assertIn('["import-attestation", "导入证明"]', self.script)

    def test_reviewer_form_exposes_only_provider_runner_credential_and_key_status(
        self,
    ) -> None:
        for needle in (
            "function reviewerCredentialField",
            "function setupPasswordField",
            "function ensureReviewerKeyForPreview",
            "function ensureProviderCredentials",
            "/actions/providers/credentials",
            "已保存",
            "自动生成并同步 reviewer 密钥",
            "function deploymentSummaryCard",
            "GitHub Actions (ubuntu-latest)",
            "Kilo API key",
            "WorkBuddy API key",
            "function reviewerCloudAdvancedFields",
            "Kilo Cloud 组织与模型（可选）",
            "reviewer-register-${seatIndex}-keygen-status",
            "reviewer-register-${seatIndex}-key-status",
            "${prefix}-${index}-api_key",
            "reviewer-form-security",
            "function reviewerRegistrationErrors",
            "function reviewerWriteFeedbackNode",
            "评审计划与 Reviewer 密钥已写入，保护尚未生效",
            "function reviewerProviderField",
            "function reviewerRunnerLocationField",
            "Provider",
            "Runner",
            "type: \"password\"",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.script)
        for forbidden in (
            "reviewer-register-${seatIndex}-public_key",
            "reviewer-register-${seatIndex}-public_key_file",
            "reviewer-register-${seatIndex}-keygen`",
            "reviewer-register-${seatIndex}-keygen-replace",
            "reviewer-register-${seatIndex}-toggle-public-key",
            "reviewer-register-${seatIndex}-remote-invite",
            "reviewer-register-${seatIndex}-vendor",
            "reviewer-register-${seatIndex}-model_family",
            "reviewer-register-${seatIndex}-framework",
            "reviewer-register-${seatIndex}-context",
            "reviewer-register-${seatIndex}-signing",
            "reviewer-register-${seatIndex}-execution",
            "reviewer-seat-advanced",
            "确认替换/轮换该席位已有公钥与本机密钥（replace）",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, self.script)
        self.assertNotIn("ch reviewer setup", self.script)
        self.assertNotIn("ch reviewer add", self.script)
        self.assertNotIn('name: "private', self.script)

    def test_reviewer_provider_credentials_show_acquisition_help_and_links(self) -> None:
        for needle in (
            "credentialHelp:",
            "function reviewerCredentialHelpNode",
            "reviewer-credential-help",
            "reviewer-credential-help-links",
            "https://app.kilo.ai/profile",
            "kilo-gateway:inference",
            "https://kilo.ai/docs/getting-started/setup-authentication#kilo-gateway-api-key",
            "https://copilot.tencent.com/profile/",
            "https://codebuddy.ai/profile/keys",
            "CODEBUDDY_INTERNET_ENVIRONMENT=internal",
            "https://lite.trae.cn/open/oauth/pats",
            "chat、getChat、listMessage",
            "各 Provider 下方有 API key 获取步骤和链接。",
            "const helpId = options.helpId",
            "[hintId, statusId, helpId]",
            "help: reviewerCredentialHelpNode(reviewer.provider)",
            "deployment-summary-next",
            "下一步：预览并继续",
            'ready_for_root: "待 root 签名"',
            "填写完后点击页面底部“下一步：预览并继续”，再在弹窗中确认写入。",
            'attrs: { "aria-label": "预览并继续" }',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.script)
        self.assertIn(".reviewer-credential-help", self.styles)
        self.assertIn(".reviewer-credential-help-links a", self.styles)

    def test_root_key_card_exposes_local_generate_import_and_sign_actions(self) -> None:
        for needle in (
            "function rootKeyCard",
            "async function rootKeyAction",
            "Root 密钥与本机签名",
            "生成 Root 密钥",
            "导入 Root 密钥",
            "用本机 Root 签名并生成 Quorum 产物",
            "/actions/root-key/${endpointAction}",
            "root-key-generate",
            "root-key-import",
            "root-key-sign",
            "root-key-rotate",
            "root-key-rotate-confirm",
            "生成新 Root、启用锚点并签名",
            "root-key-passphrase",
            "root-key-confirm",
            "root-key-show-passphrase",
            "再次输入 Root 密钥口令",
            "两次输入不一致",
            "这是你为本机 Root 私钥设置的保护口令，不是 API key",
            "rootKeyCard(document.root_key, repo)",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.script)
        self.assertIn("#root-key-card .form-grid", self.styles)

    def test_c0_root_approval_card_is_actionable_in_self_hosted_ui(self) -> None:
        for needle in (
            "async function approveRootPr",
            "C0 需要所有者做的事：Root 审批",
            "用本机 Root 审批 PR #${row.pr}",
            "/actions/root-approval/approve",
            "root-approval-passphrase",
            "timeoutMs: 240000",
            "function renderRootApprovalsPage",
            "function rootApprovalsMonitorLink",
            "C0 审批已移至独立监控页",
            "打开 C0 审批监控",
            'parsed.area === "root-approvals"',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.script)

    def test_reviewer_preview_confirm_flow_and_api_endpoint_are_wired(self) -> None:
        for needle in (
            "/actions/reviewers",
            "function previewReviewerRegistration",
            "function applyReviewerWrite",
            "state.reviewerPreview = {",
            "preview.repoId !== repoId",
            "preview.token !== token",
            "preview.force !== force",
            "JSON.stringify(preview.publicKeys) !== JSON.stringify(publicKeys)",
            "preview_token: token",
            "preview: false",
            "function openReviewerPreviewDrawer",
            'id: "reviewer-confirm-write"',
            "ui.reviewer.private_key",
            "ui.reviewer.invalid_public_key",
            "ui.reviewer.partial",
            "C0 在 dual 模式下受阻",
            "只登记评审计划与 Reviewer 密钥，不代表保护或 R2 已完成",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.script)

    def test_no_false_r2_or_protection_claim_and_no_cli_onboarding_copy(
        self,
    ) -> None:
        self.assertIn("trueRelease: false", self.script)
        self.assertIn("不能声称已受保护", self.script)
        self.assertIn("不代表 R2 或仓库保护已就绪", self.script)
        self.assertIn("保护尚未生效", self.script)
        self.assertNotIn("ch reviewer setup", self.script)
        self.assertNotIn("ch reviewer add", self.script)
        self.assertNotIn("三个评审席必须互不相同", self.script)
        self.assertIn(".setup-seat-grid.is-dual", self.styles)
        self.assertIn(".reviewer-registration-seat-list", self.styles)
        self.assertRegex(
            self.styles,
            r"@media \(max-width: 760px\)[\s\S]*\.setup-seat-grid\.is-dual",
        )


if __name__ == "__main__":
    unittest.main()
