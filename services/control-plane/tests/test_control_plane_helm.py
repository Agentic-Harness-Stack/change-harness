"""Validation for the one control-plane Helm chart.

The chart is validated without a live cluster. Static checks always run; when
the Helm binary is available the tests also lint and template the chart, and
assert that the Deployment and the pre-upgrade migration Job resolve to the
same digest-pinned image.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore[assignment]

from service_support import REPO_ROOT as REPO

DEPLOY = REPO / "deploy" / "control-plane"
CHART = DEPLOY / "helm" / "change-harness"
SERVICE_SRC = REPO / "services" / "control-plane" / "src"
DIGEST = "sha256:" + "a" * 64
IMAGE_REPOSITORY = "ghcr.io/agentic-harness-stack/change-harness-control-plane"
SECRET_NAME = re.compile(
    r"(secret|token|password|passwd|private[_-]?key|api[_-]?key)",
    re.IGNORECASE,
)


def helm_binary() -> str | None:
    return shutil.which("helm")


def run_helm(*args: str) -> subprocess.CompletedProcess[str]:
    helm = helm_binary()
    if helm is None:  # pragma: no cover - callers check first
        raise unittest.SkipTest("helm is not installed")
    return subprocess.run(
        [helm, *args],
        capture_output=True,
        text=True,
        check=False,
    )


def chart_text() -> str:
    return "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(CHART.rglob("*"))
        if path.is_file()
    )


def load_rendered(output: str) -> list[dict]:
    if yaml is None:  # pragma: no cover - class is YAML-gated
        raise unittest.SkipTest("PyYAML is not installed")
    documents = []
    for document in yaml.safe_load_all(output):
        if isinstance(document, dict):
            documents.append(document)
    return documents


def document_of(
    documents: list[dict], kind: str, name_suffix: str = ""
) -> dict:
    matches = [
        document
        for document in documents
        if document.get("kind") == kind
        and str(document.get("metadata", {}).get("name", "")).endswith(
            name_suffix
        )
    ]
    if len(matches) != 1:
        raise AssertionError(
            f"expected one {kind}{name_suffix!r}, found {len(matches)}"
        )
    return matches[0]


@unittest.skipUnless(yaml is not None, "PyYAML is not installed")
class HelmChartTests(unittest.TestCase):
    def test_chart_metadata_and_values_parse(self) -> None:
        chart = yaml.safe_load((CHART / "Chart.yaml").read_text(encoding="utf-8"))
        values = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))
        self.assertEqual(chart["apiVersion"], "v2")
        self.assertEqual(chart["name"], "change-harness-control-plane")
        self.assertEqual(chart["type"], "application")
        self.assertEqual(chart["version"], "0.1.0-dev.0")
        self.assertEqual(chart["appVersion"], "0.1.0.dev0")
        self.assertEqual(chart["kubeVersion"], ">=1.27.0-0")
        self.assertEqual(
            values["image"]["repository"], IMAGE_REPOSITORY
        )
        self.assertEqual(values["image"]["digest"], "")
        self.assertEqual(values["image"]["tag"], "")
        self.assertEqual(values["securityContext"]["readOnlyRootFilesystem"], True)
        self.assertEqual(values["securityContext"]["allowPrivilegeEscalation"], False)
        self.assertIn("ALL", values["securityContext"]["capabilities"]["drop"])
        self.assertEqual(values["podSecurityContext"]["runAsNonRoot"], True)
        self.assertEqual(
            values["serviceAccount"]["automountServiceAccountToken"], False
        )
        self.assertTrue(values["migration"]["enabled"])
        self.assertEqual(values["migration"]["backoffLimit"], 2)
        self.assertEqual(
            values["persistence"]["accessModes"], ["ReadWriteOnce"]
        )

    def test_one_chart_in_the_repository(self) -> None:
        charts = [
            path
            for path in REPO.rglob("Chart.yaml")
            if ".git" not in path.parts
        ]
        self.assertEqual(
            [path.relative_to(REPO).as_posix() for path in charts],
            ["deploy/control-plane/helm/change-harness/Chart.yaml"],
        )
        chart = yaml.safe_load((CHART / "Chart.yaml").read_text(encoding="utf-8"))
        self.assertNotIn("dependencies", chart)
        self.assertFalse((CHART / "charts").exists())

    def test_templates_are_present(self) -> None:
        for name in (
            "_helpers.tpl",
            "deployment.yaml",
            "migration-job.yaml",
            "pvc.yaml",
            "service.yaml",
            "serviceaccount.yaml",
            "NOTES.txt",
        ):
            with self.subTest(name=name):
                self.assertTrue((CHART / "templates" / name).is_file())

    def test_image_is_pinned_by_digest_or_explicit_tag(self) -> None:
        values = (CHART / "values.yaml").read_text(encoding="utf-8")
        helpers = (CHART / "templates" / "_helpers.tpl").read_text(
            encoding="utf-8"
        )
        deployment = (CHART / "templates" / "deployment.yaml").read_text(
            encoding="utf-8"
        )
        job = (CHART / "templates" / "migration-job.yaml").read_text(
            encoding="utf-8"
        )

        self.assertIn("digest: \"\"", values)
        self.assertIn('include "change-harness.image" .', deployment)
        self.assertIn('include "change-harness.image" .', job)
        # The single helper renders repository@digest, refuses a mutable tag
        # next to a digest, and validates the digest shape.
        self.assertIn('printf "%s@%s"', helpers)
        self.assertIn("image.tag and image.digest are mutually exclusive", helpers)
        self.assertIn("image.digest must be a sha256:", helpers)
        self.assertIn("^sha256:[0-9a-f]{64}$", helpers)
        self.assertIn("default .Chart.AppVersion", helpers)

    def test_deployment_is_non_root_read_only_and_probed(self) -> None:
        text = (CHART / "templates" / "deployment.yaml").read_text(
            encoding="utf-8"
        )
        for needle in (
            "automountServiceAccountToken:",
            "securityContext:",
            "toYaml .Values.securityContext",
            "toYaml .Values.podSecurityContext",
            "path: {{ .Values.probes.liveness.path }}",
            "path: {{ .Values.probes.readiness.path }}",
            "secretRef:",
            'include "change-harness.stateVolume" .',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        self.assertNotIn("hostNetwork: true", text)
        self.assertNotIn("privileged: true", text)

    def test_migration_job_reuses_the_deployment_image_and_boundary(self) -> None:
        text = (CHART / "templates" / "migration-job.yaml").read_text(
            encoding="utf-8"
        )
        deployment = (CHART / "templates" / "deployment.yaml").read_text(
            encoding="utf-8"
        )
        for needle in (
            'include "change-harness.image" .',
            "change-harness-control-plane-migrate",
            '"helm.sh/hook"',
            "pre-upgrade",
            "restartPolicy: Never",
            "automountServiceAccountToken:",
            "serviceAccountName:",
            "toYaml .Values.securityContext",
            "toYaml .Values.podSecurityContext",
            "secretRef:",
            'include "change-harness.stateVolume" .',
            "name: state",
            "name: tmp",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        self.assertIn('include "change-harness.image" .', deployment)
        self.assertIn("readOnlyRootFilesystem", (CHART / "values.yaml").read_text(encoding="utf-8"))

    def test_no_secret_objects_or_secret_values_in_the_chart(self) -> None:
        secret_kind = re.compile(r"(?m)^\s*kind:\s*Secret\s*$")
        inline_secret = re.compile(r"(?m)^\s*secretKeyRef:\s*$")
        for path in sorted(CHART.rglob("*")):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=path.relative_to(CHART).as_posix()):
                self.assertIsNone(secret_kind.search(text))
                self.assertIsNone(inline_secret.search(text))
                self.assertNotIn("PRIVATE KEY", text)
                self.assertNotIn("private_key", text)
                self.assertNotIn("BEGIN RSA", text)

        values = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))

        def leaves(node, path=()):
            if isinstance(node, dict):
                for key, value in node.items():
                    yield from leaves(value, path + (str(key),))
            elif isinstance(node, list):
                for index, value in enumerate(node):
                    yield from leaves(value, path + (str(index),))
            else:
                yield path, node

        for path, value in leaves(values):
            key = path[-1] if path else ""
            if not SECRET_NAME.search(key):
                continue
            with self.subTest(path=".".join(path)):
                self.assertIn(value, ("", None, False), path)

    def test_helm_lint_passes_when_available(self) -> None:
        completed = run_helm("lint", str(CHART))
        self.assertEqual(
            completed.returncode,
            0,
            completed.stdout + completed.stderr,
        )

    def test_helm_template_pins_deployment_and_migration_to_one_digest(
        self,
    ) -> None:
        completed = run_helm(
            "template",
            "change-harness",
            str(CHART),
            "--set",
            f"image.digest={DIGEST}",
            "--set",
            "persistence.enabled=true",
            "--set",
            "existingSecret.name=change-harness-control-plane",
        )
        self.assertEqual(
            completed.returncode,
            0,
            completed.stdout + completed.stderr,
        )
        documents = load_rendered(completed.stdout)
        deployment = document_of(documents, "Deployment")
        job = document_of(documents, "Job", "-migrate")
        pvc = document_of(documents, "PersistentVolumeClaim")
        expected = f"{IMAGE_REPOSITORY}@{DIGEST}"

        deployment_container = deployment["spec"]["template"]["spec"]["containers"][0]
        job_container = job["spec"]["template"]["spec"]["containers"][0]
        self.assertEqual(deployment_container["image"], expected)
        self.assertEqual(job_container["image"], expected)
        self.assertEqual(
            deployment_container["securityContext"],
            job_container["securityContext"],
        )
        self.assertEqual(
            deployment["spec"]["template"]["spec"]["securityContext"],
            job["spec"]["template"]["spec"]["securityContext"],
        )
        self.assertEqual(
            job_container["command"],
            ["change-harness-control-plane-migrate"],
        )
        self.assertEqual(
            job["metadata"]["annotations"]["helm.sh/hook"], "pre-upgrade"
        )
        self.assertEqual(job_container["envFrom"][0]["secretRef"]["name"],
                         "change-harness-control-plane")
        claim = deployment["spec"]["template"]["spec"]["volumes"][0][
            "persistentVolumeClaim"
        ]["claimName"]
        self.assertEqual(claim, pvc["metadata"]["name"])
        job_claim = job["spec"]["template"]["spec"]["volumes"][0][
            "persistentVolumeClaim"
        ]["claimName"]
        self.assertEqual(job_claim, claim)
        self.assertFalse(
            [document for document in documents if document.get("kind") == "Secret"]
        )

    def test_helm_template_rejects_an_invalid_digest(self) -> None:
        completed = run_helm(
            "template",
            "change-harness",
            str(CHART),
            "--set",
            "image.digest=sha256:not-a-digest",
        )
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("image.digest must be a sha256:", completed.stderr)

    def test_helm_template_enforces_single_replica_and_persistence(self) -> None:
        base = (
            "template",
            "change-harness",
            str(CHART),
            "--set",
            f"image.digest={DIGEST}",
        )
        completed = run_helm(*base, "--set", "replicaCount=2")
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("replicaCount", completed.stderr)

        completed = run_helm(
            *base, "--set", "config.CHANGE_HARNESS_REMOTE_UI=1"
        )
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("persistence", completed.stderr)

        completed = run_helm(
            *base,
            "--set",
            "config.CHANGE_HARNESS_REMOTE_UI=1",
            "--set",
            "persistence.enabled=true",
        )
        self.assertEqual(
            completed.returncode,
            0,
            completed.stdout + completed.stderr,
        )
        deployment = document_of(load_rendered(completed.stdout), "Deployment")
        self.assertEqual(deployment["spec"]["strategy"]["type"], "Recreate")
        self.assertEqual(deployment["spec"]["replicas"], 1)

    def test_helm_template_rejects_a_tag_alongside_a_digest(self) -> None:
        completed = run_helm(
            "template",
            "change-harness",
            str(CHART),
            "--set",
            f"image.digest={DIGEST}",
            "--set",
            "image.tag=v0.1.0",
        )
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("mutually exclusive", completed.stderr)

    def test_helm_template_defaults_to_the_chart_app_version(self) -> None:
        completed = run_helm("template", "change-harness", str(CHART))
        self.assertEqual(
            completed.returncode,
            0,
            completed.stdout + completed.stderr,
        )
        documents = load_rendered(completed.stdout)
        deployment = document_of(documents, "Deployment")
        self.assertEqual(
            deployment["spec"]["template"]["spec"]["containers"][0]["image"],
            f"{IMAGE_REPOSITORY}:0.1.0.dev0",
        )

    def test_helm_template_uses_an_existing_claim_without_creating_a_pvc(
        self,
    ) -> None:
        completed = run_helm(
            "template",
            "change-harness",
            str(CHART),
            "--set",
            "persistence.enabled=true",
            "--set",
            "persistence.existingClaim=control-plane-data",
        )
        self.assertEqual(
            completed.returncode,
            0,
            completed.stdout + completed.stderr,
        )
        documents = load_rendered(completed.stdout)
        self.assertFalse(
            [
                document
                for document in documents
                if document.get("kind") == "PersistentVolumeClaim"
            ]
        )
        deployment = document_of(documents, "Deployment")
        job = document_of(documents, "Job", "-migrate")
        claim = deployment["spec"]["template"]["spec"]["volumes"][0][
            "persistentVolumeClaim"
        ]["claimName"]
        self.assertEqual(claim, "control-plane-data")
        self.assertEqual(
            job["metadata"]["annotations"]["helm.sh/hook"],
            "pre-install,pre-upgrade",
        )


class MigrationEntrypointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        sys.path.insert(0, str(SERVICE_SRC))
        try:
            from control_plane import migration
        except Exception as exc:  # pragma: no cover - optional package path
            raise unittest.SkipTest(f"control_plane is unavailable: {exc}")
        finally:
            sys.path.remove(str(SERVICE_SRC))
        cls.migration = migration

    def run_migration(self, argv: list[str]) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(
            stderr
        ):
            status = self.migration.main(argv)
        return status, stdout.getvalue(), stderr.getvalue()

    def test_migrate_initializes_and_reinitializes_the_store(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = Path(directory) / "control-plane.sqlite3"
            status, stdout, _ = self.run_migration(["--store", str(store)])
            self.assertEqual(status, 0)
            self.assertEqual(json.loads(stdout)["schema_version"], 2)
            self.assertTrue(store.is_file())
            status, _, _ = self.run_migration(["--store", str(store)])
            self.assertEqual(status, 0)
            sys.path.insert(0, str(SERVICE_SRC))
            try:
                from control_plane.persistence import Store

                with Store(store) as opened:
                    self.assertEqual(opened.schema_version, 2)
            finally:
                sys.path.remove(str(SERVICE_SRC))

    def test_migrate_requires_a_store_path(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            for name in self.migration.STORE_ENV:
                os.environ.pop(name, None)
            status, _, stderr = self.run_migration([])
        self.assertEqual(status, 2)
        self.assertIn("a store path is required", stderr)

    def test_migrate_fails_closed_on_a_corrupt_store(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = Path(directory) / "control-plane.sqlite3"
            store.write_bytes(b"not a sqlite database")
            status, _, stderr = self.run_migration(["--store", str(store)])
        self.assertEqual(status, 2)
        self.assertIn("store initialization failed", stderr)


if __name__ == "__main__":
    unittest.main()
