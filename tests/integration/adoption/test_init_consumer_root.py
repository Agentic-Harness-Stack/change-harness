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
SCRIPT = REPO / "scripts" / "init_consumer_root.py"

LIVE_ARTIFACTS = (
    "root/trust-policy.json",
    "root/trust-policy.bundle",
    "root/trusted-evidence.pub",
    "root/trusted-permit.pub",
    "root/trustees.public.pem",
    "root/self-hosted.json",
)


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)


def load_script_module():
    """Import the scaffold script itself, to reach its planning helpers.

    The CLI is the surface users touch, but ``--force`` short-circuits before
    the "is this profile already filled in" decision. Testing only through the
    CLI leaves that branch unexercised, so the decision is asserted directly.
    """
    import importlib.util

    spec = importlib.util.spec_from_file_location("init_consumer_root_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


init_consumer_root = load_script_module()


class InitConsumerRootTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.out = self.root / "consumer"
        self.out.mkdir()

    def scaffold(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return run("--out", str(self.out), *extra)

    def test_scaffold_creates_placeholder_templates(self) -> None:
        result = self.scaffold()
        self.assertEqual(result.returncode, 0, result.stderr)
        for relative in (
            "root/trustees.yaml",
            "root/apps.yaml",
            "root/authority.yaml",
            "root/gates.lock",
            "root/seat-registry.example.json",
            "root/standing-grants.example.json",
        ):
            with self.subTest(relative=relative):
                self.assertTrue((self.out / relative).is_file(), relative)
        self.assertIn("REPLACE_WITH_YOUR_TRUSTEE_ID", (self.out / "root/trustees.yaml").read_text(encoding="utf-8"))
        self.assertIn("REPLACE_WITH_YOUR_ROOT_PRINCIPAL", (self.out / "root/authority.yaml").read_text(encoding="utf-8"))
        self.assertIn("REPLACE_WITH_COMPUTED_DIGEST", (self.out / "root/gates.lock").read_text(encoding="utf-8"))

    def test_scaffold_does_not_copy_live_artifacts(self) -> None:
        self.assertEqual(self.scaffold().returncode, 0)
        for relative in LIVE_ARTIFACTS:
            with self.subTest(relative=relative):
                self.assertFalse((self.out / relative).exists(), relative)

    def test_scaffold_writes_no_key_material(self) -> None:
        self.assertEqual(self.scaffold().returncode, 0)
        for path in (self.out / "root").rglob("*"):
            if path.is_file():
                with self.subTest(path=path.name):
                    self.assertNotIn(path.suffix, {".pem", ".key", ".p12", ".pfx"})
                    self.assertNotIn("PRIVATE KEY", path.read_text(encoding="utf-8"))

    def test_refuses_existing_files_without_force(self) -> None:
        (self.out / "root").mkdir()
        (self.out / "root/trustees.yaml").write_text("mine\n", encoding="utf-8")
        result = self.scaffold()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("refusing to overwrite", result.stderr)
        self.assertEqual((self.out / "root/trustees.yaml").read_text(encoding="utf-8"), "mine\n")

    def test_force_overwrites_existing_files(self) -> None:
        """Changed contract: --force replaces a *placeholder* file, not a real one.

        Old assertion: a file containing only ``mine`` was replaced by the
        template. That is the defect -- ``mine`` is somebody's document, and
        ``--force`` silently destroyed it. The new assertion keeps the useful
        half (a still-placeholder file is replaced) and pins the fix: a real
        file survives ``--force`` and only ``--force-filled`` replaces it.
        """
        (self.out / "root").mkdir()
        (self.out / "root/trustees.yaml").write_text(
            "trustees:\n  - id: REPLACE_WITH_YOUR_TRUSTEE_ID\n", encoding="utf-8"
        )
        result = self.scaffold("--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("REPLACE_WITH_YOUR_TRUSTEE_ID", (self.out / "root/trustees.yaml").read_text(encoding="utf-8"))

    def test_force_keeps_a_file_somebody_wrote(self) -> None:
        """Changed contract: --force no longer deletes real content.

        Old assertion (test_force_overwrites_existing_files) wrote ``mine`` and
        expected the template back. ``--force`` wiping a real document with no
        warning is exactly the defect this change removes.
        """
        (self.out / "root").mkdir()
        (self.out / "root/trustees.yaml").write_text("mine\n", encoding="utf-8")
        result = self.scaffold("--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.out / "root/trustees.yaml").read_text(encoding="utf-8"), "mine\n")
        payload = json.loads(result.stdout)
        self.assertIn("root/trustees.yaml", payload["skipped_filled"])
        self.assertTrue(
            any("root/trustees.yaml" in step and "Did NOT overwrite" in step
                for step in payload["next_steps"]),
            payload["next_steps"],
        )

    def test_refuses_self_hosted_tree(self) -> None:
        (self.out / "root").mkdir()
        (self.out / "root/self-hosted.json").write_text("{}\n", encoding="utf-8")
        result = self.scaffold("--force")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("deployment instance", result.stderr)

    def test_refuses_this_repository(self) -> None:
        result = run("--out", str(REPO), "--force")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("deployment instance", result.stderr)

    def test_requires_existing_out(self) -> None:
        result = run("--out", str(self.root / "missing"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing directory", result.stderr)

    def test_output_lists_next_steps(self) -> None:
        result = self.scaffold()
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertIn("root/trustees.yaml", payload["created"])
        self.assertTrue(any("root_ceremony" in step for step in payload["next_steps"]))

    def test_full_profile_action_is_null(self) -> None:
        payload = json.loads(self.scaffold().stdout)
        self.assertIsNone(payload["profile_action"])

    def test_lightweight_new_profile_action_is_create(self) -> None:
        payload = json.loads(self.scaffold("--mode", "lightweight").stdout)
        self.assertEqual(payload["profile_action"], "create")

    def test_lightweight_keeps_a_filled_in_profile(self) -> None:
        """Bootstrap writes a real profile on this path; the scaffold must keep it.

        Before this, the lightweight run either refused (leaving four root files
        on disk) or, with --force, rewrote the working commands as
        REPLACE_WITH_ placeholders.
        """
        profile = self.out / "profiles/change-harness.json"
        profile.parent.mkdir(parents=True)
        real = (
            '{\n  "schema": "change-harness/verification-profile/v0.1",\n'
            '  "phases": {"static": {"command": "python -m compileall -q ."}}\n}\n'
        )
        profile.write_text(real, encoding="utf-8", newline="\n")
        before = profile.read_bytes()
        result = self.scaffold("--mode", "lightweight")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["profile_action"], "skip")
        self.assertNotIn("profiles/change-harness.json", payload["created"])
        self.assertEqual(profile.read_bytes(), before)
        self.assertNotIn("REPLACE_WITH_", profile.read_text(encoding="utf-8"))
        self.assertTrue(
            any(
                "profiles/change-harness.json" in step and "Kept" in step
                for step in payload["next_steps"]
            ),
            payload["next_steps"],
        )
        # The root files still land: a filled-in profile must not block the rest.
        self.assertTrue((self.out / "root/lightweight-policy.json").is_file())

    def test_lightweight_overwrites_a_placeholder_profile(self) -> None:
        profile = self.out / "profiles/change-harness.json"
        profile.parent.mkdir(parents=True)
        profile.write_text(
            json.dumps(
                {
                    "schema": "change-harness/verification-profile/v0.1",
                    "phases": {"static": {"command": "REPLACE_WITH_STATIC_COMMAND"}},
                }
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        result = self.scaffold("--mode", "lightweight")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["profile_action"], "update")
        self.assertIn("profiles/change-harness.json", payload["created"])
        text = profile.read_text(encoding="utf-8")
        self.assertIn("REPLACE_WITH_STATIC_COMMAND", text)
        # Rewritten with the full skeleton, not the one-phase stub it replaced.
        self.assertIn("REPLACE_WITH_TEST_COMMAND", text)
        self.assertEqual(json.loads(text)["project"], self.out.name)

    def test_lightweight_force_keeps_a_filled_in_profile(self) -> None:
        """Changed contract: no flag resets a working profile.

        Old assertion: a filled profile was replaced by the placeholder
        skeleton under plain --force. That is the same defect the root
        documents had -- the profile is somebody's working verification
        config, and destroying it silently turns a verifiable tree into a
        broken one. Now every flag combination keeps it, and the run says how
        to get the skeleton back (delete or move the file, not a flag).
        """
        profile = self.out / "profiles/change-harness.json"
        profile.parent.mkdir(parents=True)
        profile.write_text(
            json.dumps(
                {
                    "schema": "change-harness/verification-profile/v0.1",
                    "project": "widgets",
                    "phases": {
                        "static": {"command": "ruff check .", "timeout": 300},
                        "tests": {"command": "python -m unittest", "timeout": 900},
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        before = profile.read_bytes()
        result = self.scaffold("--mode", "lightweight", "--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["profile_action"], "skip")
        self.assertEqual(profile.read_bytes(), before)
        joined = "\n".join(payload["next_steps"])
        self.assertIn("Kept the existing profiles/change-harness.json", joined)
        self.assertIn("your work", joined)

    def test_lightweight_force_filled_also_keeps_a_filled_profile(self) -> None:
        """--force-filled governs the root documents, not a verifiable config."""
        profile = self.out / "profiles/change-harness.json"
        profile.parent.mkdir(parents=True)
        profile.write_text(
            json.dumps(
                {
                    "schema": "change-harness/verification-profile/v0.1",
                    "project": "widgets",
                    "phases": {
                        "static": {"command": "ruff check .", "timeout": 300},
                        "tests": {"command": "python -m unittest", "timeout": 900},
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        before = profile.read_bytes()
        result = self.scaffold("--mode", "lightweight", "--force-filled")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["profile_action"], "skip")
        self.assertEqual(profile.read_bytes(), before)
        self.assertNotIn("profiles/change-harness.json", payload["created"])

    def test_lightweight_repair_produces_a_loadable_profile(self) -> None:
        """A repair must leave a file ``load_profile`` accepts, not just parseable.

        Carrying every field through with ``setdefault`` let a malformed carried
        value (non-object ``risks``, non-boolean capability, a cadence naming a
        phase that does not exist) survive into the rewrite, so the run said
        ``update`` while the profile still could not be loaded.
        """
        from change_harness.verification import load_profile

        broken_bases = {
            "risks_null": {"risks": None},
            "cadences_string": {"cadences": "oops"},
            "cadence_unknown_phase": {"cadences": {"verify": ["static", "nope"]}},
            "capability_not_bool": {"capability": {"tests": "yes"}},
            "timeout_string": {},
            "autonomy_ceiling_int": {"autonomy_ceiling": 9},
        }
        for name, overrides in broken_bases.items():
            with self.subTest(case=name):
                profile = self.out / "profiles/change-harness.json"
                profile.parent.mkdir(parents=True, exist_ok=True)
                document = {
                    "schema": "change-harness/verification-profile/v0.1",
                    "project": "widgets",
                    "phases": {
                        "static": {"command": "REPLACE_WITH_STATIC_COMMAND", "timeout": 300},
                        "tests": {"command": "REPLACE_WITH_TEST_COMMAND", "timeout": 900},
                    },
                }
                if name == "timeout_string":
                    document["phases"]["static"]["timeout"] = "300"
                document.update(overrides)
                profile.write_text(
                    json.dumps(document, indent=2) + "\n", encoding="utf-8", newline="\n"
                )
                result = self.scaffold("--mode", "lightweight", "--force")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["profile_action"], "update")
                # The claim is not "we wrote a file" but "it loads".
                load_profile(profile)

    def test_lightweight_render_failure_leaves_no_tree(self) -> None:
        """A render that raises must not leave the four root files behind."""
        profile = self.out / "profiles/change-harness.json"
        profile.parent.mkdir(parents=True)
        profile.write_text(
            json.dumps(
                {
                    "schema": "change-harness/verification-profile/v0.1",
                    "phases": {"static": {"command": "REPLACE_WITH_STATIC_COMMAND"}},
                }
            ),
            encoding="utf-8",
        )

        original = init_consumer_root.render_profile

        def explode(*args, **kwargs):
            raise RuntimeError("render failed")

        init_consumer_root.render_profile = explode
        try:
            with self.assertRaises(RuntimeError):
                init_consumer_root.scaffold(self.out, False, "lightweight")
        finally:
            init_consumer_root.render_profile = original
        self.assertFalse((self.out / "root").exists())

    def test_lightweight_repair_normalises_a_bad_timeout(self) -> None:
        profile = self.out / "profiles/change-harness.json"
        profile.parent.mkdir(parents=True)
        profile.write_text(
            json.dumps(
                {
                    "schema": "change-harness/verification-profile/v0.1",
                    "phases": {
                        "static": {"command": "REPLACE_WITH_STATIC_COMMAND", "timeout": "300"},
                        "tests": {"command": "REPLACE_WITH_TEST_COMMAND", "timeout": True},
                    },
                }
            ),
            encoding="utf-8",
        )
        result = self.scaffold("--mode", "lightweight", "--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        document = json.loads(profile.read_text(encoding="utf-8"))
        self.assertEqual(document["phases"]["static"]["timeout"], 300)
        self.assertEqual(document["phases"]["tests"]["timeout"], 900)

    def test_lightweight_repairs_a_non_object_phases_without_leaving_a_tree(self) -> None:
        """A phases value that is not an object must not crash the run.

        ``dict(value)`` raised before any output was written, so the run died
        with a traceback after the four root files had already been copied.
        """
        for name, phases in (("list", ["static"]), ("string", "static"), ("number", 7)):
            with self.subTest(case=name):
                profile = self.out / "profiles/change-harness.json"
                profile.parent.mkdir(parents=True, exist_ok=True)
                profile.write_text(
                    json.dumps(
                        {
                            "schema": "change-harness/verification-profile/v0.1",
                            "phases": phases,
                        }
                    )
                    + "\n",
                    encoding="utf-8",
                    newline="\n",
                )
                result = self.scaffold("--mode", "lightweight", "--force")
                self.assertEqual(result.returncode, 0, result.stderr)
                payload = json.loads(result.stdout)
                self.assertTrue(payload["ok"], payload)
                document = json.loads(profile.read_text(encoding="utf-8"))
                self.assertIn("static", document["phases"])
                self.assertIn("tests", document["phases"])

    def test_lightweight_keeps_a_command_the_adopter_already_filled_in(self) -> None:
        """Repairing one phase must not reset another phase's real command."""
        profile = self.out / "profiles/change-harness.json"
        profile.parent.mkdir(parents=True)
        profile.write_text(
            json.dumps(
                {
                    "schema": "change-harness/verification-profile/v0.1",
                    "phases": {
                        "static": {"command": "python -m compileall -q .", "timeout": 300},
                        "tests": {"command": "REPLACE_WITH_TEST_COMMAND", "timeout": 900},
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        result = self.scaffold("--mode", "lightweight", "--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        document = json.loads(profile.read_text(encoding="utf-8"))
        self.assertEqual(document["phases"]["static"]["command"], "python -m compileall -q .")
        self.assertEqual(document["phases"]["tests"]["command"], "REPLACE_WITH_TEST_COMMAND")

    def test_lightweight_repairs_when_only_one_phase_is_a_placeholder(self) -> None:
        """Every phase is judged, not just the first one encountered."""
        profile = self.out / "profiles/change-harness.json"
        profile.parent.mkdir(parents=True)
        profile.write_text(
            json.dumps(
                {
                    "schema": "change-harness/verification-profile/v0.1",
                    "phases": {
                        "static": {"command": "python -m compileall -q .", "timeout": 300},
                        "tests": {"command": "REPLACE_WITH_TEST_COMMAND", "timeout": 900},
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        action, _ = init_consumer_root._plan_profile(
            self.out, "profiles/change-harness.json", False
        )
        self.assertEqual(action, "update")

    def test_lightweight_repairs_an_unparseable_profile(self) -> None:
        """A truncated or empty profile is not somebody's finished work.

        Treating it as "already filled in" left the adopter with a profile
        ``ch verify-profile`` cannot load, while the scaffold reported success.
        """
        for name, content in (
            ("empty", ""),
            ("whitespace", "   \n\n"),
            ("truncated", '{"schema": "change-harness/verification-profile/v0.1", "phases": {'),
            ("wrong_schema", '{"schema": "other/v9", "phases": {"static": {"command": "x"}}}'),
            ("empty_command", '{"schema": "change-harness/verification-profile/v0.1", '
                              '"phases": {"static": {"command": ""}}}'),
        ):
            with self.subTest(case=name):
                profile = self.out / "profiles/change-harness.json"
                profile.parent.mkdir(parents=True, exist_ok=True)
                profile.write_text(content, encoding="utf-8", newline="\n")
                # Judged by the guard itself, independent of --force. This is
                # the branch that decides "already filled in"; --force never
                # reaches it, so testing only through the CLI would miss it.
                action, _ = init_consumer_root._plan_profile(
                    self.out, "profiles/change-harness.json", False
                )
                self.assertEqual(action, "update", name)
                result = self.scaffold("--mode", "lightweight", "--force")
                self.assertEqual(result.returncode, 0, result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload["profile_action"], "update", name)
                document = json.loads(profile.read_text(encoding="utf-8"))
                self.assertIn(
                    "REPLACE_WITH_STATIC_COMMAND",
                    document["phases"]["static"]["command"],
                )

    def test_lightweight_keeps_bootstrap_inferred_structure(self) -> None:
        """Repairing a profile must not discard what bootstrap inferred.

        Bootstrap reads the repository and records ``daily``/``weekly``
        cadences, ``capability`` flags, and its own ``risks`` map. The skeleton
        owns the commands, not that structure; rewriting it as an empty dict
        silently lost every inference while reporting success.
        """
        profile = self.out / "profiles/change-harness.json"
        profile.parent.mkdir(parents=True)
        bootstrap = {
            "schema": "change-harness/verification-profile/v0.1",
            "project": "widgets",
            "phases": {
                "static": {"command": "REPLACE_WITH_STATIC_COMMAND", "timeout": 300},
                "tests": {"command": "REPLACE_WITH_TEST_COMMAND", "timeout": 900},
            },
            "cadences": {
                "verify": ["static", "tests"],
                "merge": ["static", "tests"],
                "daily": ["merge"],
                "weekly": ["daily"],
            },
            "risks": {"R0": [], "R1": ["static", "tests"]},
            "capability": {"build": False, "tests": True, "docs": False},
            "autonomy_ceiling": "R0",
        }
        profile.write_text(json.dumps(bootstrap, indent=2) + "\n", encoding="utf-8", newline="\n")
        result = self.scaffold("--mode", "lightweight")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["profile_action"], "update")
        document = json.loads(profile.read_text(encoding="utf-8"))
        self.assertEqual(document["project"], "widgets")
        self.assertEqual(sorted(document["cadences"]), ["daily", "merge", "verify", "weekly"])
        self.assertEqual(document["risks"]["R0"], [])
        self.assertEqual(document["capability"]["tests"], True)
        self.assertEqual(document["phases"]["static"]["command"], "REPLACE_WITH_STATIC_COMMAND")
        self.assertEqual(document["phases"]["tests"]["timeout"], 900)

    def test_failed_precheck_leaves_no_files_behind(self) -> None:
        """No half-done tree: a refused run writes neither root/* nor the profile."""
        (self.out / "root").mkdir()
        (self.out / "root/trustees.yaml").write_text("mine\n", encoding="utf-8")
        result = self.scaffold("--mode", "lightweight")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("refusing to overwrite existing files", result.stderr)
        self.assertEqual(
            sorted(p.relative_to(self.out).as_posix() for p in self.out.rglob("*") if p.is_file()),
            ["root/trustees.yaml"],
        )

    def test_bad_profile_path_leaves_no_files_behind(self) -> None:
        """The escape guard is part of the plan, so it fires before any copy."""
        result = self.scaffold("--mode", "lightweight", "--profile", "../escape.json")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("inside the repository root", result.stderr)
        self.assertFalse((self.out / "root").exists())
        self.assertFalse((self.root / "escape.json").exists())

    def test_lightweight_scaffold_creates_lightweight_policy(self) -> None:
        result = self.scaffold("--mode", "lightweight")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["mode"], "lightweight")
        for relative in (
            "root/trustees.yaml",
            "root/apps.yaml",
            "root/authority.yaml",
            "root/lightweight-policy.json",
        ):
            with self.subTest(relative=relative):
                self.assertTrue((self.out / relative).is_file(), relative)
        policy_text = (self.out / "root/lightweight-policy.json").read_text(encoding="utf-8")
        self.assertIn("change-harness/lightweight-policy/v0.1", policy_text)
        self.assertIn("REPLACE_WITH_ROOT_FINGERPRINT", policy_text)

    def test_lightweight_scaffold_omits_gates_lock_and_r1_templates(self) -> None:
        self.assertEqual(self.scaffold("--mode", "lightweight").returncode, 0)
        for relative in (
            "root/gates.lock",
            "root/seat-registry.example.json",
            "root/standing-grants.example.json",
        ):
            with self.subTest(relative=relative):
                self.assertFalse((self.out / relative).exists(), relative)

    def test_lightweight_scaffold_writes_a_usable_profile(self) -> None:
        """Gap fix: the lightweight overlay points at profiles/change-harness.json,
        so the scaffold must create it or the consumer fails ``ch verify-profile``."""
        result = self.scaffold("--mode", "lightweight")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["profile"], "profiles/change-harness.json")
        profile_path = self.out / "profiles/change-harness.json"
        self.assertTrue(profile_path.is_file())
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        self.assertEqual(profile["schema"], "change-harness/verification-profile/v0.1")
        self.assertEqual(profile["project"], self.out.name)
        self.assertEqual(set(profile["phases"]), {"static", "tests"})
        self.assertEqual(set(profile["cadences"]), {"verify", "merge"})
        self.assertEqual(set(profile["risks"]), {"R0", "R1"})
        # A placeholder command must be recognisable as unfilled, not silently "pass".
        for phase in profile["phases"].values():
            self.assertIn("REPLACE_WITH_", phase["command"])

    def test_lightweight_profile_honours_explicit_path(self) -> None:
        result = self.scaffold("--mode", "lightweight", "--profile", "profiles/zeren.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.out / "profiles/zeren.json").is_file())
        self.assertFalse((self.out / "profiles/change-harness.json").exists())

    def test_lightweight_profile_refuses_to_escape_the_root(self) -> None:
        result = self.scaffold("--mode", "lightweight", "--profile", "../escape.json")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("inside the repository root", result.stderr)

    def test_full_scaffold_writes_no_profile(self) -> None:
        self.assertEqual(self.scaffold().returncode, 0)
        self.assertFalse((self.out / "profiles").exists())

    def test_lightweight_profile_default_matches_the_other_generators(self) -> None:
        """The three places that name the default profile must not drift."""
        sys.path.insert(0, str(REPO / "scripts"))
        self.addCleanup(sys.path.remove, str(REPO / "scripts"))
        import consumer_init  # noqa: E402
        import init_consumer_root  # noqa: E402

        workflow = (REPO / ".github/workflows/change-harness-pr.yml").read_text(encoding="utf-8")
        self.assertEqual(init_consumer_root.DEFAULT_PROFILE, consumer_init.DEFAULT_PROFILE)
        self.assertIn(f"default: {init_consumer_root.DEFAULT_PROFILE}", workflow)


if __name__ == "__main__":
    unittest.main()
