"""Static guards for the one-image core CLI + control-plane packaging.

These tests read the Dockerfile, Makefile, and documentation as text. They do
not invoke Docker or podman, so they run without a daemon and cannot claim that
the image was built or that the server starts. Build evidence remains a manual
step recorded in ``deploy/control-plane/README.md``.
"""

from __future__ import annotations

import re
import tomllib
import unittest
from pathlib import Path

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
DOCKERFILE = REPO / "deploy" / "control-plane" / "Dockerfile"
DEPLOY_INDEX = REPO / "deploy" / "README.md"
DEPLOY_README = REPO / "deploy" / "control-plane" / "README.md"
INSTALL_DOC = REPO / "docs" / "operations" / "start" / "install.md"
OPERATIONS_INDEX = REPO / "docs" / "operations" / "README.md"
CONTAINER_WORKFLOW = REPO / ".github" / "workflows" / "container-smoke.yml"
CI_WORKFLOW = REPO / ".github" / "workflows" / "ci.yml"
RELEASE_WORKFLOW = REPO / ".github" / "workflows" / "release.yml"
PLATFORM_WORKFLOW = REPO / ".github" / "workflows" / "platform-smoke.yml"
COMPOSE_FILE = REPO / "deploy" / "control-plane" / "compose.yaml"
ENV_EXAMPLE = REPO / "deploy" / "control-plane" / "control-plane.env.example"
OFFLINE_README = REPO / "deploy" / "offline" / "README.md"
OFFLINE_SCRIPT = REPO / "deploy" / "offline" / "build-bundle.sh"
SYSTEMD_UNIT = REPO / "deploy" / "systemd" / "change-harness-control-plane.service"
REMOTE_UI_DOC = REPO / "docs" / "operations" / "control-plane-remote-ui.md"
UPGRADE_DOC = REPO / "docs" / "operations" / "control-plane-upgrade.md"
UPGRADE_DRILL = (
    REPO / "deploy" / "control-plane" / "drill" / "control_plane_upgrade_drill.py"
)
SERVICE_PYPROJECT = REPO / "services" / "control-plane" / "pyproject.toml"
SERVICE_DOCKERFILE = REPO / "services" / "control-plane" / "Dockerfile"
SERVICES_README = REPO / "services" / "control-plane" / "README.md"
MAKEFILE = REPO / "Makefile"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def logical_lines(text: str) -> list[str]:
    """Join Dockerfile continuations and drop comments and blank lines."""

    result: list[str] = []
    current = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not current and (not line or line.startswith("#")):
            continue
        if line.startswith("#"):
            continue
        if line.endswith("\\"):
            current += line[:-1].rstrip() + " "
            continue
        current += line
        result.append(current.strip())
        current = ""
    if current:
        result.append(current.strip())
    return result


class DockerfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = read(DOCKERFILE)
        cls.lines = logical_lines(cls.text)

    def test_build_context_is_the_repository_root(self) -> None:
        self.assertIn("Build from the repository root", self.text)
        self.assertIn("COPY pyproject.toml README.md ./", self.text)
        self.assertIn("COPY src ./src", self.text)
        self.assertIn(
            "COPY services/control-plane/pyproject.toml ./services/control-plane/pyproject.toml",
            self.text,
        )
        self.assertIn(
            "COPY services/control-plane/src/control_plane ./services/control-plane/src/control_plane",
            self.text,
        )
        # The root context is required; a services-only context would not have
        # the root pyproject or src/change_harness.
        self.assertNotIn("WORKDIR /app/control-plane", self.text)

    def test_copies_root_data_file_sources(self) -> None:
        # setuptools fails the root wheel when a declared data-file is absent,
        # so the install context must include every shipped source directory.
        for directory in ("policies", "profiles", "spec", "scripts", "root"):
            self.assertIn(f"COPY {directory} ./{directory}", self.text)

    def test_installs_core_and_service_in_one_venv(self) -> None:
        self.assertIn("python -m venv /opt/venv", self.text)
        self.assertIn(
            'PATH="/opt/venv/bin:${PATH}"',
            self.text,
        )
        self.assertIn(
            "/opt/venv/bin/python -m pip install --no-cache-dir .",
            self.text,
        )
        self.assertIn(
            '/opt/venv/bin/python -m pip install --no-cache-dir "./services/control-plane[server]"',
            self.text,
        )
        self.assertNotIn('".[server]"', self.text)
        # The install must use the venv interpreter, not the system pip.
        self.assertNotIn("\npip install", self.text)
        self.assertNotIn(" && pip install", self.text)

    def test_ships_public_consumer_bundle_and_deploy_docs(self) -> None:
        for needle in (
            "COPY pyproject.toml README.md LICENSE SECURITY.md /change-harness/",
            ".github/workflows/change-harness-verdict.yml",
            "root/trustees.example.yaml",
            "COPY gate /change-harness/gate",
            "COPY scripts /change-harness/scripts",
            "COPY src /change-harness/src",
            "COPY deploy/README.md /change-harness/DEPLOY.md",
            "COPY deploy/README.md ./DEPLOY.md",
            "COPY deploy/control-plane/README.md ./deploy/control-plane/README.md",
            'org.opencontainers.image.source="https://github.com/Agentic-Harness-Stack/change-harness"',
            "./services/signer ./services/publisher ./services/merger",
            "write_bundle_manifest.py",
            "ARG SOURCE_COMMIT=",
            "AUDITED_REUSE_REFS",
        ):
            self.assertIn(needle, self.text)

    def test_root_metadata_is_cli_only_and_service_owns_the_extra(self) -> None:
        root = tomllib.loads(read(REPO / "pyproject.toml"))
        self.assertNotIn("server", root["project"]["optional-dependencies"])
        find = root["tool"]["setuptools"]["packages"]["find"]
        self.assertEqual(find["where"], ["src"])
        self.assertEqual(find["include"], ["change_harness*"])

        service = tomllib.loads(read(SERVICE_PYPROJECT))
        self.assertIn("server", service["project"]["optional-dependencies"])
        service_find = service["tool"]["setuptools"]["packages"]["find"]
        self.assertIn("control_plane*", service_find["include"])

    def test_service_has_no_second_image(self) -> None:
        self.assertFalse(SERVICE_DOCKERFILE.exists())

    def test_one_image_stage_and_one_shared_version(self) -> None:
        from_lines = [line for line in self.lines if line.upper().startswith("FROM ")]
        self.assertEqual(len(from_lines), 1, from_lines)

        root = tomllib.loads(read(REPO / "pyproject.toml"))
        service = tomllib.loads(read(SERVICE_PYPROJECT))
        self.assertEqual(root["project"]["version"], service["project"]["version"])
        version = root["project"]["version"]
        self.assertIn(f'org.opencontainers.image.version="{version}"', self.text)

    def test_runs_as_non_root(self) -> None:
        users = [
            line.split(None, 1)[1]
            for line in self.lines
            if line.upper().startswith("USER ")
        ]
        self.assertEqual(users, ["controlplane"])
        self.assertNotIn("root", {user.lower() for user in users})
        self.assertIn("useradd --create-home --uid 10001 controlplane", self.text)
        self.assertIn("chown -R controlplane:controlplane /opt/change-harness", self.text)

    def test_copies_no_private_keys_or_secrets(self) -> None:
        copy_or_add = [
            line
            for line in self.lines
            if line.upper().startswith(("COPY ", "ADD "))
        ]
        self.assertTrue(copy_or_add)
        forbidden = re.compile(
            r"(\.pem\b|\.key\b|id_rsa|id_ed25519|\.p12\b|\.pfx\b|secret|token|credential)",
            re.IGNORECASE,
        )
        for line in copy_or_add:
            self.assertIsNone(forbidden.search(line), line)
            # A whole-context COPY would sweep key material and local state in.
            self.assertNotRegex(line, r"^COPY\s+\.\s+\.\s*$")

        for line in self.lines:
            if line.upper().startswith(("ARG ", "ENV ")):
                self.assertNotRegex(
                    line,
                    r"(?i)(secret|token|private[_-]?key|password)",
                    line,
                )

    def test_healthcheck_and_read_only_docs(self) -> None:
        self.assertIn("HEALTHCHECK", self.text)
        self.assertIn("http://127.0.0.1:8765/healthz", self.text)
        self.assertIn("EXPOSE 8765", self.text)
        self.assertIn("COPY docs ./docs", self.text)
        self.assertIn("chown -R root:root /opt/change-harness/docs", self.text)
        self.assertIn("chmod -R a-w /opt/change-harness/docs", self.text)
        self.assertIn('CMD ["change-harness-control-plane"]', self.text)

    def test_service_has_a_standalone_entrypoint(self) -> None:
        service = tomllib.loads(read(SERVICE_PYPROJECT))
        self.assertEqual(
            service["project"]["scripts"]["change-harness-control-plane"],
            "control_plane.__main__:main",
        )
        self.assertTrue(
            (REPO / "services/control-plane/src/control_plane/__main__.py").is_file()
        )

    def test_service_has_a_migration_entrypoint(self) -> None:
        service = tomllib.loads(read(SERVICE_PYPROJECT))
        self.assertEqual(
            service["project"]["scripts"][
                "change-harness-control-plane-migrate"
            ],
            "control_plane.migration:main",
        )
        self.assertTrue(
            (
                REPO
                / "services/control-plane/src/control_plane/migration.py"
            ).is_file()
        )

    def test_control_plane_does_not_ship_an_app_key_signer(self) -> None:
        service = tomllib.loads(read(SERVICE_PYPROJECT))
        dependencies = " ".join(service["project"].get("dependencies") or ())
        dependencies += " ".join(
            item
            for group in (service["project"].get("optional-dependencies") or {}).values()
            for item in group
        )
        self.assertNotIn("PyJWT", dependencies)
        self.assertNotIn("cryptography", dependencies)


class MakefileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = read(MAKEFILE)

    def test_existing_targets_and_default_goal_are_preserved(self) -> None:
        self.assertIn(".DEFAULT_GOAL := help", self.text)
        for target in (
            "help:",
            "install:",
            "test:",
            "runtime:",
            "validate:",
            "check:",
            "lint:",
            "type:",
            "upstream-check:",
            "promotion-check:",
        ):
            self.assertIn(f"\n{target}", self.text)

    def test_control_plane_image_target_uses_explicit_tag(self) -> None:
        self.assertIn("control-plane-image", self.text.split(".PHONY:", 1)[1].split("\n", 1)[0])
        self.assertRegex(
            self.text,
            r"(?m)^CONTROL_PLANE_IMAGE \?= change-harness-control-plane:\S+$",
        )
        block = self.text.split("\ncontrol-plane-image:\n", 1)[1].split("\n\n", 1)[0]
        self.assertIn("docker build", block)
        self.assertIn("-f deploy/control-plane/Dockerfile", block)
        self.assertIn('-t "$(CONTROL_PLANE_IMAGE)" .', block)
        self.assertNotIn("install", block)
        self.assertNotRegex(block, r"(?m)^control-plane-image:\s+\S")


class DocumentationTests(unittest.TestCase):
    def test_install_doc_appends_a_one_image_section_with_a_valid_link(self) -> None:
        text = read(INSTALL_DOC)
        heading = "## One-image build: core CLI plus control plane"
        self.assertIn(heading, text)
        # Appended after the existing structure, not inserted into it.
        self.assertGreater(text.index(heading), text.index("## Troubleshooting"))

        link = "../../../deploy/control-plane/README.md"
        self.assertIn(link, text)
        self.assertTrue((INSTALL_DOC.parent / link).resolve().is_file())
        self.assertIn("make control-plane-image", text)
        self.assertIn("ch server", text)
        self.assertIn("8765", text)

    def test_deploy_readme_documents_build_runtime_and_remaining_work(self) -> None:
        text = read(DEPLOY_README)
        self.assertIn("docker build -f deploy/control-plane/Dockerfile", text)
        self.assertIn("make control-plane-image", text)
        self.assertIn("ch server", text)
        self.assertIn("8765", text)
        self.assertIn("10001", text)
        self.assertIn("HEALTHCHECK", text)
        self.assertIn("read-only", text.lower())
        self.assertIn("SBOM", text)
        self.assertIn("container-smoke.yml", text)
        self.assertIn("/healthz", text)

        link = "../../docs/operations/start/install.md"
        self.assertIn(link, text)
        self.assertTrue((DEPLOY_README.parent / link).resolve().is_file())

    def test_ecs_install_uses_the_checkout_root_not_src(self) -> None:
        text = read(INSTALL_DOC)

        self.assertNotIn("pip install -e /opt/change-harness/src", text)
        self.assertIn("pip install -e /opt/change-harness\n", text)

    def test_service_readme_does_not_claim_there_is_no_auth_or_remote_ui(self) -> None:
        text = read(SERVICES_README)

        self.assertNotIn(
            "No authentication, authorization, tenant isolation, remote UI",
            text,
        )

    def test_deploy_index_lists_every_profile_and_is_linked(self) -> None:
        text = read(DEPLOY_INDEX)

        for profile in (
            "Local console",
            "GitHub Action (default)",
            "Self-hosted runner",
            "Control plane",
            "Offline / air-gapped",
        ):
            self.assertIn(profile, text)
        self.assertIn("../../deploy/README.md", read(OPERATIONS_INDEX))


class ContainerWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = read(CONTAINER_WORKFLOW)

    def test_builds_and_probes_the_one_product_image(self) -> None:
        self.assertIn(
            "docker build -f deploy/control-plane/Dockerfile", self.text
        )
        self.assertIn("ch server --check", self.text)
        self.assertIn("http://127.0.0.1:8765/healthz", self.text)
        self.assertIn("docker rm -f", self.text)

    def test_smokes_the_unified_bundle_docs_and_entrypoints(self) -> None:
        for needle in (
            "test -f /change-harness/DEPLOY.md",
            "test -f /opt/change-harness/deploy/control-plane/README.md",
            "change-harness-signer change-harness-publisher change-harness-merger",
            "unified consumer bundle and deployment docs present",
        ):
            self.assertIn(needle, self.text)

    def test_checks_the_image_for_private_key_material(self) -> None:
        self.assertIn("No App, root, or reviewer private keys in the image", self.text)
        self.assertIn("PRIVATE KEY", self.text)
        self.assertIn("/opt/change-harness/root", self.text)
        self.assertIn("/opt/venv/lib/python3.12/site-packages/control_plane", self.text)

    def test_is_gate_pinned(self) -> None:
        gate = read(REPO / "scripts" / "check_trust_policy.py")
        self.assertIn(".github/workflows/container-smoke.yml", gate)


class ServiceWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = read(CI_WORKFLOW)

    def test_installs_core_and_service_server_for_the_service_suite(self) -> None:
        self.assertIn('-e . -e "services/control-plane[server]"', self.text)
        self.assertIn("services/control-plane/tests", self.text)
        self.assertIn("python3 -m unittest discover", self.text)

    def test_runs_the_helm_chart_tests_with_pinned_helm(self) -> None:
        # The chart test moved with the service suite; this job still installs
        # Helm so the service discovery run executes it instead of skipping.
        self.assertIn("services/control-plane/tests", self.text)
        self.assertIn("Install pinned Helm", self.text)
        self.assertIn("helm-v${version}-linux-amd64.tar.gz", self.text)
        self.assertIn("sha256sum -c -", self.text)

    def test_makes_the_service_job_required_for_the_test_check(self) -> None:
        self.assertIn("needs: service-authority", self.text)
        self.assertRegex(
            self.text,
            r"needs\['service-authority'\]\.result != 'success'",
        )

    def test_is_gate_pinned(self) -> None:
        gate = read(REPO / "scripts" / "check_trust_policy.py")
        self.assertIn(".github/workflows/ci.yml", gate)


class ReleaseWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = read(RELEASE_WORKFLOW)

    def test_builds_both_distributions(self) -> None:
        self.assertIn("python -m build --sdist --wheel --outdir dist .", self.text)
        self.assertIn(
            "python -m build --sdist --wheel --outdir dist services/control-plane",
            self.text,
        )

    def test_verifies_wheels_and_server_preflight(self) -> None:
        self.assertIn("change_harness_control_plane-*", self.text)
        self.assertIn("ch\" server --check", self.text)
        self.assertIn("SHA256SUMS", self.text)

    def test_publishes_github_release_and_optional_pypi(self) -> None:
        self.assertIn("gh release upload", self.text)
        self.assertIn("vars.PYPI_PUBLISH == 'true'", self.text)
        self.assertIn("pypa/gh-action-pypi-publish@", self.text)
        self.assertIn("attestations: true", self.text)
        self.assertIn("uvx --from", self.text)
        self.assertNotIn("PYPI_API_TOKEN", self.text)
        self.assertNotIn("twine upload", self.text)

    def test_release_is_published_only_after_image_and_native_evidence(self) -> None:
        self.assertIn("publish-release:", self.text)
        self.assertIn(
            "needs: [build, image, native-evidence]", self.text
        )
        self.assertIn("publish-pypi:\n    needs: publish-release", self.text)
        self.assertIn("name: native-evidence", self.text)
        self.assertNotIn(
            "gh release upload \"$GITHUB_REF_NAME\" dist/*", self.text
        )

    def test_image_job_scans_the_filesystem_for_secrets(self) -> None:
        for needle in (
            "gitleaks",
            "docker create --name ch-image-scan",
            "docker export ch-image-scan",
            "image.gitleaks.json",
            "--report-path",
        ):
            self.assertIn(needle, self.text)

    def test_verifies_all_five_pypi_distributions(self) -> None:
        for name in (
            "change-harness-control-plane[server]",
            "change-harness-signer",
            "change-harness-publisher",
            "change-harness-merger",
        ):
            self.assertIn(f'"{name}==${{version}}"', self.text)
        self.assertIn('change-harness-signer" --check', self.text)

    def test_chart_uses_the_mapped_product_version(self) -> None:
        self.assertIn("chart_version=${version/.dev/-dev.}", self.text)
        self.assertIn('--version "$chart_version"', self.text)
        self.assertIn('--app-version "$version"', self.text)

    def test_manual_dispatch_is_a_non_publishing_dry_run(self) -> None:
        self.assertIn("workflow_dispatch:", self.text)
        self.assertIn(
            "A tag push is the only publishing path", self.text
        )
        self.assertGreaterEqual(
            self.text.count("if: github.event_name == 'push'"), 5
        )
        self.assertIn(
            "github.event_name == 'push' && vars.PYPI_PUBLISH == 'true'",
            self.text,
        )

    def test_records_digest_sbom_scan_and_signature(self) -> None:
        for needle in (
            "packages: write",
            "containerimage.digest",
            "syft",
            "osv-scanner",
            "cosign\" sign",
            "cosign\" verify",
            "image.sigstore.json",
            "ghcr.io/",
        ):
            self.assertIn(needle, self.text)
        self.assertIn("gh release upload", self.text)

    def test_publishes_the_single_unified_ghcr_package(self) -> None:
        self.assertIn('echo "IMAGE=ghcr.io/${GITHUB_REPOSITORY,,}/change-harness" >> "$GITHUB_ENV"', self.text)
        self.assertIn("cp README.md release-assets/README.md", self.text)
        self.assertIn("cp deploy/README.md release-assets/DEPLOY.md", self.text)
        self.assertIn("cp deploy/control-plane/README.md release-assets/DEPLOY.control-plane.md", self.text)
        self.assertIn("fetch-depth: 0", self.text)
        self.assertIn("write_bundle_manifest.py --print-audited-refs --source .", self.text)
        self.assertIn('--build-arg SOURCE_COMMIT="$source_commit"', self.text)

    def test_packages_the_one_chart_with_the_image_digest(self) -> None:
        for needle in (
            "Install pinned Helm",
            "helm-v${version}-linux-amd64.tar.gz",
            "sha256sum -c -",
            "helm lint",
            "helm package",
            "values.release.yaml",
            "@${digest}",
            "*.tgz",
            "SHA256SUMS",
            "--tag \"$IMAGE:${version}\"",
        ):
            self.assertIn(needle, self.text)
        self.assertIn("gh release upload", self.text)

    def test_is_gate_pinned(self) -> None:
        gate = read(REPO / "scripts" / "check_trust_policy.py")
        self.assertIn(".github/workflows/release.yml", gate)


