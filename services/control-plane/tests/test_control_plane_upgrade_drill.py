"""Tests for the bounded control-plane upgrade/rollback drill.

These tests keep the always-on checks offline and bounded. The end-to-end case
uses local mode, which needs the ``server`` extra but no Docker daemon and no
credentials. Set ``CONTROL_PLANE_DRILL_IMAGE`` to an existing local image to run
the opt-in image-mode case as well.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from service_support import REPO_ROOT

DRILL = REPO_ROOT / "deploy" / "control-plane" / "drill" / "control_plane_upgrade_drill.py"


def load_drill() -> object:
    specification = importlib.util.spec_from_file_location(
        "control_plane_upgrade_drill", DRILL
    )
    assert specification is not None and specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


def local_runtime_available() -> bool:
    try:
        import control_plane  # noqa: F401
        import fastapi  # noqa: F401
        import uvicorn  # noqa: F401
    except ImportError:
        return False
    return True


class FixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.drill = load_drill()

    def test_fixture_is_a_schema_v1_store_with_fixture_rows(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = root / "data" / "control-plane.sqlite3"
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = self.drill._fixture_main(
                    ["--root", str(root), "init-v1", "--store", str(store)]
                )
            self.assertEqual(status, 0, output.getvalue())
            document = json.loads(output.getvalue())
            self.assertTrue(document["ok"])
            schema = self.drill._read_schema(store)
            self.assertEqual(schema["schema_name"], self.drill.SCHEMA_NAME)
            self.assertEqual(schema["schema_version"], self.drill.SCHEMA_V1)
            self.assertFalse(schema["has_repo_id"])
            self.assertEqual(schema["tenant_rows"], 1)
            self.assertEqual(schema["session_rows"], 1)

    def test_fixture_refuses_paths_outside_its_scratch_root(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "scratch"
            root.mkdir()
            outside = Path(directory) / "outside.sqlite3"
            with self.assertRaises(self.drill.DrillFailure):
                self.drill._ensure_within(root, outside)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = self.drill._fixture_main(
                    ["--root", str(root), "init-v1", "--store", str(outside)]
                )
            self.assertEqual(status, 1)
            self.assertFalse(json.loads(output.getvalue())["ok"])
            self.assertFalse(outside.exists())


class DrillSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = DRILL.read_text(encoding="utf-8")

    def test_script_cannot_build_tag_or_publish_an_image(self) -> None:
        forbidden = re.compile(
            r"\b(?:docker\s+(?:build|push|tag|login)|git\s+tag)\b", re.IGNORECASE
        )
        self.assertIsNone(forbidden.search(self.text))

    def test_script_only_uses_an_existing_local_image(self) -> None:
        self.assertIn('"image", "inspect"', self.text)
        self.assertIn('"run"', self.text)
        self.assertIn("--network", self.text)
        self.assertIn('"none"', self.text)
        self.assertIn('"server", "--check"', self.text)
        self.assertIn("schema is newer than this runtime", self.text)

    def test_docker_unavailable_is_a_skip_not_a_pass(self) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                str(DRILL),
                "--runtime",
                "image",
                "--docker",
                str(Path(tempfile.gettempdir()) / "no-such-docker-binary"),
            ],
            text=True,
            capture_output=True,
            timeout=30,
            cwd=REPO_ROOT,
        )
        self.assertEqual(completed.returncode, 2, completed.stderr)
        document = json.loads(completed.stdout)
        self.assertEqual(document["status"], "skipped")
        self.assertFalse(document["ok"])
        self.assertIn("Docker is unavailable", document["reason"])

    def test_missing_image_is_a_skip_not_a_pass(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            docker = Path(directory) / "docker"
            docker.write_text(
                "#!/bin/sh\n"
                'if [ "$1" = "version" ]; then echo 20.10.0; exit 0; fi\n'
                'echo "Error: No such image" >&2\nexit 1\n',
                encoding="utf-8",
            )
            docker.chmod(0o755)
            completed = subprocess.run(
                [
                    sys.executable,
                    str(DRILL),
                    "--runtime",
                    "image",
                    "--docker",
                    str(docker),
                    "--image",
                    "missing-control-plane:test",
                ],
                text=True,
                capture_output=True,
                timeout=30,
                cwd=REPO_ROOT,
            )
        self.assertEqual(completed.returncode, 2, completed.stderr)
        document = json.loads(completed.stdout)
        self.assertEqual(document["status"], "skipped")
        self.assertFalse(document["ok"])
        self.assertIn("is unavailable", document["reason"])


@unittest.skipUnless(
    os.environ.get("CONTROL_PLANE_DRILL_IMAGE"),
    "set CONTROL_PLANE_DRILL_IMAGE to a local image to exercise image mode",
)
class ImageDrillTests(unittest.TestCase):
    def test_image_drill_passes_with_a_local_image(self) -> None:
        image = os.environ["CONTROL_PLANE_DRILL_IMAGE"]
        completed = subprocess.run(
            [
                sys.executable,
                str(DRILL),
                "--runtime",
                "image",
                "--image",
                image,
                "--timeout",
                "60",
            ],
            text=True,
            capture_output=True,
            timeout=240,
            cwd=REPO_ROOT,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
        document = json.loads(completed.stdout)
        self.assertTrue(document["ok"])
        self.assertEqual(document["status"], "passed")
        self.assertEqual(document["runtime"], "image")
        ids = {check["id"] for check in document["checks"]}
        self.assertIn("service.full.ui-login-start", ids)
        self.assertIn("rollback.old-runtime", ids)
        self.assertFalse([check for check in document["checks"] if not check["ok"]])


@unittest.skipUnless(
    local_runtime_available(),
    "local drill needs the control-plane server extra (fastapi/uvicorn)",
)
class LocalDrillTests(unittest.TestCase):
    def test_local_drill_passes_upgrade_rollback_and_fail_closed(self) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                str(DRILL),
                "--runtime",
                "local",
                "--python",
                sys.executable,
                "--timeout",
                "30",
            ],
            text=True,
            capture_output=True,
            timeout=150,
            cwd=REPO_ROOT,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
        document = json.loads(completed.stdout)
        self.assertTrue(document["ok"])
        self.assertEqual(document["status"], "passed")
        self.assertEqual(document["runtime"], "local")
        self.assertTrue(document["limitations"])
        ids = {check["id"] for check in document["checks"]}
        for expected in (
            "install.server-check",
            "install.fresh-store",
            "install.schema",
            "store.v1-fixture",
            "backup.v1",
            "upgrade.migrate",
            "upgrade.schema",
            "upgrade.data-preserved",
            "service.full.ui-login",
            "service.full.ui-login-start",
            "service.full.ui-callback-fails-closed",
            "fail-closed.old-runtime-v2",
            "fail-closed.newer-schema",
            "rollback.restore",
            "rollback.old-runtime",
        ):
            self.assertIn(expected, ids)
        self.assertFalse([check for check in document["checks"] if not check["ok"]])


if __name__ == "__main__":
    unittest.main()
