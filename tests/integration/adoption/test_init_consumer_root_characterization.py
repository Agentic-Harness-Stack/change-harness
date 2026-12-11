"""Read-only characterization of ``scripts/init_consumer_root.py`` (#321).

This module pins the behaviour of the consumer ``root/`` scaffolder: the
template maps, the fail-closed guards, the placeholder verification profile,
the file plan, the copy/overwrite rules and the CLI JSON contract.

Why a characterization test is needed here: the existing
``test_init_consumer_root.py`` drives the script through ``subprocess``, so
branch coverage cannot see inside the child process. Measured coverage of
``scripts/init_consumer_root.py`` was 24% (63 of 89 statements uncovered).

Discipline (matching the earlier #321 PRs):

* **Zero production changes.** One new ``tests/`` file; the pinned gate script
  is only READ, loaded in memory.
* The script is loaded with ``importlib.util.spec_from_file_location`` under a
  private module name, so ``if __name__ == "__main__"`` never fires and
  ``sys.modules['init_consumer_root']`` / ``sys.path`` stay untouched.
* No test-to-test imports, no ``helpers.py`` dependency, no reserved fixture
  names, no bare ``assert``. External effects (``shutil.copyfile`` and
  ``Path.write_text``) are confined to ``tempfile.TemporaryDirectory``.
* No network, no repository writes, no subprocess.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_REPO = repo_root()
_SCRIPT = _REPO / "scripts" / "init_consumer_root.py"

_SPEC = importlib.util.spec_from_file_location(
    "_ch_init_consumer_root_under_test", _SCRIPT
)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError("cannot load scripts/init_consumer_root.py")
te = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(te)

FULL_EXPECTED = {
    "trustees.example.yaml": "root/trustees.yaml",
    "apps.example.yaml": "root/apps.yaml",
    "authority.example.yaml": "root/authority.yaml",
    "gates.example.yaml": "root/gates.lock",
    "seat-registry.example.json": "root/seat-registry.example.json",
    "standing-grants.example.json": "root/standing-grants.example.json",
}

LIGHT_EXPECTED = {
    "trustees.example.yaml": "root/trustees.yaml",
    "apps.example.yaml": "root/apps.yaml",
    "authority.example.yaml": "root/authority.yaml",
    "lightweight-policy.example.json": "root/lightweight-policy.json",
}

LIVE_ARTIFACT_NAMES = (
    "trust-policy.json",
    "trust-policy.bundle",
    "trusted-evidence.pub",
    "trusted-permit.pub",
    "trustees.public.pem",
    "self-hosted.json",
)


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.out = self.base / "consumer"
        self.out.mkdir()

    def _args(self, *extra: str) -> list[str]:
        return ["--out", str(self.out), *extra]

    def _invoke(self, *extra: str) -> tuple[int, str, str]:
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = te.main(self._args(*extra))
        return rc, out_buf.getvalue(), err_buf.getvalue()

    def _template_dir(self, *names: str) -> Path:
        """Build an isolated template directory containing exactly ``names``."""
        directory = self.base / "fake-templates"
        directory.mkdir()
        for name in names:
            (directory / name).write_text("stub:" + name + "\n", encoding="utf-8")
        return directory


class TemplateContractTests(_Base):
    def test_full_templates_are_exactly_the_six_placeholders(self) -> None:
        self.assertEqual(te.FULL_TEMPLATES, FULL_EXPECTED)

    def test_lightweight_templates_are_exactly_the_four_placeholders(self) -> None:
        self.assertEqual(te.LIGHTWEIGHT_TEMPLATES, LIGHT_EXPECTED)

    def test_every_template_name_carries_the_example_infix(self) -> None:
        for mapping in (te.FULL_TEMPLATES, te.LIGHTWEIGHT_TEMPLATES):
            for name in mapping:
                with self.subTest(name=name):
                    self.assertIn(te.TEMPLATE_INFIX, name)

    def test_template_targets_all_land_under_root(self) -> None:
        for mapping in (te.FULL_TEMPLATES, te.LIGHTWEIGHT_TEMPLATES):
            for target in mapping.values():
                with self.subTest(target=target):
                    self.assertTrue(target.startswith("root/"))

    def test_full_and_lightweight_share_three_common_templates(self) -> None:
        common = set(te.FULL_TEMPLATES) & set(te.LIGHTWEIGHT_TEMPLATES)
        self.assertEqual(common, {
            "trustees.example.yaml", "apps.example.yaml", "authority.example.yaml",
        })
        for name in common:
            self.assertEqual(te.FULL_TEMPLATES[name], te.LIGHTWEIGHT_TEMPLATES[name])

    def test_default_profile_is_the_shared_constant(self) -> None:
        self.assertEqual(te.DEFAULT_PROFILE, "profiles/change-harness.json")

    def test_profile_constants(self) -> None:
        self.assertEqual(te.TEMPLATE_INFIX, ".example.")
        self.assertEqual(te.PROFILE_PLACEHOLDER, "REPLACE_WITH_")
        self.assertEqual(te.PROFILE_SCHEMA, "change-harness/verification-profile/v0.1")

    def test_next_steps_are_distinct_and_non_empty(self) -> None:
        self.assertEqual(len(te.FULL_NEXT_STEPS), 7)
        self.assertEqual(len(te.LIGHTWEIGHT_NEXT_STEPS), 7)
        self.assertIsInstance(te.FULL_NEXT_STEPS, tuple)
        self.assertIsInstance(te.LIGHTWEIGHT_NEXT_STEPS, tuple)
        self.assertNotEqual(te.FULL_NEXT_STEPS, te.LIGHTWEIGHT_NEXT_STEPS)
        for steps in (te.FULL_NEXT_STEPS, te.LIGHTWEIGHT_NEXT_STEPS):
            self.assertTrue(all(isinstance(step, str) and step for step in steps))
            self.assertTrue(any("root_ceremony" in step for step in steps))

    def test_next_steps_differ_on_the_layout_specific_pin_and_policy(self) -> None:
        full_blob = " ".join(te.FULL_NEXT_STEPS)
        light_blob = " ".join(te.LIGHTWEIGHT_NEXT_STEPS)
        self.assertIn("gates.lock", full_blob)
        self.assertNotIn("gates.lock", light_blob)
        self.assertIn("lightweight-policy.json", light_blob)
        self.assertNotIn("lightweight-policy.json", full_blob)

    def test_no_live_artifact_is_ever_a_template_target(self) -> None:
        targets = " ".join(
            list(te.FULL_TEMPLATES.values()) + list(te.LIGHTWEIGHT_TEMPLATES.values())
        )
        for artifact in LIVE_ARTIFACT_NAMES:
            with self.subTest(artifact=artifact):
                self.assertNotIn(artifact, targets)

    def test_scaffold_error_is_a_plain_exception(self) -> None:
        self.assertTrue(issubclass(te.ScaffoldError, Exception))
        self.assertIsNot(te.ScaffoldError, Exception)


class ResolveAndGuardTests(_Base):
    def test_resolve_out_returns_the_absolute_path_for_an_existing_dir(self) -> None:
        self.assertEqual(te.resolve_out(self.out), self.out.resolve())

    def test_resolve_out_rejects_a_missing_directory(self) -> None:
        missing = self.base / "does-not-exist"
        with self.assertRaises(te.ScaffoldError) as ctx:
            te.resolve_out(missing)
        self.assertIn("--out must be an existing directory", str(ctx.exception))
        self.assertIn(str(missing.resolve()), str(ctx.exception))

    def test_resolve_out_rejects_a_regular_file(self) -> None:
        regular = self.base / "regular.txt"
        regular.write_text("x\n", encoding="utf-8")
        with self.assertRaises(te.ScaffoldError) as ctx:
            te.resolve_out(regular)
        self.assertIn("--out must be an existing directory", str(ctx.exception))

    def test_check_not_self_hosted_passes_without_the_marker(self) -> None:
        self.assertIsNone(te.check_not_self_hosted(self.out))

    def test_check_not_self_hosted_rejects_the_marker(self) -> None:
        marker = self.out / "root" / "self-hosted.json"
        marker.parent.mkdir()
        marker.write_text("{}\n", encoding="utf-8")
        with self.assertRaises(te.ScaffoldError) as ctx:
            te.check_not_self_hosted(self.out)
        self.assertIn("deployment instance, not a consumer tree", str(ctx.exception))
        self.assertIn(str(marker), str(ctx.exception))

    def test_templates_for_lightweight(self) -> None:
        self.assertIs(te.templates_for("lightweight"), te.LIGHTWEIGHT_TEMPLATES)

    def test_templates_for_full_and_any_other_mode_use_full(self) -> None:
        for mode in ("full", "r1", "", "unknown"):
            with self.subTest(mode=mode):
                self.assertIs(te.templates_for(mode), te.FULL_TEMPLATES)


class ProfileRenderTests(_Base):
    def test_render_profile_returns_indented_json_with_a_trailing_newline(self) -> None:
        text = te.render_profile("demo")
        self.assertTrue(text.endswith("\n"))
        self.assertIn('\n  "schema":', text)
        self.assertIsInstance(json.loads(text), dict)

    def test_render_profile_exact_structure(self) -> None:
        profile = json.loads(te.render_profile("demo"))
        self.assertEqual(profile, {
            "schema": "change-harness/verification-profile/v0.1",
            "project": "demo",
            "phases": {
                "static": {"command": "REPLACE_WITH_STATIC_COMMAND", "timeout": 300},
                "tests": {"command": "REPLACE_WITH_TEST_COMMAND", "timeout": 900},
            },
            "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
            "risks": {"R0": ["static"], "R1": ["static", "tests"]},
            "capability": {},
            "autonomy_ceiling": "R0",
        })

    def test_render_profile_commands_are_exact_placeholders(self) -> None:
        phases = json.loads(te.render_profile("demo"))["phases"]
        self.assertEqual(phases["static"]["command"], "REPLACE_WITH_STATIC_COMMAND")
        self.assertEqual(phases["tests"]["command"], "REPLACE_WITH_TEST_COMMAND")

    def test_render_profile_every_command_is_unfilled(self) -> None:
        phases = json.loads(te.render_profile("demo"))["phases"]
        for name, phase in phases.items():
            with self.subTest(phase=name):
                self.assertTrue(phase["command"].startswith(te.PROFILE_PLACEHOLDER))

    def test_render_profile_timeouts(self) -> None:
        phases = json.loads(te.render_profile("demo"))["phases"]
        self.assertEqual(phases["static"]["timeout"], 300)
        self.assertEqual(phases["tests"]["timeout"], 900)

    def test_render_profile_cadences(self) -> None:
        cadences = json.loads(te.render_profile("demo"))["cadences"]
        self.assertEqual(set(cadences), {"verify", "merge"})
        self.assertEqual(cadences["verify"], ["static", "tests"])
        self.assertEqual(cadences["merge"], ["static", "tests"])

    def test_render_profile_risks_escalate_from_r0_to_r1(self) -> None:
        risks = json.loads(te.render_profile("demo"))["risks"]
        self.assertEqual(set(risks), {"R0", "R1"})
        self.assertEqual(risks["R0"], ["static"])
        self.assertEqual(risks["R1"], ["static", "tests"])

    def test_render_profile_capability_is_empty_and_ceiling_is_r0(self) -> None:
        profile = json.loads(te.render_profile("demo"))
        self.assertEqual(profile["capability"], {})
        self.assertEqual(profile["autonomy_ceiling"], "R0")

    def test_render_profile_schema_matches_the_constant(self) -> None:
        self.assertEqual(json.loads(te.render_profile("demo"))["schema"], te.PROFILE_SCHEMA)

    def test_render_profile_uses_the_repo_name_as_project(self) -> None:
        for name in ("demo", "another-repo", "a"):
            with self.subTest(name=name):
                self.assertEqual(json.loads(te.render_profile(name))["project"], name)

    def test_render_profile_only_varies_the_project(self) -> None:
        first = json.loads(te.render_profile("one"))
        second = json.loads(te.render_profile("two"))
        first.pop("project")
        second.pop("project")
        self.assertEqual(first, second)


class PlanTests(_Base):
    def test_plan_files_full_lists_six_pairs_in_template_order(self) -> None:
        plan = te.plan_files(self.out, "full")
        self.assertEqual(
            [source.name for source, _ in plan], list(te.FULL_TEMPLATES)
        )
        self.assertEqual(
            [target.relative_to(self.out).as_posix() for _, target in plan],
            list(te.FULL_TEMPLATES.values()),
        )

    def test_plan_files_lightweight_lists_four_pairs(self) -> None:
        plan = te.plan_files(self.out, "lightweight")
        self.assertEqual(len(plan), 4)
        self.assertEqual(
            [source.name for source, _ in plan], list(te.LIGHTWEIGHT_TEMPLATES)
        )

    def test_plan_files_sources_live_in_the_template_dir(self) -> None:
        for source, _ in te.plan_files(self.out, "full"):
            with self.subTest(source=source.name):
                self.assertEqual(source.parent, te.TEMPLATE_DIR)
                self.assertTrue(source.is_file())

    def test_plan_files_targets_live_under_out(self) -> None:
        for _, target in te.plan_files(self.out, "full"):
            self.assertEqual(target.parent.parent, self.out)

    def test_plan_files_reports_missing_templates_sorted(self) -> None:
        empty = self._template_dir()
        with mock.patch.object(te, "TEMPLATE_DIR", empty):
            with self.assertRaises(te.ScaffoldError) as ctx:
                te.plan_files(self.out, "full")
        message = str(ctx.exception)
        self.assertIn("missing templates in", message)
        for name in sorted(te.FULL_TEMPLATES):
            self.assertIn(name, message)

    def test_plan_files_rejects_non_template_names(self) -> None:
        directory = self._template_dir("plain.yaml")
        with mock.patch.object(te, "TEMPLATE_DIR", directory), mock.patch.object(
            te, "FULL_TEMPLATES", {"plain.yaml": "root/plain.yaml"}
        ):
            with self.assertRaises(te.ScaffoldError) as ctx:
                te.plan_files(self.out, "full")
        self.assertIn("refusing to copy a non-template file: plain.yaml", str(ctx.exception))

    def test_plan_files_missing_is_checked_before_the_infix_guard(self) -> None:
        empty = self._template_dir()
        with mock.patch.object(te, "TEMPLATE_DIR", empty), mock.patch.object(
            te, "FULL_TEMPLATES", {"plain.yaml": "root/plain.yaml"}
        ):
            with self.assertRaises(te.ScaffoldError) as ctx:
                te.plan_files(self.out, "full")
        self.assertIn("missing templates in", str(ctx.exception))
        self.assertNotIn("non-template", str(ctx.exception))

    def test_conflicts_is_empty_when_no_target_exists(self) -> None:
        self.assertEqual(te.conflicts(te.plan_files(self.out, "full")), [])

    def test_conflicts_lists_only_existing_targets(self) -> None:
        plan = te.plan_files(self.out, "full")
        (self.out / "root").mkdir()
        (self.out / "root" / "trustees.yaml").write_text("mine\n", encoding="utf-8")
        (self.out / "root" / "apps.yaml").write_text("mine\n", encoding="utf-8")
        found = te.conflicts(plan)
        self.assertEqual(len(found), 2)
        self.assertTrue(all(isinstance(item, str) for item in found))
        self.assertTrue(any(item.endswith("root/trustees.yaml") or item.endswith("root" + os.sep + "trustees.yaml") for item in found))
        self.assertTrue(any(item.endswith("root/apps.yaml") or item.endswith("root" + os.sep + "apps.yaml") for item in found))

    def test_conflicts_returns_absolute_path_strings(self) -> None:
        plan = te.plan_files(self.out, "full")
        (self.out / "root").mkdir()
        (self.out / "root" / "trustees.yaml").write_text("mine\n", encoding="utf-8")
        for item in te.conflicts(plan):
            self.assertTrue(Path(item).is_absolute())


class ScaffoldTests(_Base):
    def test_full_scaffold_copies_the_template_bytes(self) -> None:
        result = te.scaffold(self.out, False, "full")
        self.assertEqual(result["mode"], "full")
        for name, relative in te.FULL_TEMPLATES.items():
            with self.subTest(name=name):
                self.assertEqual(
                    (self.out / relative).read_bytes(),
                    (te.TEMPLATE_DIR / name).read_bytes(),
                )

    def test_full_scaffold_result_shape(self) -> None:
        result = te.scaffold(self.out, False, "full")
        self.assertEqual(
            set(result),
            {
                "mode",
                "created",
                "profile",
                "profile_action",
                "skipped_filled",
                "next_steps",
            },
        )
        self.assertEqual(result["created"], sorted(result["created"]))
        self.assertEqual(result["created"], sorted(te.FULL_TEMPLATES.values()))
        self.assertIsNone(result["profile"])
        self.assertIsNone(result["profile_action"])
        self.assertEqual(result["next_steps"], list(te.FULL_NEXT_STEPS))

    def test_full_scaffold_writes_no_profile_directory(self) -> None:
        te.scaffold(self.out, False, "full")
        self.assertFalse((self.out / "profiles").exists())

    def test_full_scaffold_writes_no_live_artifacts(self) -> None:
        te.scaffold(self.out, False, "full")
        for artifact in LIVE_ARTIFACT_NAMES:
            with self.subTest(artifact=artifact):
                self.assertFalse((self.out / "root" / artifact).exists())

    def test_full_scaffold_ignores_an_explicit_profile_argument(self) -> None:
        result = te.scaffold(self.out, False, "full", "profiles/ignored.json")
        self.assertIsNone(result["profile"])
        self.assertFalse((self.out / "profiles").exists())

    def test_lightweight_scaffold_creates_four_root_files_and_the_profile(self) -> None:
        te.scaffold(self.out, False, "lightweight")
        for relative in te.LIGHTWEIGHT_TEMPLATES.values():
            self.assertTrue((self.out / relative).is_file(), relative)
        self.assertTrue((self.out / te.DEFAULT_PROFILE).is_file())

    def test_lightweight_scaffold_result_shape(self) -> None:
        result = te.scaffold(self.out, False, "lightweight")
        self.assertEqual(result["mode"], "lightweight")
        self.assertEqual(result["profile"], te.DEFAULT_PROFILE)
        self.assertEqual(result["created"], sorted(result["created"]))
        expected = sorted(
            list(te.LIGHTWEIGHT_TEMPLATES.values()) + [te.DEFAULT_PROFILE]
        )
        self.assertEqual(result["created"], expected)
        self.assertEqual(result["next_steps"][:-1], list(te.LIGHTWEIGHT_NEXT_STEPS))
        self.assertEqual(len(result["next_steps"]), len(te.LIGHTWEIGHT_NEXT_STEPS) + 1)
        last = result["next_steps"][-1]
        self.assertIn(te.PROFILE_PLACEHOLDER, last)
        self.assertIn(te.DEFAULT_PROFILE, last)

    def test_lightweight_profile_content_equals_render_profile(self) -> None:
        te.scaffold(self.out, False, "lightweight")
        self.assertEqual(
            (self.out / te.DEFAULT_PROFILE).read_text(encoding="utf-8"),
            te.render_profile(self.out.name),
        )

    def test_lightweight_honours_an_explicit_profile_path(self) -> None:
        result = te.scaffold(self.out, False, "lightweight", "profiles/zeren.json")
        self.assertEqual(result["profile"], "profiles/zeren.json")
        self.assertTrue((self.out / "profiles" / "zeren.json").is_file())
        self.assertFalse((self.out / te.DEFAULT_PROFILE).exists())
        self.assertIn("profiles/zeren.json", result["created"])
        self.assertIn("profiles/zeren.json", result["next_steps"][-1])

    def test_lightweight_creates_nested_profile_parents(self) -> None:
        te.scaffold(self.out, False, "lightweight", "deep/nested/profile.json")
        self.assertTrue((self.out / "deep" / "nested" / "profile.json").is_file())

    def test_scaffold_refuses_existing_targets_without_force(self) -> None:
        (self.out / "root").mkdir()
        keeper = self.out / "root" / "trustees.yaml"
        keeper.write_text("mine\n", encoding="utf-8")
        with self.assertRaises(te.ScaffoldError) as ctx:
            te.scaffold(self.out, False, "full")
        self.assertIn("refusing to overwrite existing files:", str(ctx.exception))
        self.assertIn("root/trustees.yaml", str(ctx.exception).replace(os.sep, "/"))
        self.assertEqual(keeper.read_text(encoding="utf-8"), "mine\n")
        self.assertFalse((self.out / "root" / "apps.yaml").exists())

    def test_scaffold_force_overwrites_existing_targets(self) -> None:
        """Changed contract: --force only replaces files still carrying a marker.

        Old assertion: a target containing ``mine`` came back as the template
        bytes. The new one seeds a *placeholder* file (which --force is still
        meant to replace) and pins that a marker-less file is left alone.
        """
        (self.out / "root").mkdir()
        (self.out / "root" / "trustees.yaml").write_text(
            "trustees:\n  - id: REPLACE_WITH_YOUR_TRUSTEE_ID\n", encoding="utf-8"
        )
        result = te.scaffold(self.out, True, "full")
        self.assertEqual(result["mode"], "full")
        self.assertEqual(
            (self.out / "root" / "trustees.yaml").read_bytes(),
            (te.TEMPLATE_DIR / "trustees.example.yaml").read_bytes(),
        )

    def test_scaffold_force_leaves_a_filled_target_alone(self) -> None:
        """Changed contract: --force skips a file with no placeholder marker.

        Old assertion (test_scaffold_force_overwrites_existing_targets) wrote
        ``mine`` and expected the template back -- that unconditional overwrite
        is the defect. Without --force-filled the file must stay byte-identical.
        """
        (self.out / "root").mkdir()
        keeper = self.out / "root" / "trustees.yaml"
        keeper.write_text("mine\n", encoding="utf-8")
        before = keeper.read_bytes()
        result = te.scaffold(self.out, True, "full")
        self.assertEqual(keeper.read_bytes(), before)
        self.assertIn("root/trustees.yaml", result["skipped_filled"])
        self.assertNotIn("root/trustees.yaml", result["created"])

    def test_lightweight_refuses_a_profile_that_escapes_the_root(self) -> None:
        with self.assertRaises(te.ScaffoldError) as ctx:
            te.scaffold(self.out, False, "lightweight", "../escape.json")
        self.assertIn(
            "--profile must resolve inside the repository root: ../escape.json",
            str(ctx.exception),
        )
        self.assertFalse((self.base / "escape.json").exists())

    def test_profile_escape_fails_after_the_root_files_were_copied(self) -> None:
        # The escape is rejected during planning, so nothing is copied: a failed
        # run must not leave a half-scaffolded tree behind.
        with self.assertRaises(te.ScaffoldError):
            te.scaffold(self.out, False, "lightweight", "../escape.json")
        self.assertFalse((self.out / "root").exists())

    def test_lightweight_repairs_an_unparseable_profile_without_force(self) -> None:
        """Changed contract: a file that does not parse is not "filled in".

        The scaffold used to treat anything without the REPLACE_WITH_ marker as
        the adopter's finished work, so a truncated or empty profile was kept
        while the run reported success -- and ``ch verify-profile`` then failed
        to load it. The decision is now whether the profile is *usable*, so an
        unparseable file is repaired.
        """
        target = self.out / te.DEFAULT_PROFILE
        target.parent.mkdir(parents=True)
        target.write_text("mine\n", encoding="utf-8")
        result = te.scaffold(self.out, False, "lightweight")
        self.assertEqual(result["profile_action"], "update")
        self.assertIn(te.DEFAULT_PROFILE, result["created"])
        self.assertIn("REPLACE_WITH_STATIC_COMMAND", target.read_text(encoding="utf-8"))

    def test_lightweight_keeps_a_usable_profile_without_force(self) -> None:
        """A profile that loads is somebody's work; it must survive untouched."""
        target = self.out / te.DEFAULT_PROFILE
        target.parent.mkdir(parents=True)
        usable = json.dumps(
            {
                "schema": te.PROFILE_SCHEMA,
                "project": "widgets",
                "phases": {
                    "static": {"command": "python -m compileall -q .", "timeout": 300},
                    "tests": {"command": "python -m unittest", "timeout": 900},
                },
            },
            indent=2,
        ) + "\n"
        target.write_text(usable, encoding="utf-8")
        before = target.read_bytes()
        result = te.scaffold(self.out, False, "lightweight")
        self.assertEqual(result["profile_action"], "skip")
        self.assertNotIn(te.DEFAULT_PROFILE, result["created"])
        self.assertEqual(target.read_bytes(), before)

    def test_lightweight_replaces_an_existing_placeholder_profile(self) -> None:
        target = self.out / te.DEFAULT_PROFILE
        target.parent.mkdir(parents=True)
        target.write_text('{"static": "REPLACE_WITH_STATIC_COMMAND"}\n', encoding="utf-8")
        result = te.scaffold(self.out, False, "lightweight")
        self.assertEqual(result["profile_action"], "update")
        self.assertIn(te.DEFAULT_PROFILE, result["created"])
        # Changed contract: the stub on disk (no phases object) contributes
        # nothing to the repair, so this is the plain skeleton.
        self.assertEqual(
            target.read_text(encoding="utf-8"), te.render_profile(self.out.name)
        )

    def test_lightweight_force_overwrites_an_existing_profile(self) -> None:
        target = self.out / te.DEFAULT_PROFILE
        target.parent.mkdir(parents=True)
        target.write_text("mine\n", encoding="utf-8")
        te.scaffold(self.out, True, "lightweight")
        self.assertEqual(
            target.read_text(encoding="utf-8"), te.render_profile(self.out.name)
        )

    def test_scaffold_propagates_a_missing_template_error(self) -> None:
        empty = self._template_dir()
        with mock.patch.object(te, "TEMPLATE_DIR", empty):
            with self.assertRaises(te.ScaffoldError) as ctx:
                te.scaffold(self.out, False, "full")
        self.assertIn("missing templates in", str(ctx.exception))