class DeployAssetsTests(unittest.TestCase):
    def test_compose_is_read_only_non_root_and_loopback(self) -> None:
        text = read(COMPOSE_FILE)

        for needle in (
            "read_only: true",
            "cap_drop:",
            "no-new-privileges:true",
            'user: "10001:10001"',
            "127.0.0.1:8765:8765",
            "http://127.0.0.1:8765/healthz",
            "env_file:",
            "stop_grace_period: 30s",
        ):
            self.assertIn(needle, text)

    def test_env_example_covers_oauth_store_and_audit(self) -> None:
        text = read(ENV_EXAMPLE)

        for key in (
            "CHANGE_HARNESS_REMOTE_UI=1",
            "CHANGE_HARNESS_TENANT_ID=",
            "CHANGE_HARNESS_STORE=",
            "CHANGE_HARNESS_REMOTE_UI_AUDIT_LOG=",
            "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_ID=",
            "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_SECRET=",
            "CHANGE_HARNESS_GITHUB_OAUTH_REDIRECT_URI=",
            "CHANGE_HARNESS_GITHUB_OAUTH_STATE_SECRET=",
            "CHANGE_HARNESS_SESSION_SECRET=",
        ):
            self.assertIn(key, text)
        self.assertIn("replace-with", text)

    def test_remote_ui_and_upgrade_runbooks_are_linked(self) -> None:
        operations = read(OPERATIONS_INDEX)
        for name in (
            "control-plane-remote-ui.md",
            "control-plane-upgrade.md",
        ):
            self.assertIn(name, operations)
            self.assertTrue((REPO / "docs" / "operations" / name).is_file())
        self.assertIn("control-plane-remote-ui.md", read(DEPLOY_README))
        self.assertIn("control-plane-upgrade.md", read(DEPLOY_README))

    def test_upgrade_drill_is_bounded_and_documented(self) -> None:
        self.assertTrue(UPGRADE_DRILL.is_file())
        script = read(UPGRADE_DRILL)
        for needle in (
            'REPORT_SCHEMA = "change-harness/control-plane-upgrade-drill/v0.1"',
            '"image", "inspect"',
            '"server",',
            '"--check",',
            '"/healthz"',
            '"/ui/login"',
            "schema is newer than this runtime",
            "--runtime",
            "--keep",
        ):
            self.assertIn(needle, script)
        for forbidden in (
            "docker build",
            "docker push",
            "docker tag",
            "docker login",
            "git tag",
        ):
            self.assertNotIn(forbidden, script)

        runbook = read(UPGRADE_DOC)
        for heading in ("## Automated local drill", "### Preconditions", "### Known limitations"):
            self.assertIn(heading, runbook)
        self.assertIn("control_plane_upgrade_drill.py", runbook)
        self.assertIn("--runtime local", runbook)
        self.assertIn("exit status 0", runbook.lower())
        self.assertIn("exit status 1", runbook.lower())
        self.assertIn("exit status 2", runbook.lower())
        self.assertIn("control_plane_upgrade_drill.py", read(DEPLOY_README))
        self.assertIn("skip report", read(DEPLOY_README))

    def test_offline_bundle_is_linked_and_offline_safe(self) -> None:
        index = read(DEPLOY_INDEX)
        self.assertIn("offline/README.md", index)

        script = read(OFFLINE_SCRIPT)
        for needle in (
            "set -euo pipefail",
            "pip wheel --no-deps",
            "pip download",
            "MANIFEST.sha256",
        ):
            self.assertIn(needle, script)
        self.assertNotIn("change-harness[server]", script)

        readme = read(OFFLINE_README)
        self.assertIn("sha256sum -c MANIFEST.sha256", readme)
        self.assertIn("--no-index", readme)
        self.assertIn("change-harness-control-plane[server]", readme)

    def test_systemd_unit_is_hardened_and_documented(self) -> None:
        unit = read(SYSTEMD_UNIT)

        for needle in (
            "User=change-harness",
            "EnvironmentFile=/etc/change-harness/control-plane.env",
            "ExecStart=/opt/change-harness/venv/bin/ch server",
            "StateDirectory=change-harness",
            "LogsDirectory=change-harness",
            "NoNewPrivileges=true",
            "ProtectSystem=strict",
            "CapabilityBoundingSet=",
            "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6",
        ):
            self.assertIn(needle, unit)
        self.assertIn("../systemd/change-harness-control-plane.service", read(DEPLOY_README))
        self.assertIn("systemd", read(DEPLOY_INDEX).lower())


class PlatformWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = read(PLATFORM_WORKFLOW)

    def test_covers_linux_windows_and_macos(self) -> None:
        for runner in ("ubuntu-latest", "windows-latest", "macos-latest"):
            self.assertIn(runner, self.text)
        self.assertIn('python: ["3.12"]', self.text)

    def test_installs_the_wheel_and_smokes_cli_and_ui(self) -> None:
        for needle in (
            "python -m pip install .",
            "ch version",
            "change_harness.local_ui.server",
            "test_runtime.py",
            "test_ui_server.py",
            "test_cli_server.py",
        ):
            self.assertIn(needle, self.text)

    def test_is_gate_pinned(self) -> None:
        gate = read(REPO / "scripts" / "check_trust_policy.py")
        self.assertIn(".github/workflows/platform-smoke.yml", gate)


if __name__ == "__main__":
    unittest.main()
