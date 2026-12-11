from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(repo_root() / "scripts"))

from inspect_artifact import inspect


def evidence() -> dict:
    return {
        "schema": "change-harness/evidence-bundle/v0.1",
        "repo": "x/y",
        "ci_oidc": {"token": "header.payload.signature"},
    }


class InspectTests(unittest.TestCase):
    def _zip(self, entries):
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "artifact.zip"
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in entries:
                archive.writestr(name, data)
        return tmp, path

    def test_valid(self) -> None:
        tmp, path = self._zip([("evidence-raw.json", json.dumps(evidence()))])
        verifier = Path(tmp.name) / "verifier.js"
        verifier.write_text(
            "console.log(JSON.stringify({iss:'https://token.actions.githubusercontent.com',"
            "sub:'repo:x/y',repository_id:'1',run_id:'1',run_attempt:'1',"
            "workflow_ref:'x/y/.github/workflows/evidence.yml@refs/pull/1/merge',"
            "ref:'refs/pull/1/merge',sha:'a'.repeat(40),repository:'x/y',event_name:'pull_request'}))",
            encoding="utf-8",
        )
        try:
            result = inspect(
                path,
                verifier,
                "x/y",
                "refs/pull/1/merge",
                "1",
                caller_workflow="caller.yml",
                reusable_repo="x/y",
                reusable_workflow="reusable.yml",
                reusable_sha="a" * 40,
            )
            self.assertEqual(result["repo"], "x/y")
            self.assertTrue(result["ci_oidc"]["verified"])
            self.assertNotIn("token", result["ci_oidc"])
        finally:
            tmp.cleanup()

    def test_missing_token_is_rejected(self) -> None:
        tmp, path = self._zip([("evidence-raw.json", json.dumps({"schema": "change-harness/evidence-bundle/v0.1", "repo": "x/y"}))])
        try:
            with self.assertRaises(SystemExit):
                inspect(path)
        finally:
            tmp.cleanup()

    def test_traversal(self) -> None:
        tmp, path = self._zip([("../evidence-raw.json", "{}")])
        try:
            with self.assertRaises(SystemExit):
                inspect(path)
        finally:
            tmp.cleanup()

    def test_symlink(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "artifact.zip"
        try:
            with zipfile.ZipFile(path, "w") as archive:
                info = zipfile.ZipInfo("evidence-raw.json")
                info.external_attr = (0o120777 << 16)
                archive.writestr(info, "{}")
            with self.assertRaises(SystemExit):
                inspect(path)
        finally:
            tmp.cleanup()

    def test_bad_schema(self) -> None:
        tmp, path = self._zip([("evidence-raw.json", "{}")])
        try:
            with self.assertRaises(SystemExit):
                inspect(path)
        finally:
            tmp.cleanup()

    def test_missing_identity_context_is_rejected(self) -> None:
        tmp, path = self._zip([("evidence-raw.json", json.dumps(evidence()))])
        verifier = Path(tmp.name) / "verifier.js"
        verifier.write_text("console.log('{}')", encoding="utf-8")
        try:
            with self.assertRaises(SystemExit):
                inspect(path, verifier, "x/y", "refs/pull/1/merge", "1")
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
