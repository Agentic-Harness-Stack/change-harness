"""Tests for the read-only R1 canary readiness doctor.

The fixtures use public keys only. No private key, token, or secret value is
created. The doctor must pass on a complete local deployment, fail closed on
each missing or drifted prerequisite, and never write to the deployment.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import hashlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "scripts" / "r1_doctor.py"
sys.path.insert(0, str(REPO_ROOT / "src"))

from change_harness.custody import registry as seat_registry  # noqa: E402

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


def load_module():
    spec = importlib.util.spec_from_file_location("r1_doctor_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


class R1DoctorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.deployment = Path(self._tmp.name) / "deployment"
        self.deployment.mkdir()
        self.module = load_module()

        self.profile = self.deployment / "profiles" / "doc-harness.r1.example.json"
        self.profile.parent.mkdir(parents=True)
        self.profile.write_bytes(
            (REPO_ROOT / "profiles" / "doc-harness.r1.example.json").read_bytes()
        )

        self.keys = self.deployment / "keys"
        self.keys.mkdir()
        self.key_material = {"kilo": PUBLIC_KEY_A, "workbuddy": PUBLIC_KEY_B}
        for agent, material in self.key_material.items():
            (self.keys / f"{agent}.pub").write_bytes(material.encode("utf-8"))

        self.registry_path = self.deployment / "root" / "seat-registry.json"
        self.write_registry()

        self.hidden = self.deployment / "hidden_tests"
        self.hidden.mkdir()
        (self.hidden / "test_probe.py").write_text(
            "import unittest\n\n\n"
            "class ProbeTests(unittest.TestCase):\n"
            "    def test_probe(self) -> None:\n"
            "        self.assertTrue(True)\n",
            encoding="utf-8",
        )

        self.config_path = self.deployment / "change-harness.yaml"
        self.write_config(self.r1_config())

    def r1_config(self) -> dict:
        return {
            "schema": "change-harness/consumer/v0.1",
            "repository": "Agentic-Harness-Stack/doc-harness",
            "mode": "shadow",
            "autonomy": "R1",
            "profile": "profiles/doc-harness.r1.example.json",
            "root": "existing",
            "app": {"mode": "existing", "app_id": 123456, "installation_id": 789},
            "environment": {
                "name": "admission",
                "deployment_branch": "main",
                "can_admins_bypass": False,
            },
            "required_checks": ["change-harness/verdict"],
            "reviewers": [
                {
                    "seat": "reviewer-1",
                    "principal": "agent:kilo",
                    "vendor": "vendor-a",
                },
                {
                    "seat": "reviewer-2",
                    "principal": "agent:workbuddy",
                    "vendor": "vendor-b",
                },
            ],
        }

    def write_config(self, data: dict) -> None:
        write_json(self.config_path, data)

    def default_bindings(self) -> list[dict]:
        rows = (
            ("kilo", "reviewer-1", "vendor-a"),
            ("workbuddy", "reviewer-2", "vendor-b"),
        )
        bindings = []
        for index, (agent, seat, vendor) in enumerate(rows):
            bindings.append(
                {
                    "seat": seat,
                    "principal": f"agent:{agent}",
                    "vendor": vendor,
                    "model_family": f"model-{index}",
                    "framework": f"framework-{index}",
                    "context": f"context-{index}",
                    "key_id": sha256_hex(self.key_material[agent].encode("utf-8")),
                }
            )
        return bindings

    def write_registry(self, *, bindings: list[dict] | None = None, signed: bool = True) -> None:
        document = {
            "schema": "change-harness/seat-registry/v0.1",
            "version": 1,
            "epoch": 0,
            "description": "test fixture; not a live root artifact",
            "bindings": bindings if bindings is not None else self.default_bindings(),
        }
        if signed:
            document = seat_registry.sign_registry(
                document,
                key_id="root-key-1",
                signer=lambda payload: "test-signature",
            )
        write_json(self.registry_path, document)

    def run_doctor(self, **overrides):
        options = {
            "config": self.config_path,
            "profile": self.profile,
            "registry": self.registry_path,
            "keys_dir": self.keys,
            "hidden_tests": self.hidden,
        }
        options.update(overrides)
        return self.module.run_doctor(self.deployment, **options)

    def check(self, result: dict, name: str) -> dict:
        return next(item for item in result["checks"] if item["name"] == name)

    def blockers(self, result: dict) -> str:
        return "\n".join(result["blockers"])

    def snapshot(self) -> dict[str, str]:
        return {
            path.relative_to(self.deployment).as_posix(): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in sorted(self.deployment.rglob("*"))
            if path.is_file()
        }

    def test_complete_deployment_passes(self) -> None:
        result = self.run_doctor()

        self.assertTrue(result["ok"], result["blockers"])
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["schema"], "change-harness/r1-doctor/v0.1")
        self.assertEqual(result["counts"]["fail"], 0)
        self.assertEqual(result["blockers"], [])
        self.assertEqual(
            [item["name"] for item in result["checks"]],
            [
                "deployment",
                "config",
                "verification-profile",
                "r1-ceiling",
                "signed-registry",
                "key-ids",
                "key-material",
                "seats",
                "reviewer-config",
                "hidden-tests",
                "root-readiness",
                "app-readiness",
                "environment-readiness",
            ],
        )
        self.assertTrue(all(item["status"] == "PASS" for item in result["checks"]))

    def test_doctor_is_read_only(self) -> None:
        before = self.snapshot()
        self.run_doctor()
        after = self.snapshot()

        self.assertEqual(before, after)

    def test_doctor_imports_no_network_or_subprocess(self) -> None:
        for name in ("urllib", "socket", "http", "subprocess"):
            with self.subTest(name=name):
                self.assertNotIn(name, self.module.__dict__)

    def test_json_is_deterministic(self) -> None:
        first = json.dumps(self.run_doctor(), sort_keys=True)
        second = json.dumps(self.run_doctor(), sort_keys=True)

        self.assertEqual(first, second)

    def test_profile_from_config_is_used_when_no_flag_is_given(self) -> None:
        result = self.run_doctor(profile=None)

        self.assertTrue(result["ok"], result["blockers"])
        self.assertEqual(self.check(result, "verification-profile")["status"], "PASS")

    def test_unsigned_registry_fails(self) -> None:
        self.write_registry(signed=False)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "signed-registry")["status"], "FAIL")
        self.assertIn("unsigned", self.blockers(result))

    def test_registry_digest_drift_fails(self) -> None:
        data = json.loads(self.registry_path.read_text(encoding="utf-8"))
        data["bindings"][0]["vendor"] = "vendor-changed"
        write_json(self.registry_path, data)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "signed-registry")["status"], "FAIL")
        self.assertIn("stale", self.blockers(result))

    def test_keyless_identity_bindings_pass(self) -> None:
        bindings = self.default_bindings()
        for index, binding in enumerate(bindings):
            del binding["key_id"]
            binding["identity"] = (
                "https://github.com/org/repo/.github/workflows/"
                f"review-{index}.yml@refs/heads/main"
            )
        self.write_registry(bindings=bindings)

        result = self.run_doctor()

        self.assertTrue(result["ok"], result)
        self.assertEqual(self.check(result, "key-ids")["status"], "PASS")
        self.assertEqual(self.check(result, "key-material")["status"], "PASS")

    def test_missing_public_key_fails(self) -> None:
        (self.keys / "workbuddy.pub").unlink()

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "key-ids")["status"], "FAIL")
        self.assertIn("matching .pub", self.check(result, "key-ids")["reason"])

    def test_private_key_file_fails(self) -> None:
        (self.keys / "kilo.key").write_text("not a real key\n", encoding="utf-8")

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "key-material")["status"], "FAIL")
        self.assertIn("kilo.key", self.check(result, "key-material")["reason"])

    def test_single_seat_fails(self) -> None:
        bindings = self.default_bindings()[:1]
        self.write_registry(bindings=bindings)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "seats")["status"], "FAIL")
        self.assertIn("at least two reviewer seats", self.check(result, "seats")["reason"])

    def test_same_vendor_fails_independence(self) -> None:
        bindings = self.default_bindings()
        for binding in bindings:
            binding["vendor"] = "vendor-a"
        self.write_registry(bindings=bindings)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "seats")["status"], "FAIL")
        self.assertIn("vendor", self.check(result, "seats")["reason"])

    def test_profile_r1_without_tests_fails(self) -> None:
        data = json.loads(self.profile.read_text(encoding="utf-8"))
        data["risks"]["R1"] = ["static", "docs"]
        write_json(self.profile, data)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "verification-profile")["status"], "FAIL")
        self.assertIn("does not require", self.check(result, "verification-profile")["reason"])

    def test_r0_config_ceiling_fails(self) -> None:
        data = self.r1_config()
        data["autonomy"] = "R0"
        self.write_config(data)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "r1-ceiling")["status"], "FAIL")
        self.assertIn("R0", self.check(result, "r1-ceiling")["reason"])

    def test_r2_config_ceiling_fails(self) -> None:
        data = self.r1_config()
        data["autonomy"] = "R2"
        self.write_config(data)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "r1-ceiling")["status"], "FAIL")
        self.assertIn("R2", self.check(result, "r1-ceiling")["reason"])

    def test_shipped_profiles_are_r1_tests_only(self) -> None:
        from change_harness.verification import load_profile

        r1 = load_profile(REPO_ROOT / "profiles" / "doc-harness.r1.example.json")
        shipped = load_profile(REPO_ROOT / "profiles" / "doc-harness.json")
        self.assertEqual(r1.autonomy_ceiling, "R1")
        self.assertEqual(shipped.autonomy_ceiling, "R1")
        self.assertEqual(r1.risks["R1"], ("tests",))
        self.assertEqual(shipped.risks["R1"], ("tests",))
        self.assertNotIn("tests", shipped.risks["R0"])

    def test_r0_ceiling_as_the_canary_profile_fails_ceiling(self) -> None:
        data = json.loads(
            (REPO_ROOT / "profiles" / "doc-harness.json").read_text(encoding="utf-8")
        )
        data["autonomy_ceiling"] = "R0"
        self.profile.write_text(json.dumps(data), encoding="utf-8")

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "verification-profile")["status"], "PASS")
        self.assertEqual(self.check(result, "r1-ceiling")["status"], "FAIL")
        self.assertIn("autonomy_ceiling", self.check(result, "r1-ceiling")["reason"])

    def test_missing_hidden_tests_fails(self) -> None:
        shutil.rmtree(self.hidden)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "hidden-tests")["status"], "FAIL")
        self.assertIn("not found", self.check(result, "hidden-tests")["reason"])

    def test_hidden_tests_inside_tests_fails(self) -> None:
        tests_dir = self.deployment / "tests"
        tests_dir.mkdir()
        (tests_dir / "test_pr.py").write_text(
            "import unittest\n\n\nclass PrTests(unittest.TestCase):\n"
            "    def test_pr(self) -> None:\n        pass\n",
            encoding="utf-8",
        )

        result = self.run_doctor(hidden_tests=tests_dir)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "hidden-tests")["status"], "FAIL")
        self.assertIn("tests/", self.check(result, "hidden-tests")["reason"])

    def test_app_create_fails(self) -> None:
        data = self.r1_config()
        data["app"] = {"mode": "create"}
        self.write_config(data)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "app-readiness")["status"], "FAIL")
        self.assertIn("not onboarded", self.check(result, "app-readiness")["reason"])

    def test_root_create_without_trust_policy_fails(self) -> None:
        data = self.r1_config()
        data["root"] = "create"
        self.write_config(data)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "root-readiness")["status"], "FAIL")
        self.assertIn("trust-policy.json", self.check(result, "root-readiness")["reason"])

    def test_environment_admin_bypass_fails(self) -> None:
        data = self.r1_config()
        data["environment"]["can_admins_bypass"] = True
        self.write_config(data)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "environment-readiness")["status"], "FAIL")
        self.assertIn("admin bypass", self.check(result, "environment-readiness")["reason"])

    def test_environment_missing_verdict_check_fails(self) -> None:
        data = self.r1_config()
        data["required_checks"] = []
        self.write_config(data)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "environment-readiness")["status"], "FAIL")
        self.assertIn("change-harness/verdict", self.check(result, "environment-readiness")["reason"])

    def test_enforce_requires_two_configured_reviewers(self) -> None:
        data = self.r1_config()
        data["mode"] = "enforce"
        data["reviewers"] = []
        self.write_config(data)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "reviewer-config")["status"], "FAIL")
        self.assertIn("two configured reviewer seats", self.check(result, "reviewer-config")["reason"])

    def test_enforce_requires_distinct_reviewer_vendors(self) -> None:
        data = self.r1_config()
        data["mode"] = "enforce"
        for reviewer in data["reviewers"]:
            reviewer["vendor"] = "vendor-a"
        self.write_config(data)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "reviewer-config")["status"], "FAIL")
        self.assertIn("vendors", self.check(result, "reviewer-config")["reason"])

    def test_missing_config_fails_without_crashing(self) -> None:
        self.config_path.unlink()

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "config")["status"], "FAIL")
        self.assertIn("config", self.blockers(result))

    def test_missing_deployment_fails(self) -> None:
        missing = self.deployment / "missing"
        result = self.module.run_doctor(missing)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "deployment")["status"], "FAIL")
        self.assertEqual(len(result["checks"]), 1)

    def test_blockers_name_their_check(self) -> None:
        self.write_registry(signed=False)
        shutil.rmtree(self.hidden)

        result = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertTrue(result["blockers"])
        names = {item["name"] for item in result["checks"] if item["status"] == "FAIL"}
        for blocker in result["blockers"]:
            self.assertIn(":", blocker)
            self.assertIn(blocker.split(":", 1)[0], names)

    def test_cli_json_exit_codes(self) -> None:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.module.main(
                [
                    "--deployment",
                    str(self.deployment),
                    "--config",
                    str(self.config_path),
                    "--profile",
                    str(self.profile),
                    "--registry",
                    str(self.registry_path),
                    "--keys-dir",
                    str(self.keys),
                    "--hidden-tests",
                    str(self.hidden),
                    "--json",
                ]
            )
        self.assertEqual(code, 0)
        data = json.loads(stdout.getvalue())
        self.assertEqual(data["status"], "PASS")
        self.assertTrue(data["ok"])

        self.write_registry(signed=False)
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.module.main(
                [
                    "--deployment",
                    str(self.deployment),
                    "--config",
                    str(self.config_path),
                    "--profile",
                    str(self.profile),
                    "--registry",
                    str(self.registry_path),
                    "--keys-dir",
                    str(self.keys),
                    "--hidden-tests",
                    str(self.hidden),
                    "--json",
                ]
            )
        self.assertEqual(code, 1)
        data = json.loads(stdout.getvalue())
        self.assertEqual(data["status"], "FAIL")
        self.assertFalse(data["ok"])
        self.assertTrue(data["blockers"])

    def test_human_output_lists_blockers(self) -> None:
        self.write_registry(signed=False)
        result = self.run_doctor()
        text = self.module.render_human(result)

        self.assertIn("change-harness r1 doctor", text)
        self.assertIn("BLOCKERS:", text)
        self.assertIn("RESULT: FAIL", text)


if __name__ == "__main__":
    unittest.main()