class MainTests(_Base):
    def test_main_full_default_success_payload(self) -> None:
        rc, stdout, stderr = self._invoke()
        self.assertEqual(rc, 0)
        self.assertEqual(stderr, "")
        payload = json.loads(stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["mode"], "full")
        self.assertIsNone(payload["profile"])
        self.assertEqual(payload["created"], sorted(te.FULL_TEMPLATES.values()))
        self.assertEqual(payload["next_steps"], list(te.FULL_NEXT_STEPS))

    def test_main_stdout_is_indented_json(self) -> None:
        _, stdout, _ = self._invoke()
        self.assertTrue(stdout.endswith("\n"))
        self.assertIn('\n  "ok": true', stdout)

    def test_main_success_writes_nothing_to_stderr(self) -> None:
        cases = ((), ("--mode", "lightweight"), ("--force",))
        for index, extra in enumerate(cases):
            with self.subTest(extra=extra):
                self.out = self.base / f"consumer-{index}"
                self.out.mkdir()
                rc, _, stderr = self._invoke(*extra)
                self.assertEqual(rc, 0)
                self.assertEqual(stderr, "")

    def test_main_second_run_without_force_is_fail_closed(self) -> None:
        # A full scaffold leaves root/* behind, so re-running (or switching to
        # lightweight) without --force hits the overwrite guard.
        self.assertEqual(self._invoke()[0], 0)
        rc, stdout, stderr = self._invoke("--mode", "lightweight")
        self.assertEqual(rc, 1)
        self.assertEqual(stdout, "")
        self.assertIn(
            "refusing to overwrite existing files", json.loads(stderr)["error"]
        )

    def test_main_lightweight_success_payload(self) -> None:
        rc, stdout, _ = self._invoke("--mode", "lightweight")
        self.assertEqual(rc, 0)
        payload = json.loads(stdout)
        self.assertEqual(payload["mode"], "lightweight")
        self.assertEqual(payload["profile"], te.DEFAULT_PROFILE)
        self.assertIn(te.DEFAULT_PROFILE, payload["created"])
        self.assertEqual(len(payload["next_steps"]), len(te.LIGHTWEIGHT_NEXT_STEPS) + 1)

    def test_main_explicit_full_matches_the_default(self) -> None:
        _, default_out, _ = self._invoke()
        # --force is no longer an unconditional overwrite, so it is not the way
        # to ask for "the same result again"; a clean tree in another dir is.
        self.out = self.base / "consumer-explicit"
        self.out.mkdir()
        rc, explicit_out, _ = self._invoke("--mode", "full")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(explicit_out)["created"], json.loads(default_out)["created"])

    def test_main_forwards_force(self) -> None:
        """Changed contract: --force forwards overwrite *of placeholders*.

        Old assertion wrote ``mine`` and expected the template back; that real
        value is exactly what --force must not destroy. The forwarded-behaviour
        claim now uses a still-placeholder file, and the preservation is pinned.
        """
        (self.out / "root").mkdir()
        (self.out / "root" / "trustees.yaml").write_text(
            "trustees:\n  - id: REPLACE_WITH_YOUR_TRUSTEE_ID\n", encoding="utf-8"
        )
        (self.out / "root" / "apps.yaml").write_text("mine\n", encoding="utf-8")
        rc, stdout, _ = self._invoke("--force")
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(stdout)["ok"])
        self.assertEqual(
            (self.out / "root" / "trustees.yaml").read_bytes(),
            (te.TEMPLATE_DIR / "trustees.example.yaml").read_bytes(),
        )
        self.assertEqual((self.out / "root" / "apps.yaml").read_text(encoding="utf-8"), "mine\n")

    def test_main_forwards_profile(self) -> None:
        rc, stdout, _ = self._invoke(
            "--mode", "lightweight", "--profile", "profiles/custom.json"
        )
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(stdout)["profile"], "profiles/custom.json")
        self.assertTrue((self.out / "profiles" / "custom.json").is_file())

    def test_main_missing_out_is_fail_closed(self) -> None:
        missing = self.base / "gone"
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = te.main(["--out", str(missing)])
        self.assertEqual(rc, 1)
        self.assertEqual(out_buf.getvalue(), "")
        payload = json.loads(err_buf.getvalue())
        self.assertFalse(payload["ok"])
        self.assertIn("existing directory", payload["error"])

    def test_main_self_hosted_tree_is_fail_closed(self) -> None:
        marker = self.out / "root" / "self-hosted.json"
        marker.parent.mkdir()
        marker.write_text("{}\n", encoding="utf-8")
        rc, stdout, stderr = self._invoke("--force")
        self.assertEqual(rc, 1)
        self.assertEqual(stdout, "")
        self.assertIn("deployment instance", json.loads(stderr)["error"])

    def test_main_conflict_is_fail_closed(self) -> None:
        (self.out / "root").mkdir()
        (self.out / "root" / "trustees.yaml").write_text("mine\n", encoding="utf-8")
        rc, stdout, stderr = self._invoke()
        self.assertEqual(rc, 1)
        self.assertEqual(stdout, "")
        self.assertIn(
            "refusing to overwrite existing files", json.loads(stderr)["error"]
        )

    def test_main_profile_escape_is_fail_closed(self) -> None:
        rc, stdout, stderr = self._invoke(
            "--mode", "lightweight", "--profile", "../escape.json"
        )
        self.assertEqual(rc, 1)
        self.assertEqual(stdout, "")
        self.assertIn(
            "inside the repository root", json.loads(stderr)["error"]
        )

    def test_main_error_payload_is_indented_json(self) -> None:
        marker = self.out / "root" / "self-hosted.json"
        marker.parent.mkdir()
        marker.write_text("{}\n", encoding="utf-8")
        _, _, stderr = self._invoke()
        self.assertIn('\n  "ok": false', stderr)
        self.assertIn('\n  "error":', stderr)

    def test_main_rejects_an_unknown_mode(self) -> None:
        err_buf = io.StringIO()
        with contextlib.redirect_stderr(err_buf):
            with self.assertRaises(SystemExit) as ctx:
                te.main(self._args("--mode", "bogus"))
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("invalid choice", err_buf.getvalue())

    def test_main_requires_out(self) -> None:
        err_buf = io.StringIO()
        with contextlib.redirect_stderr(err_buf):
            with self.assertRaises(SystemExit) as ctx:
                te.main([])
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("--out", err_buf.getvalue())

    def test_main_rejects_a_missing_out_value(self) -> None:
        err_buf = io.StringIO()
        with contextlib.redirect_stderr(err_buf):
            with self.assertRaises(SystemExit) as ctx:
                te.main(["--out"])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
