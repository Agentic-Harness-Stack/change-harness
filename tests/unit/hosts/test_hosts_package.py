"""Contract for the provider-neutral ``hosts`` domain package.

The pure adapters moved from the control-plane service into
``change_harness.hosts``. This test keeps the two properties that made the move
safe:

* the canonical adapters live in the core package and import only the standard
  library plus pure low-layer core modules (``change_harness.host_contract``
  and the stdlib-only ``change_harness.resources`` path resolver); they never
  grow an edge into the control-plane service, a server dependency, a forge
  SDK, or gate authority;
* the historical ``control_plane.hosts`` import paths keep returning the
  canonical objects, while webhook dispatch and settings stay in the service.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import ast
import importlib
import sys
import unittest
from pathlib import Path

REPO = repo_root()
PACKAGE = REPO / "src" / "change_harness"
HOSTS = PACKAGE / "hosts"
SERVICES = REPO / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(REPO / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

PUBLIC = {
    "forge": (
        "ChangeRef",
        "Commit",
        "ForgePort",
        "MemoryForge",
        "MergePort",
    ),
    "gerrit": (
        "CHECK_NAME",
        "GerritHostAdapter",
        "GerritWebhookError",
        "PATCHSET_CREATED",
        "REVIEW_TAG",
        "VERIFIED_LABEL",
        "build_verified_label",
        "parse_event",
    ),
    "github_forge": (
        "DEFAULT_API_BASE",
        "GitHubForge",
        "GitHubForgeError",
        "HttpPostTransport",
        "HttpPutTransport",
        "HttpTransport",
    ),
    "github": (
        "CHECK_RUN_NAME",
        "GITHUB_EVENT_HEADER",
        "MERGE_GROUP_EVENT",
        "PULL_REQUEST_EVENT",
        "GitHubHostAdapter",
        "GitHubWebhookError",
        "build_check_run",
        "parse_event",
    ),
    "gitlab_forge": (
        "DEFAULT_API_BASE",
        "GitLabForge",
        "GitLabForgeError",
        "HttpTransport",
    ),
    "gitlab": (
        "COMMIT_STATUS_NAME",
        "GITLAB_EVENT_HEADER",
        "MERGE_REQUEST_KIND",
        "GitLabHostAdapter",
        "GitLabWebhookError",
        "build_commit_status",
        "parse_event",
    ),
    "webhook": (
        "GITHUB_SIGNATURE_HEADER",
        "GITLAB_TOKEN_HEADER",
        "WebhookVerificationError",
        "header_value",
        "secret_bytes",
        "verify_github_signature",
        "verify_gitlab_token",
    ),
}

PACKAGE_EXPORTS = (
    "GerritHostAdapter",
    "GerritWebhookError",
    "GitHubHostAdapter",
    "GitHubWebhookError",
    "GitLabHostAdapter",
    "GitLabWebhookError",
    "HostAdapter",
    "WebhookVerificationError",
)

FORBIDDEN = (
    "control_plane",
    "fastapi",
    "starlette",
    "uvicorn",
    "githubkit",
    "gitlab",
    "jwt",
    "requests",
    "change_harness.admission",
    "change_harness.admission_cli",
    "change_harness.cli",
    "change_harness.pin",
    "change_harness.pin_lines",
    "change_harness.report",
    "change_harness.root_approval",
    "change_harness.root_approval_upload",
    "change_harness.root_custody",
    "change_harness.root_establishment",
    "change_harness.root_policy",
    "change_harness.root_sign",
    "change_harness.root",
    "change_harness.signature",
    "change_harness.verification",
    "change_harness.custody",
    "change_harness.verification_report",
    "change_harness.verify",
    "change_harness.verify_profile",
)


def _module_name(path: Path) -> str:
    relative = path.resolve().relative_to(PACKAGE.parent)
    return ".".join(relative.with_suffix("").parts)


def _resolve(path: Path, level: int, module: str | None) -> str:
    base = path.parent
    for _ in range(max(0, level - 1)):
        base = base.parent
    package = _module_name(base / "__init__.py")
    return package if module is None else f"{package}.{module}"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                target = _resolve(path, node.level, node.module)
            else:
                target = node.module or ""
            if node.module is None:
                names.update(f"{target}.{alias.name}" for alias in node.names)
            else:
                names.add(target)
                names.update(f"{target}.{alias.name}" for alias in node.names)
    return names


def _matches(name: str, prefixes: tuple[str, ...]) -> bool:
    return any(name == prefix or name.startswith(prefix + ".") for prefix in prefixes)


class HostsPackageTests(unittest.TestCase):
    def test_canonical_modules_live_in_the_hosts_package(self) -> None:
        for name in PUBLIC:
            module = importlib.import_module(f"change_harness.hosts.{name}")
            with self.subTest(module=name):
                self.assertEqual(Path(module.__file__).resolve().parent, HOSTS)

    def test_package_exports_the_host_adapter_protocol(self) -> None:
        canonical = importlib.import_module("change_harness.hosts")
        for symbol in PACKAGE_EXPORTS:
            with self.subTest(symbol=symbol):
                self.assertTrue(hasattr(canonical, symbol))

    def test_legacy_service_import_paths_reuse_the_canonical_objects(self) -> None:
        package = importlib.import_module("control_plane.hosts")
        canonical_package = importlib.import_module("change_harness.hosts")
        for symbol in PACKAGE_EXPORTS:
            with self.subTest(module="control_plane.hosts", symbol=symbol):
                self.assertIs(
                    getattr(package, symbol), getattr(canonical_package, symbol)
                )
        for name, symbols in PUBLIC.items():
            # Forge adapters became canonical in ``change_harness.hosts``; the
            # service never exposed a ``control_plane.hosts`` path for them.
            if not (SERVICES / "control_plane" / "hosts" / f"{name}.py").is_file():
                continue
            canonical = importlib.import_module(f"change_harness.hosts.{name}")
            legacy = importlib.import_module(f"control_plane.hosts.{name}")
            for symbol in symbols:
                with self.subTest(module=name, symbol=symbol):
                    self.assertIs(getattr(legacy, symbol), getattr(canonical, symbol))

    def test_hosts_modules_are_pure_and_do_not_import_the_service_or_gate(self) -> None:
        for path in sorted(HOSTS.glob("*.py")):
            for imported in sorted(_imports(path)):
                with self.subTest(path=path.relative_to(REPO).as_posix(), import_=imported):
                    self.assertFalse(
                        _matches(imported, FORBIDDEN),
                        f"{path.name} imports {imported}",
                    )
                    if imported == "change_harness.host_contract" or imported.startswith(
                        "change_harness.host_contract."
                    ):
                        continue
                    if imported == "change_harness.hosts" or imported.startswith(
                        "change_harness.hosts."
                    ):
                        continue
                    # The protection read/derive model stores its snapshot
                    # under the shared per-user state root. ``resources`` is the
                    # stdlib-only path resolver at the bottom of the core
                    # graph, so it carries no gate, service, or CLI authority.
                    if imported in {
                        "change_harness.resources",
                        "change_harness.__init__.resources",
                    } or imported.startswith("change_harness.resources."):
                        continue
                    self.assertIn(
                        imported.split(".")[0],
                        sys.stdlib_module_names,
                        f"{path.name} imports non-stdlib module {imported}",
                    )

    def test_hosts_modules_do_not_import_their_service_shims(self) -> None:
        shims = tuple(f"control_plane.hosts.{name}" for name in PUBLIC)
        for path in sorted(HOSTS.glob("*.py")):
            for imported in sorted(_imports(path)):
                with self.subTest(path=path.relative_to(REPO).as_posix(), import_=imported):
                    self.assertFalse(_matches(imported, shims), f"{path.name} imports {imported}")


if __name__ == "__main__":
    unittest.main()
