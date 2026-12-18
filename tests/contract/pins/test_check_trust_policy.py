from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
SCRIPT = REPO / "scripts" / "check_trust_policy.py"
FIXTURE_DIRS = ("root", "spec/admission/schemas")
VERIFIER = "src/change_harness/verification/verify.py"
SELF_HOSTED_MARKER = "root/self-hosted.json"


def load_module():
    spec = importlib.util.spec_from_file_location("check_trust_policy_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def copy_repo(destination: Path) -> None:
    """Copy the pinned files, the R2 allowlist, and their fixtures into a temp root.

    ``GATE_SCRIPT_FILES`` reaches into ``src/change_harness`` for the gate-critical
    modules (see ``tools/live_pins.py --list-inputs``), so copying the directory
    wholesale would bring in R2 modules and trip ``gate-scripts-extra``.
    """
    module = load_module()
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for relative in FIXTURE_DIRS:
        shutil.copytree(REPO / relative, destination / relative, ignore=ignore)
    for relative in (
        module.GATE_SCRIPT_FILES + module.GATE_R2_ALLOWLIST + module.GATE_WORKFLOW_FILES
    ):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((REPO / relative).read_bytes())


GIT = ("git", "-c", "core.autocrlf=false")


def git_init(root: Path) -> None:
    subprocess.run([*GIT, "init", "-q"], cwd=root, check=True)


def git_add(root: Path, *relative: str) -> None:
    subprocess.run([*GIT, "-C", str(root), "add", "--", *relative], check=True)


def git_add_all(root: Path) -> None:
    subprocess.run([*GIT, "-C", str(root), "add", "-A"], check=True)


def run_check_raw(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
    )


def run_check(root: Path) -> subprocess.CompletedProcess[str]:
    return run_check_raw(
        "--root-dir",
        str(root),
        "--policy",
        str(root / "root/trust-policy.json"),
        "--gates",
        str(root / "root/gates.lock"),
        "--trustees",
        str(root / "root/trustees.yaml"),
        "--evidence-pub",
        str(root / "root/trusted-evidence.pub"),
        "--permit-pub",
        str(root / "root/trusted-permit.pub"),
    )


def change_policy(*c0: str) -> dict:
    """Minimal change policy mirroring `policies/change-harness.policy.json`."""
    return {
        "schema": "change-harness/policy/v0.1",
        "default_risk": "C0",
        "c0": list(c0),
        "r3": [],
        "r2": ["src/**"],
        "r1": [],
        "r0": [],
    }


class TrustPolicyGatePinningTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        copy_repo(self.root)

    def assert_failed_with(self, result: subprocess.CompletedProcess[str], token: str) -> None:
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(token, result.stderr)

    def track_fixture_tree(self) -> None:
        """Commit the fixture and let it under-declare its own pin.

        A committed tree may legitimately carry a stale ``gate_scripts_digest`` -
        that is exactly what happened on main at ``0714af8`` - and every pin test
        except the pin comparison must still work from that state.
        """
        git_init(self.root)
        git_add_all(self.root)
        subprocess.run(
            [
                *GIT,
                "-C",
                str(self.root),
                "-c",
                "user.name=fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "commit",
                "-q",
                "-m",
                "fixture",
            ],
            check=True,
        )

    def declare_gate_scripts(self, digest: str) -> None:
        gates_path = self.root / "root/gates.lock"
        gates_path.write_text(
            re.sub(
                r"^(\s*gate_scripts_digest:\s*)\S+$",
                lambda match: match.group(1) + digest,
                gates_path.read_text(encoding="utf-8"),
                count=1,
                flags=re.MULTILINE,
            ),
            encoding="utf-8",
            newline="\n",
        )

    def pinned_digest(self) -> str:
        """The digest of the fixture's committed content, as the pin should read."""
        return str(
            json.loads(
                subprocess.run(
                    [
                        sys.executable,
                        str(REPO / "tools/live_pins.py"),
                        "--root",
                        str(self.root),
                        "--json",
                    ],
                    capture_output=True,
                ).stdout.decode("utf-8")
            )["expected"]["gate_scripts_digest"]
        )

    def pin_matches_contents(self) -> None:
        self.declare_gate_scripts(self.pinned_digest())

    def test_unmodified_copy_passes(self) -> None:
        result = run_check(self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"ok": true', result.stdout)

    def test_unmodified_tracked_copy_passes(self) -> None:
        self.track_fixture_tree()
        result = run_check(self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"ok": true', result.stdout)

    def root_args(self, root_dir: Path) -> tuple[str, ...]:
        return (
            "--root-dir",
            str(root_dir),
            "--policy",
            str(self.root / "root/trust-policy.json"),
            "--gates",
            str(self.root / "root/gates.lock"),
            "--trustees",
            str(self.root / "root/trustees.yaml"),
            "--evidence-pub",
            str(self.root / "root/trusted-evidence.pub"),
            "--permit-pub",
            str(self.root / "root/trusted-permit.pub"),
        )

    def test_root_dir_is_required(self) -> None:
        result = run_check_raw(*self.root_args(self.root)[2:])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--root-dir", result.stderr)

    def test_root_dir_must_exist(self) -> None:
        result = run_check_raw(*self.root_args(self.root / "missing"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not a directory", result.stderr)

    def test_gates_outside_root_dir_is_rejected(self) -> None:
        elsewhere = self.root / "nested"
        elsewhere.mkdir()
        result = run_check_raw(*self.root_args(elsewhere))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("outside root-dir", result.stderr)

    def test_modified_script_fails(self) -> None:
        target = self.root / "scripts/check_plan.py"
        target.write_bytes(target.read_bytes() + b"\n# tampered\n")
        self.assert_failed_with(run_check(self.root), "gate-scripts")

    def test_permit_ttl_ceiling_must_match_merger_policy(self) -> None:
        policy_path = self.root / "root/trust-policy.json"
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        policy["constraints"]["max_permit_ttl_seconds"] = 86400
        policy_path.write_text(json.dumps(policy, indent=2), encoding="utf-8")
        result = run_check(self.root)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("max-permit-ttl", result.stdout + result.stderr)

    def test_missing_permit_ttl_ceiling_fails(self) -> None:
        policy_path = self.root / "root/trust-policy.json"
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        del policy["constraints"]["max_permit_ttl_seconds"]
        policy_path.write_text(json.dumps(policy, indent=2), encoding="utf-8")
        result = run_check(self.root)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("max-permit-ttl", result.stdout + result.stderr)

    def test_modified_workflow_fails(self) -> None:
        target = self.root / ".github/workflows/ci.yml"
        target.write_bytes(target.read_bytes() + b"\n# tampered\n")
        self.assert_failed_with(run_check(self.root), "gate-workflows")

    def test_missing_allowlisted_script_fails(self) -> None:
        (self.root / "scripts/check_plan.py").unlink()
        self.assert_failed_with(run_check(self.root), "gate-scripts-present")

    def test_missing_allowlisted_workflow_fails(self) -> None:
        (self.root / ".github/workflows/ci.yml").unlink()
        self.assert_failed_with(run_check(self.root), "gate-workflows-present")

    def test_extra_unpinned_script_fails(self) -> None:
        (self.root / "scripts/unpinned_gate.py").write_text("print('unpinned')\n", encoding="utf-8")
        self.assert_failed_with(run_check(self.root), "gate-scripts-extra")

    def test_extra_unpinned_workflow_fails(self) -> None:
        (self.root / ".github/workflows/unpinned.yml").write_text(
            "name: unpinned\n", encoding="utf-8"
        )
        self.assert_failed_with(run_check(self.root), "gate-workflows-extra")

    def test_nested_unpinned_script_in_tracked_tree_fails(self) -> None:
        self.track_fixture_tree()
        target = self.root / "scripts/ci/deploy.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("print('nested')\n", encoding="utf-8")
        git_add(self.root, "scripts/ci/deploy.py")
        self.assert_failed_with(run_check(self.root), "gate-scripts-extra")

    def test_nested_unpinned_workflow_in_tracked_tree_fails(self) -> None:
        self.track_fixture_tree()
        target = self.root / ".github/workflows/reusable/nested.yml"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("name: nested\n", encoding="utf-8")
        git_add(self.root, ".github/workflows/reusable/nested.yml")
        self.assert_failed_with(run_check(self.root), "gate-workflows-extra")

    def test_modified_r2_allowlisted_file_does_not_change_gate_pin(self) -> None:
        self.track_fixture_tree()
        before = run_check(self.root)
        self.assertEqual(before.returncode, 0, before.stderr)
        before_digest = json.loads(before.stdout)["gate_scripts"]

        target = self.root / "src/change_harness/forge.py"
        target.write_bytes(target.read_bytes() + b"\n# r2 change\n")
        git_add(self.root, "src/change_harness/forge.py")

        after = run_check(self.root)
        self.assertEqual(after.returncode, 0, after.stderr)
        self.assertEqual(json.loads(after.stdout)["gate_scripts"], before_digest)

        # Also prove the file is not part of the pinned set at all.
        module = load_module()
        self.assertNotIn("src/change_harness/forge.py", module.GATE_SCRIPT_FILES)

    def test_modified_gate_critical_file_changes_gate_pin(self) -> None:
        self.track_fixture_tree()
        before = run_check(self.root)
        self.assertEqual(before.returncode, 0, before.stderr)
        before_digest = json.loads(before.stdout)["gate_scripts"]

        target = self.root / "src/change_harness/verification/verify.py"
        target.write_bytes(target.read_bytes() + b"\n# gate change\n")
        git_add(self.root, "src/change_harness/verification/verify.py")
        self.pin_matches_contents()
        after = self.pinned_digest()
        self.assertNotEqual(after, before_digest)

        module = load_module()
        self.assertNotEqual(
            module.directory_digest(self.root, module.GATE_SCRIPT_FILES),
            before_digest,
        )
        # Put the pre-edit pin back: the same contents now under-declare.
        self.declare_gate_scripts(before_digest)
        self.assert_failed_with(run_check(self.root), "gate-scripts")
        self.assert_failed_with(run_check(self.root), "verifier-pin")

    def test_ledger_trust_policy_anchor_is_checked_when_present(self) -> None:
        key_file = self.root / "root/trusted-ledger.pub"
        key_bytes = bytes(range(32))
        key_file.write_text(base64.b64encode(key_bytes).decode("ascii") + "\n", encoding="utf-8")
        policy_path = self.root / "root/trust-policy.json"
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        policy["ledger"] = {
            "public_key": "root/trusted-ledger.pub",
            "digest": "sha256:" + hashlib.sha256(key_file.read_bytes()).hexdigest(),
            "role": "ledger",
            "key_id": hashlib.sha256(key_bytes).hexdigest(),
        }
        policy_path.write_text(json.dumps(policy, indent=2), encoding="utf-8")
        valid = run_check(self.root)
        self.assertEqual(valid.returncode, 0, valid.stderr)

        policy["ledger"]["digest"] = "sha256:" + "f" * 64
        policy_path.write_text(json.dumps(policy, indent=2), encoding="utf-8")
        bad = run_check(self.root)
        self.assertNotEqual(bad.returncode, 0, bad.stdout)
        self.assertIn("ledger-policy", bad.stdout + bad.stderr)
        self.assertIn("digest does not match", bad.stdout + bad.stderr)

        policy["ledger"].pop("digest")
        policy_path.write_text(json.dumps(policy, indent=2), encoding="utf-8")
        partial = run_check(self.root)
        self.assertNotEqual(partial.returncode, 0, partial.stdout)
        self.assertIn("ledger-policy", partial.stdout + partial.stderr)



class DirectoryDigestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write(self, relative: str, payload: bytes) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)

    def test_digest_is_order_independent(self) -> None:
        self.write("a.py", b"alpha\n")
        self.write("b.py", b"beta\n")
        first = self.module.directory_digest(self.root, ("b.py", "a.py"))
        second = self.module.directory_digest(self.root, ("a.py", "b.py"))
        self.assertEqual(first, second)

    def test_digest_is_path_relative_and_crlf_normalized(self) -> None:
        self.write("a.py", b"alpha\r\n")
        first = self.module.directory_digest(self.root, ("a.py",))
        self.write("a.py", b"alpha\n")
        second = self.module.directory_digest(self.root, ("a.py",))
        self.assertEqual(first, second)

        other_root = Path(self._tmp.name) / "nested"
        (other_root / "a.py").parent.mkdir(parents=True, exist_ok=True)
        (other_root / "a.py").write_bytes(b"alpha\n")
        third = self.module.directory_digest(other_root, ("a.py",))
        self.assertEqual(second, third)

    def test_digest_changes_when_content_changes(self) -> None:
        self.write("a.py", b"alpha\n")
        first = self.module.directory_digest(self.root, ("a.py",))
        self.write("a.py", b"alpha modified\n")
        second = self.module.directory_digest(self.root, ("a.py",))
        self.assertNotEqual(first, second)

    def test_missing_files_reports_absent_allowlist_entries(self) -> None:
        self.write("present.py", b"x\n")
        self.assertEqual(
            self.module.missing_files(self.root, ("present.py", "absent.py")),
            ["absent.py"],
        )

    def test_extra_gate_files_reports_unlisted_matches(self) -> None:
        self.write("scripts/pinned.py", b"x\n")
        self.write("scripts/unpinned.py", b"y\n")
        self.write("scripts/notes.txt", b"z\n")
        self.assertEqual(
            self.module.extra_gate_files(self.root, ("scripts/*.py",), ("scripts/pinned.py",)),
            ["scripts/unpinned.py"],
        )

    def test_extra_gate_files_ignores_untracked_files_in_git_checkout(self) -> None:
        git_init(self.root)
        self.write("scripts/pinned.py", b"x\n")
        git_add(self.root, "scripts/pinned.py")
        self.write("scripts/scratch.py", b"y\n")
        self.assertEqual(
            self.module.extra_gate_files(self.root, ("scripts/*.py",), ("scripts/pinned.py",)),
            [],
        )
        git_add(self.root, "scripts/scratch.py")
        self.assertEqual(
            self.module.extra_gate_files(self.root, ("scripts/*.py",), ("scripts/pinned.py",)),
            ["scripts/scratch.py"],
        )

    def test_extra_gate_files_fallback_detects_nested_files_without_git(self) -> None:
        self.write("scripts/top.py", b"x\n")
        self.write("scripts/ci/build.py", b"x\n")
        self.write("scripts/dev/tool.mjs", b"x\n")
        self.write("src/change_harness/domain/model.py", b"x\n")
        self.write(".github/workflows/top.yml", b"y\n")
        self.write(".github/workflows/reusable/nested.yml", b"y\n")
        self.assertEqual(
            self.module.extra_gate_files(self.root, self.module.GATE_SCRIPT_PATTERNS, ()),
            [
                "scripts/ci/build.py",
                "scripts/dev/tool.mjs",
                "scripts/top.py",
                "src/change_harness/domain/model.py",
            ],
        )
        self.assertEqual(
            self.module.extra_gate_files(self.root, self.module.GATE_WORKFLOW_PATTERNS, ()),
            [".github/workflows/reusable/nested.yml", ".github/workflows/top.yml"],
        )

    def test_r2_allowlist_is_disjoint_from_pinned_files(self) -> None:
        self.assertEqual(
            set(self.module.GATE_R2_ALLOWLIST) & set(self.module.GATE_SCRIPT_FILES),
            set(),
        )

    def test_unpinned_dev_entries_are_tracked_scripts_or_tools(self) -> None:
        pins = set(self.module.GATE_SCRIPT_FILES)
        allow = set(self.module.GATE_R2_ALLOWLIST)
        for relative in self.module.GATE_UNPINNED_DEV:
            with self.subTest(relative=relative):
                self.assertTrue(
                    relative.startswith(("scripts/", "tools/")), relative
                )
                self.assertTrue((REPO / relative).is_file(), relative)
                self.assertNotIn(relative, pins)
                self.assertNotIn(relative, allow)

    def test_r2_allowlist_entries_are_tracked_source_not_scripts(self) -> None:
        for relative in self.module.GATE_R2_ALLOWLIST:
            with self.subTest(relative=relative):
                self.assertTrue(relative.startswith("src/change_harness/"), relative)
                self.assertTrue(relative.endswith(".py"), relative)

    def test_real_policy_matches_allowlist_split(self) -> None:
        policy = json.loads(
            (REPO / "policies/change-harness.policy.json").read_text(encoding="utf-8-sig")
        )
        # #497: this repository carries no C0 entries; its merges are bounded by
        # its own tests rather than a signature. The allowlist safety property
        # that survives is that every unpinned (R2 allowlist) file is still a
        # non-C0 path under the real policy. The runtime gate-r2-allowlist-safe
        # check enforces the same invariant.
        for relative in self.module.GATE_R2_ALLOWLIST:
            with self.subTest(allowlisted=relative):
                self.assertFalse(self.module.policy_is_c0(relative, policy), relative)
        # The trust-root modules stay gate-critical even without a C0 tier: they
        # must remain inside GATE_SCRIPT_FILES so the gate_scripts digest pin
        # still anchors their integrity.
        pinned = set(self.module.GATE_SCRIPT_FILES)
        for relative in (
            "src/change_harness/verification/verify.py",
            "src/change_harness/verification/permit.py",
            "src/change_harness/evidence/test_manifest.py",
            "scripts/check_plan.py",
        ):
            with self.subTest(pinned=relative):
                self.assertIn(relative, pinned)


class RecursiveGateDiscoveryTests(unittest.TestCase):
    """Fail-closed discovery for the nested ADR 0001 layout, using tracked files."""

    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git_init(self.root)

    def track(self, relative: str, payload: bytes = b"x\n") -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        git_add(self.root, relative)

    def test_detects_nested_tracked_gate_files_from_future_layout(self) -> None:
        future = (
            "scripts/ci/build.py",
            "scripts/dev/tool.mjs",
            "src/change_harness/domain/model.py",
            "src/change_harness/ports/api.py",
            "src/change_harness/application/use_case.py",
            "src/change_harness/templates/hosts/github.py",
            "src/change_harness/cli/main.py",
            "gate/github/check.mjs",
            "gate/github/package.json",
            "gate/github/tests/check.test.mjs",
        )
        for relative in future:
            self.track(relative)
        self.assertEqual(
            self.module.extra_gate_files(self.root, self.module.GATE_SCRIPT_PATTERNS, ()),
            sorted(future),
        )

    def test_nested_tracked_allowlisted_file_is_accepted(self) -> None:
        relative = "src/change_harness/domain/model.py"
        self.track(relative)
        self.assertEqual(
            self.module.extra_gate_files(self.root, self.module.GATE_SCRIPT_PATTERNS, (relative,)),
            [],
        )

    def test_recursive_workflow_pattern_detects_nested_tracked_workflow(self) -> None:
        self.track(".github/workflows/reusable/nested.yml")
        self.assertEqual(
            self.module.extra_gate_files(self.root, self.module.GATE_WORKFLOW_PATTERNS, ()),
            [".github/workflows/reusable/nested.yml"],
        )

    def test_flat_tracked_workflow_is_still_detected(self) -> None:
        self.track(".github/workflows/top.yml")
        self.assertEqual(
            self.module.extra_gate_files(self.root, self.module.GATE_WORKFLOW_PATTERNS, ()),
            [".github/workflows/top.yml"],
        )

    def test_non_gate_trees_are_not_flagged(self) -> None:
        for relative in (
            "tests/unit/test_model.py",
            "docs/adr/0001-layout.md",
            "profiles/local.yaml",
            "examples/local/run.py",
        ):
            self.track(relative)
        self.assertEqual(
            self.module.extra_gate_files(self.root, self.module.GATE_SCRIPT_PATTERNS, ()),
            [],
        )

    def test_new_untracked_scratch_is_ignored_tracked_c0_src_fails_until_listed(self) -> None:
        policy = change_policy("src/change_harness/new_gate.py")
        scratch = self.root / "src/change_harness/scratch.py"
        scratch.parent.mkdir(parents=True, exist_ok=True)
        scratch.write_text("x\n", encoding="utf-8")

        # A scratch file that is never added to the tree is not gate-relevant,
        # even when its path would classify as C0.
        self.assertEqual(
            self.module.extra_gate_files(self.root, self.module.GATE_SCRIPT_PATTERNS, (), policy),
            [],
        )

        # Once tracked, a policy-classified C0 src file fails until it is
        # explicitly listed (in the pinned set or an allowlist).
        self.track("src/change_harness/new_gate.py")
        self.assertEqual(
            self.module.extra_gate_files(self.root, self.module.GATE_SCRIPT_PATTERNS, (), policy),
            ["src/change_harness/new_gate.py"],
        )
        self.assertEqual(
            self.module.extra_gate_files(
                self.root,
                self.module.GATE_SCRIPT_PATTERNS,
                ("src/change_harness/new_gate.py",),
                policy,
            ),
            [],
        )

    def test_new_tracked_r2_src_file_is_allowed_by_policy(self) -> None:
        policy = change_policy()
        self.track("src/change_harness/new_feature.py")
        self.assertEqual(
            self.module.extra_gate_files(self.root, self.module.GATE_SCRIPT_PATTERNS, (), policy),
            [],
        )

    def test_new_tracked_file_fails_closed_without_policy(self) -> None:
        self.track("src/change_harness/new_feature.py")
        self.assertEqual(
            self.module.extra_gate_files(self.root, self.module.GATE_SCRIPT_PATTERNS, ()),
            ["src/change_harness/new_feature.py"],
        )


class CodePinScopeTests(unittest.TestCase):
    """Code pins belong to the tree the gate runs from, not to every deployment.

    A lightweight deployment carries ``root/`` identity files and nothing else:
    no ``scripts/``, no ``.github/``, no ``src/``, no ``spec/``, and no
    ``root/self-hosted.json``. The check must report a verdict there instead of
    raising ``FileNotFoundError``, and it must still refuse a real self-hosted
    tree whose pins are stale.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def lightweight_candidate(self) -> None:
        """A tree shaped like `init_consumer_root.py --mode lightweight`."""
        (self.root / "root").mkdir(parents=True)
        for relative in FIXTURE_DIRS:
            shutil.copytree(REPO / relative, self.root / relative, dirs_exist_ok=True)
        # `root/` is the harness's own self-hosting deployment, so the fixture
        # copy carries its live values too; a consumer tree carries neither the
        # marker nor the harness's own pins.
        (self.root / SELF_HOSTED_MARKER).unlink()

    def test_lightweight_tree_without_code_returns_a_verdict(self) -> None:
        self.lightweight_candidate()
        result = run_check(self.root)
        self.assertNotIn("Traceback", result.stderr, result.stderr)
        self.assertNotIn("FileNotFoundError", result.stderr, result.stderr)
        reported = json.loads(result.stdout or result.stderr)
        self.assertIn("ok", reported)
        self.assertFalse(reported["code_pins_checked"])
        self.assertNotIn("verifier-pin", reported.get("failed", []))
        for name in ("verifier-pin", "gate-scripts", "gate-scripts-present", "schema-receipt"):
            self.assertNotIn(name, reported.get("failed", []))

    def test_deleting_the_marker_does_not_switch_the_pins_off(self) -> None:
        """B1: the marker is an ordinary file, so its absence cannot be the switch.

        A tree that declares code pins and then loses ``root/self-hosted.json``
        must not start reporting ``code_pins_checked: false`` with every check
        green - that would let a stale pin be repaired by deleting a file
        instead of by recomputing it.
        """
        copy_repo(self.root)
        pinned = self.root / "root/gates.lock"
        pinned.write_text(
            re.sub(
                r"^(\s*gate_scripts_digest:\s*)\S+$",
                lambda match: match.group(1) + "sha256:" + "0" * 64,
                pinned.read_text(encoding="utf-8"),
                count=1,
                flags=re.MULTILINE,
            ),
            encoding="utf-8",
            newline="\n",
        )
        (self.root / SELF_HOSTED_MARKER).unlink()

        result = run_check(self.root)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        reported = json.loads(result.stdout or result.stderr)
        self.assertFalse(reported["code_pins_checked"])
        self.assertIn("self-hosted-marker", reported["failed"])
        # The stale pin is still visible: the tree cannot hide it by dropping a file.
        self.assertIn("gate_scripts_digest", reported["stale_code_pins"])

    def test_a_tree_that_declares_no_code_pins_is_the_lightweight_shape(self) -> None:
        self.lightweight_candidate()
        gates_path = self.root / "root/gates.lock"
        gates_path.write_text(
            re.sub(
                r"^\s*(verifier_digest|gate_scripts_digest|gate_workflows_digest"
                r"|change-contract|evidence-bundle|merge-permit|policy-decision"
                r"|receipt|root-approval):.*\n",
                "",
                gates_path.read_text(encoding="utf-8"),
                flags=re.MULTILINE,
            ),
            encoding="utf-8",
            newline="\n",
        )
        result = run_check(self.root)
        self.assertNotIn("Traceback", result.stderr, result.stderr)
        reported = json.loads(result.stdout or result.stderr)
        self.assertFalse(reported["code_pins_checked"])
        self.assertNotIn("self-hosted-marker", reported.get("failed", []))
        self.assertNotIn("verifier-pin", reported.get("failed", []))

    def test_lightweight_placeholder_pins_are_not_reported_as_code_pin_failures(self) -> None:
        """A freshly scaffolded tree carries `sha256:REPLACE_WITH_...` pins.

        Those must come back as ordinary missing-identity failures, not as a
        scope error, and must never be mistaken for a passing tree.
        """
        self.lightweight_candidate()
        gates_path = self.root / "root/gates.lock"
        text = gates_path.read_text(encoding="utf-8")
        gates_path.write_text(
            re.sub(r"sha256:[0-9a-f]{64}", "sha256:REPLACE_WITH_COMPUTED_DIGEST", text),
            encoding="utf-8",
            newline="\n",
        )
        result = run_check(self.root)
        self.assertNotIn("Traceback", result.stderr, result.stderr)
        reported = json.loads(result.stdout or result.stderr)
        self.assertFalse(reported["ok"])
        self.assertNotIn("verifier-pin", reported["failed"])
        self.assertNotIn("gate-scripts", reported["failed"])
        self.assertIn("evidence-gates", reported["failed"])
        # A scaffold that fills in its pins declares them, so the absent marker is
        # reported rather than silently switching the comparison off.
        self.assertIn("self-hosted-marker", reported["failed"])

    def test_identity_checks_still_run_on_a_lightweight_tree(self) -> None:
        self.lightweight_candidate()
        policy_path = self.root / "root/trust-policy.json"
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        policy["evidence"]["digest"] = "sha256:" + "0" * 64
        policy_path.write_text(json.dumps(policy, indent=2), encoding="utf-8")
        result = run_check(self.root)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("evidence-policy", result.stdout + result.stderr)
        self.assertNotIn("verifier-pin", result.stdout + result.stderr)

    def test_self_hosted_tree_still_checks_code_pins(self) -> None:
        copy_repo(self.root)
        (self.root / SELF_HOSTED_MARKER).write_text("{}\n", encoding="utf-8")
        git_init(self.root)
        git_add_all(self.root)
        # Pin every code pin to what this tree actually contains, exactly like a
        # self-hosted deployment that just ran `tools/live_pins.py`.
        live = subprocess.run(
            [sys.executable, str(REPO / "tools/live_pins.py"), "--root", str(self.root), "--json"],
            capture_output=True,
            text=True,
        )
        report = json.loads(live.stdout)
        expected = report["expected"]["gate_scripts_digest"]
        self.assertIsNotNone(expected)
        gates_path = self.root / "root/gates.lock"
        gates_path.write_text(
            re.sub(
                r"^(\s*gate_scripts_digest:\s*)\S+$",
                lambda match: match.group(1) + expected,
                gates_path.read_text(encoding="utf-8"),
                count=1,
                flags=re.MULTILINE,
            ),
            encoding="utf-8",
            newline="\n",
        )
        run_ok = run_check(self.root)
        self.assertEqual(run_ok.returncode, 0, run_ok.stderr)
        self.assertTrue(json.loads(run_ok.stdout)["code_pins_checked"])
        target = self.root / "scripts/check_plan.py"
        target.write_bytes(target.read_bytes() + b"\n# tampered\n")
        git_add(self.root, "scripts/check_plan.py")
        result = run_check(self.root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("gate-scripts", result.stdout + result.stderr)

    def test_self_hosted_tree_missing_verifier_fails_instead_of_crashing(self) -> None:
        copy_repo(self.root)
        (self.root / SELF_HOSTED_MARKER).write_text("{}\n", encoding="utf-8")
        (self.root / "src/change_harness/verification/verify.py").unlink()
        result = run_check(self.root)
        self.assertNotIn("Traceback", result.stderr, result.stderr)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("verifier-pin", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
