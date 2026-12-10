"""Contract for the flat-module cleanup into the core domain packages.

This locks the residue cleanup in place:

* the moved implementations live in their domain package (``hosts``,
  ``cli``, ``evidence``, ``review``, and ``verification``);
* the historical flat import paths keep returning the same objects through
  compatibility shims, so the public surface does not change;
* moved modules import canonical siblings, never their own flat shims, so the
  shims cannot re-enter the dependency graph;
* the retired ``change_harness.ui`` package stays gone (``local_ui`` is the
  canonical local console) and no source or test imports it again;
* the policy and gate lists name the new canonical paths, so a future change
  to a moved module is still classified and discovered.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PACKAGE = REPO / "src" / "change_harness"
POLICY = REPO / "policies" / "change-harness.policy.json"
GATE = REPO / "scripts" / "check_trust_policy.py"

CANONICAL = {
    "host_contract": ("hosts", ("HostEvent", "Decision")),
    "consumer_config": ("hosts", ("ConsumerConfig", "load_document")),
    "github_settings": ("hosts", ("GitHubSettingsClient", "parse_yaml")),
    "gh_aw": ("hosts", ("ReviewerClaim", "parse_reviewer_claim")),
    "onboard": ("cli", ("Stage", "run")),
    "adoption": ("cli", ("AdoptionInput", "plan")),
    "repo_root": ("cli", ("resolve_root", "RepoRootError")),
    "audit": ("cli", ("explain_decision", "observe_repo")),
    "protection": ("cli", ("ProtectionError", "derive_state", "refresh", "state_for")),
    "canonical": ("evidence", ("canonical_bytes", "digest")),
    "reviewer_onboarding": (
        "review",
        ("ReviewerOnboardingError", "add_reviewer", "reviewer_status", "render_status"),
    ),
    "publisher": (
        "verification",
        ("PublisherResult", "TrustAnchorError", "select_trust_anchor", "verify_publisher_input"),
    ),
    "trust_policy": (
        "verification",
        ("TrustPolicySource", "canonical_trust_policy_bytes", "load_trust_policy"),
    ),
}

FLAT_MODULES = tuple(CANONICAL)

# Pinned C0 modules under the change policy's ``default_risk``. Their canonical
# path must join GATE_SCRIPT_FILES; their flat shim stays pinned too, so neither
# path becomes unclassified gate surface.
PINNED_C0 = ("publisher", "trust_policy")

# Canonical modules that are R2 but whose flat shim is C0 by the default policy:
# the shim cannot join GATE_R2_ALLOWLIST, so it stays pinned with the canonical
# module.
PINNED_FLAT_SHIM = ("reviewer_onboarding",)

# Deliberately top-level: see test_intentional_top_level_modules.
TOP_LEVEL = ("admission_cli", "report", "resources")

# ``protection`` is split by ownership: the read/derive snapshot is canonical
# in ``hosts`` (so ``review`` can read it without importing ``cli``) and the
# refresh/apply half is canonical in ``cli``. The flat shim forwards to the
# ``cli`` module, which re-exports the read surface.
SPLIT_READ = ("hosts", "protection")


def _gate_module():
    spec = importlib.util.spec_from_file_location("check_trust_policy_cleanup", GATE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _imports(path: Path) -> set[str]:
    """Canonical ``change_harness`` module names imported by ``path``.

    Relative imports are resolved against the file's package so a check for
    ``change_harness.host_contract`` catches both a relative ``..host_contract``
    and an absolute ``change_harness.host_contract`` import.
    """

    names: set[str] = set()
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = path.parent
            for _ in range(max(0, node.level - 1)):
                base = base.parent
            try:
                relative = base.relative_to(PACKAGE.parent)
            except ValueError:
                relative = base.relative_to(REPO)
            package = ".".join(relative.with_suffix("").parts)
            target = package if node.module is None else f"{package}.{node.module}"
            names.add(target)
            names.update(f"{target}.{alias.name}" for alias in node.names)
    return names


class CoreCleanupTests(unittest.TestCase):
    def test_moved_modules_live_in_their_domain_package(self) -> None:
        for name, (domain, _symbols) in CANONICAL.items():
            module = importlib.import_module(f"change_harness.{domain}.{name}")
            with self.subTest(module=name):
                self.assertEqual(
                    Path(module.__file__).resolve().parent,
                    PACKAGE / domain,
                )

    def test_flat_import_paths_reuse_the_canonical_objects(self) -> None:
        for name, (domain, symbols) in CANONICAL.items():
            canonical = importlib.import_module(f"change_harness.{domain}.{name}")
            legacy = importlib.import_module(f"change_harness.{name}")
            for symbol in symbols:
                with self.subTest(module=name, symbol=symbol):
                    self.assertIs(getattr(legacy, symbol), getattr(canonical, symbol))

    def test_moved_modules_do_not_import_their_flat_shims(self) -> None:
        flat = {f"change_harness.{name}" for name in FLAT_MODULES}
        for name, (domain, _symbols) in CANONICAL.items():
            path = PACKAGE / domain / f"{name}.py"
            for imported in sorted(_imports(path)):
                with self.subTest(module=name, import_=imported):
                    self.assertNotIn(
                        imported,
                        flat,
                        f"{path.relative_to(REPO).as_posix()} imports its flat shim",
                    )

    def test_internal_code_imports_canonical_paths_not_flat_shims(self) -> None:
        """Only the flat shims themselves may import a flat shim path.

        The flat shims resolve moved attributes through module ``__getattr__``,
        so internal code that imports one sees ``object`` and loses the
        canonical types. That ambiguity is what the #731 quality mypy run
        caught; new code must import the domain package instead.
        """

        shims = {PACKAGE / f"{name}.py" for name in FLAT_MODULES}
        flat = {f"change_harness.{name}" for name in FLAT_MODULES}
        offenders = []
        for path in sorted(PACKAGE.rglob("*.py")):
            if path in shims:
                continue
            for imported in sorted(_imports(path)):
                if imported in flat:
                    offenders.append(f"{path.relative_to(REPO).as_posix()}: {imported}")
        self.assertEqual(offenders, [], f"internal code imports flat shims: {offenders}")

    def test_retired_ui_package_stays_gone(self) -> None:
        self.assertFalse((PACKAGE / "ui").exists())
        self.assertFalse((PACKAGE / "ui.py").exists())
        offenders = []
        for path in sorted((REPO / "src").rglob("*.py")) + sorted(
            (REPO / "tests").rglob("*.py")
        ):
            for imported in _imports(path):
                if imported == "change_harness.ui" or imported.startswith(
                    "change_harness.ui."
                ):
                    offenders.append(f"{path.relative_to(REPO).as_posix()}: {imported}")
        self.assertEqual(offenders, [], f"stale change_harness.ui imports: {offenders}")

    def test_moved_modules_are_registered_in_policy_and_gate_lists(self) -> None:
        policy = json.loads(POLICY.read_text(encoding="utf-8-sig"))
        gate = _gate_module()
        allowlist = set(gate.GATE_R2_ALLOWLIST)
        pins = set(gate.GATE_SCRIPT_FILES)
        for name, (domain, _symbols) in CANONICAL.items():
            relative = f"src/change_harness/{domain}/{name}.py"
            with self.subTest(module=name):
                if name in PINNED_C0:
                    # Authority-bearing verifiers stay C0 by the default policy;
                    # both the canonical module and its flat shim are pinned.
                    self.assertIn(relative, pins)
                    self.assertNotIn(relative, allowlist)
                    self.assertNotIn(relative, policy["r2"])
                    self.assertIn(f"src/change_harness/{name}.py", pins)
                else:
                    self.assertIn(relative, policy["r2"])
                    self.assertTrue({relative} & (allowlist | pins), relative)
                    if name in PINNED_FLAT_SHIM:
                        self.assertIn(f"src/change_harness/{name}.py", pins)
                        self.assertNotIn(f"src/change_harness/{name}.py", allowlist)
        read_domain, read_name = SPLIT_READ
        read_relative = f"src/change_harness/{read_domain}/{read_name}.py"
        self.assertIn(read_relative, policy["r2"])
        self.assertIn(read_relative, allowlist)

    def test_protection_split_keeps_read_model_in_hosts(self) -> None:
        host = importlib.import_module("change_harness.hosts.protection")
        cli = importlib.import_module("change_harness.cli.protection")
        self.assertEqual(Path(host.__file__).resolve().parent, PACKAGE / "hosts")
        for symbol in (
            "SCHEMA",
            "ProtectionError",
            "derive_state",
            "read_snapshot",
            "repo_key",
            "state_for",
            "state_root",
        ):
            with self.subTest(symbol=symbol):
                self.assertIs(getattr(cli, symbol), getattr(host, symbol))

    def test_intentional_top_level_modules_stay_flat(self) -> None:
        """``admission_cli``, ``report``, and ``resources`` keep their path.

        * ``admission_cli`` is the admission entrypoint pinned by the gate
          workflows; moving it would change ``python -m
          change_harness.admission_cli`` and the trusted closure path.
        * ``report`` is imported by that entrypoint and is pinned in the
          admission closure.
        * ``resources`` is imported by the pinned, lowest-domain
          ``policy.policy`` module; moving it under a higher domain would make
          policy import that domain's package initializer.
        """

        for name in TOP_LEVEL:
            with self.subTest(module=name):
                self.assertTrue((PACKAGE / f"{name}.py").is_file())
                self.assertFalse((PACKAGE / "cli" / f"{name}.py").exists())

    def test_intentional_top_level_modules_are_pinned(self) -> None:
        pins = set(_gate_module().GATE_SCRIPT_FILES)
        for name in ("admission_cli", "report", "resources"):
            with self.subTest(module=name):
                self.assertIn(f"src/change_harness/{name}.py", pins)

    def test_resources_stays_below_the_policy_domain(self) -> None:
        """The pinned classifier imports ``change_harness.resources``."""

        policy = importlib.import_module("change_harness.policy.policy")
        self.assertIs(importlib.import_module("change_harness.resources"), policy.resources)

    def test_admission_report_stays_outside_the_product_cli_package(self) -> None:
        """``report`` is in the trusted admission closure, not the CLI package.

        Moving it under ``change_harness.cli`` would make the admission entry
        point execute the product CLI package initializer (and its dispatch
        imports) unless the package were made lazy. It stays flat until the
        admission CLI has its own decomposition.
        """

        self.assertTrue((PACKAGE / "report.py").is_file())
        self.assertFalse((PACKAGE / "cli" / "report.py").exists())
        self.assertIn("src/change_harness/report.py", set(_gate_module().GATE_SCRIPT_FILES))


if __name__ == "__main__":
    unittest.main()
