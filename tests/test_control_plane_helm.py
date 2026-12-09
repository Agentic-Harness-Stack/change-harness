"""Static validation for the control-plane Helm chart skeleton.

The chart is validated without a live cluster. If the Helm binary is available
the test also runs `helm lint`; otherwise it checks the same fail-closed
properties directly from the chart sources.
"""

from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore[assignment]

REPO = Path(__file__).resolve().parents[1]
CHART = REPO / "deploy" / "control-plane" / "helm" / "change-harness"


@unittest.skipUnless(yaml is not None, "PyYAML is not installed")
class HelmChartTests(unittest.TestCase):
    def test_chart_metadata_and_values_parse(self) -> None:
        chart = yaml.safe_load((CHART / "Chart.yaml").read_text(encoding="utf-8"))
        values = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))
        self.assertEqual(chart["apiVersion"], "v2")
        self.assertEqual(chart["name"], "change-harness-control-plane")
        self.assertEqual(chart["type"], "application")
        self.assertEqual(chart["appVersion"], "0.1.0.dev0")
        self.assertEqual(values["securityContext"]["readOnlyRootFilesystem"], True)
        self.assertEqual(values["securityContext"]["allowPrivilegeEscalation"], False)
        self.assertIn("ALL", values["securityContext"]["capabilities"]["drop"])
        self.assertEqual(values["podSecurityContext"]["runAsNonRoot"], True)
        self.assertEqual(values["serviceAccount"]["automountServiceAccountToken"], False)

    def test_templates_are_present(self) -> None:
        for name in (
            "_helpers.tpl",
            "deployment.yaml",
            "service.yaml",
            "serviceaccount.yaml",
            "NOTES.txt",
        ):
            with self.subTest(name=name):
                self.assertTrue((CHART / "templates" / name).is_file())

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
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        self.assertNotIn("hostNetwork: true", text)
        self.assertNotIn("privileged: true", text)

    def test_no_secret_objects_or_private_keys_in_the_chart(self) -> None:
        for path in sorted(CHART.rglob("*")):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=path.relative_to(CHART).as_posix()):
                self.assertNotIn("kind: Secret", text)
                self.assertNotIn("PRIVATE KEY", text)
                self.assertNotIn("private_key", text)
                self.assertNotIn("BEGIN RSA", text)

    def test_helm_is_used_when_available(self) -> None:
        helm = shutil.which("helm")
        if helm is None:
            self.skipTest("helm is not installed")
        completed = subprocess.run(
            [helm, "lint", str(CHART)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            completed.returncode,
            0,
            completed.stdout + completed.stderr,
        )


if __name__ == "__main__":
    unittest.main()
