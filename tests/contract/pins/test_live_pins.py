"""Contract tests for ``tools/live_pins.py`` (cross-PR live pins preflight).

CLI-driven and stdlib-only, like ``test_encoding_baseline.py``: no sys.path
bootstrap, no importlib loader stubs and no test-to-test imports. The tool is
exercised through its real exit codes and JSON contract, so a regression in the
preflight itself cannot hide behind an in-process import.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
TOOL = REPO / "tools" / "live_pins.py"
GATES = REPO / "root" / "gates.lock"
# Directory pins: the groups --list-inputs returns, and what the fixture materialises
# from that listing.
DIRECTORY_KEYS = ("gate_scripts_digest", "gate_workflows_digest")
# Single-file pins: a single file has no members, so --list-inputs does not report it
# and the fixture has to create it explicitly.
FILE_PINS = {"verifier_digest": "src/change_harness/verification/verify.py"}
# Every pin the tool computes: what a report must contain.
KEYS = DIRECTORY_KEYS + tuple(FILE_PINS)
FAKE = "sha256:" + "0" * 64
_SHA256 = re.compile(r"^sha256:[0-9a-f]{64}$")


def run_tool(root: Path | None = None, *extra: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(TOOL)]
    if root is not None:
        command += ["--root", str(root)]
    command += list(extra)
    return subprocess.run(
        command, cwd=REPO, capture_output=True, text=True, check=False,
    )


def report(root: Path | None = None) -> dict[str, object]:
    completed = run_tool(root, "--json")
    if completed.returncode not in (0, 1):
        raise AssertionError("unexpected exit: %s\n%s" % (
            completed.returncode, completed.stdout + completed.stderr))
    return json.loads(completed.stdout)


def pinned_paths() -> list[str]:
    completed = run_tool(None, "--list-inputs", "--json")
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    groups = payload["groups"]
    assert isinstance(groups, dict)
    paths: list[str] = []
    for key in DIRECTORY_KEYS:
        paths.extend(groups[key]["files"])
    return paths


def make_tree(tmp: str, scripts_pin: str, workflows_pin: str) -> Path:
    """Materialise a minimal but *complete* pinned file set under a temp root."""
    root = Path(tmp)
    for relative in pinned_paths():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    for relative in FILE_PINS.values():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    gates = root / "root" / "gates.lock"
    gates.parent.mkdir(parents=True, exist_ok=True)
    write_pins(gates, scripts_pin, workflows_pin)  # file pins default to FAKE
    return root


def write_pins(
    path: Path,
    scripts_pin: str,
    workflows_pin: str,
    file_pins: dict[str, str] | None = None,
) -> None:
    """Write a gates.lock for the fixture.

    `file_pins` carries the single-file pins. They default to FAKE, because most tests
    want a tree whose pins are uniformly wrong and then look at the drift report. A
    test that cares whether such a pin is *computable* passes the real value.
    """
    lines = ["epoch: 1",
             "  gate_scripts_digest: %s" % scripts_pin,
             "  gate_workflows_digest: %s" % workflows_pin]
    for key, value in (file_pins or {k: FAKE for k in FILE_PINS}).items():
        lines.append("  %s: %s" % (key, value))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class RepositoryGatesLockTests(unittest.TestCase):
    def test_lock_has_no_conflict_markers_and_contains_pins(self) -> None:
        text = GATES.read_text(encoding="utf-8")

        for marker in ("<<<<<<<", "=======", ">>>>>>>"):
            self.assertNotIn(marker, text)
        for key in DIRECTORY_KEYS:
            matches = re.findall(rf"^\s*{key}:\s*(\S+)$", text, re.MULTILINE)
            self.assertEqual(len(matches), 1, f"{key} must appear once")
            self.assertRegex(matches[0], _SHA256)


class LivePinsTests(unittest.TestCase):
    def test_current_repository_has_no_drift(self) -> None:
        result = report(REPO)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["drift"], {})
        self.assertEqual(result["missing"], [])

    def test_checked_in_lock_has_no_duplicate_top_level_keys(self) -> None:
        # YAML silently keeps the last duplicate, which once hid an empty
        # ``pins:`` left by a stale repin. Make the parsed meaning unambiguous.
        keys = [
            line.split(":", 1)[0]
            for line in GATES.read_text(encoding="utf-8").splitlines()
            if line and not line[0].isspace() and not line.startswith("#") and ":" in line
        ]
        self.assertEqual(len(keys), len(set(keys)), "duplicate top-level keys in gates.lock")

    def test_json_report_has_the_documented_shape(self) -> None:
        result = report(REPO)
        self.assertEqual(
            set(result),
            {"root", "ok", "declared", "expected", "drift", "missing",
             "input_counts", "external_pins"},
        )
        for key in KEYS:
            self.assertIn(key, result["declared"])
            self.assertIn(key, result["expected"])
        counts = result["input_counts"]
        self.assertGreater(counts["gate_scripts_files"], 0)
        self.assertGreater(counts["gate_workflows_files"], 0)

    def test_expected_digests_are_full_sha256_values(self) -> None:
        result = report(REPO)
        expected = result["expected"]
        for key in KEYS:
            with self.subTest(key=key):
                self.assertRegex(expected[key], _SHA256)
                self.assertEqual(result["declared"][key], expected[key])

    def test_list_inputs_is_deterministic_and_consistent(self) -> None:
        first = run_tool(None, "--list-inputs", "--json")
        second = run_tool(None, "--list-inputs", "--json")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout, "input listing must be deterministic")
        payload = json.loads(first.stdout)
        groups = payload["groups"]
        total = 0
        for key in DIRECTORY_KEYS:
            self.assertEqual(len(groups[key]["files"]), groups[key]["count"])
            self.assertEqual(groups[key]["files"], sorted(set(groups[key]["files"])))
            total += groups[key]["count"]
        self.assertEqual(payload["total"], total)
        self.assertIn("final merged tree", payload["note"])

    def test_drift_is_detected_with_exact_expected_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, FAKE, FAKE)
            completed = run_tool(root, "--json")
            self.assertEqual(completed.returncode, 1)
            result = json.loads(completed.stdout)
            self.assertFalse(result["ok"])
            self.assertEqual(set(result["drift"]), set(KEYS))
            for key in KEYS:
                with self.subTest(key=key):
                    self.assertEqual(result["drift"][key]["declared"], FAKE)
                    self.assertRegex(result["expected"][key], _SHA256)

    def test_reported_expected_pins_repair_the_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, FAKE, FAKE)
            expected = report(root)["expected"]
            # Every reported value must be enough to repair the tree, including the
            # single-file pins: a report that names a pin but cannot fix it would be
            # advice rather than a preflight.
            write_pins(
                root / "root" / "gates.lock",
                expected["gate_scripts_digest"],
                expected["gate_workflows_digest"],
                {key: expected[key] for key in FILE_PINS},
            )
            completed = run_tool(root, "--json")
            self.assertEqual(completed.returncode, 0, completed.stdout)
            self.assertTrue(json.loads(completed.stdout)["ok"])

    def test_missing_pinned_input_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, FAKE, FAKE)
            victim = root / pinned_paths()[0]
            victim.unlink()
            completed = run_tool(root, "--json")
            self.assertEqual(completed.returncode, 1)
            result = json.loads(completed.stdout)
            self.assertFalse(result["ok"])
            self.assertIn(victim.relative_to(root).as_posix(), result["missing"])
            stale_group = (
                "gate_scripts_digest" if victim.relative_to(root).as_posix()
                in json.loads(run_tool(None, "--list-inputs", "--json").stdout)
                ["groups"]["gate_scripts_digest"]["files"]
                else "gate_workflows_digest"
            )
            self.assertIsNone(result["expected"][stale_group])

    def test_bad_root_is_an_argument_error(self) -> None:
        absent = REPO / "this-tree-does-not-exist"
        completed = run_tool(absent, "--json")
        self.assertEqual(completed.returncode, 2)
        self.assertIn("not a usable tree", completed.stderr)

    def test_tool_never_writes_the_pins_file(self) -> None:
        before = GATES.read_bytes()
        run_tool(REPO, "--json")
        run_tool(REPO)
        run_tool(None, "--list-inputs", "--json")
        self.assertEqual(GATES.read_bytes(), before, "preflight must be read-only")
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, FAKE, FAKE)
            drifted = (root / "root" / "gates.lock").read_bytes()
            run_tool(root, "--json")
            self.assertEqual((root / "root" / "gates.lock").read_bytes(), drifted)

    def test_human_output_flags_drift_and_names_the_fix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, FAKE, FAKE)
            completed = run_tool(root)
            self.assertEqual(completed.returncode, 1)
            self.assertIn("DRIFT", completed.stdout)
            self.assertIn("expected", completed.stdout)
            self.assertIn("root/gates.lock", completed.stdout)


if __name__ == "__main__":
    unittest.main()
