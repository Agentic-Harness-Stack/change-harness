"""Shared reviewer-attestation artifact collector contracts."""

from __future__ import annotations

import importlib.util
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

SCRIPT = repo_root() / "scripts" / "ops" / "collect_reviewer_attestations.py"


def _load():
    spec = importlib.util.spec_from_file_location("collect_reviewer_attestations", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


COLLECTOR = _load()
HEAD = "a" * 40
REPO = "acme/demo"


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class FakeClient:
    def __init__(self, runs, artifacts=None, zips=None):
        self.runs = list(runs)
        self.artifacts = dict(artifacts or {})
        self.zips = dict(zips or {})
        self.downloads = []

    def list_workflow_runs(self, workflow, head_sha):
        return list(self.runs)

    def list_artifacts(self, run_id):
        return list(self.artifacts.get(run_id, []))

    def download_artifact_zip(self, artifact_id, dest_dir):
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(self.zips[artifact_id])) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                target = dest_dir / info.filename
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(info))
        self.downloads.append(artifact_id)


def _run(run_id=101, **overrides):
    run = {
        "id": run_id,
        "head_sha": HEAD,
        "conclusion": "success",
        "event": "pull_request",
        "path": ".github/workflows/reviewer-evidence.yml",
        "name": "reviewer-evidence",
        "created_at": "2026-12-22T10:00:00Z",
        "repository": {"full_name": REPO},
        "head_repository": {"full_name": REPO},
    }
    run.update(overrides)
    return run


ATTESTATION = {
    "schema": "change-harness/attestation/v0.1",
    "agent_id": "agent:primary_reviewer",
    "head_sha": HEAD,
}
FINDINGS = {"verdict": "APPROVE", "findings": [{"severity": "info", "message": "ok"}]}


class SelectRunTests(unittest.TestCase):
    def test_selects_newest_successful_run_for_exact_repo_and_head(self):
        runs = [
            _run(10, created_at="2026-12-22T09:00:00Z"),
            _run(12, created_at="2026-12-22T11:00:00Z"),
            _run(13, conclusion="failure", created_at="2026-12-22T12:00:00Z"),
            _run(14, head_sha="b" * 40),
            _run(15, event="push"),
            _run(16, repository={"full_name": "other/repo"}),
            _run(17, path=".github/workflows/other.yml"),
        ]
        selected = COLLECTOR.select_latest_run(runs, head_sha=HEAD, repo=REPO)
        self.assertIsNotNone(selected)
        self.assertEqual(selected["id"], 13)

    def test_rejects_non_sha_head(self):
        with self.assertRaises(COLLECTOR.CollectorError):
            COLLECTOR.select_latest_run([_run()], head_sha="main", repo=REPO)


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def _collect(self, client, **overrides):
        kwargs = dict(
            repo=REPO,
            head_sha=HEAD,
            out_dir=self.base / "artifacts",
            attestations_out=self.base / "attestations.json",
            findings_out=self.base / "findings.json",
            allow_missing=False,
        )
        kwargs.update(overrides)
        return COLLECTOR.collect_attestations(client, **kwargs)

    def _success_client(self, zips=None, artifacts=None):
        zips = zips or {
            1: _zip_bytes({"attestation.json": json.dumps(ATTESTATION).encode(), "findings.json": json.dumps(FINDINGS).encode()}),
            2: _zip_bytes({"attestation.json": json.dumps({**ATTESTATION, "agent_id": "agent:adversarial_reviewer"}).encode()}),
        }
        artifacts = artifacts or {
            101: [
                {"id": 1, "name": "reviewer-evidence-primary_reviewer", "expired": False},
                {"id": 2, "name": "reviewer-evidence-adversarial_reviewer", "expired": False},
            ]
        }
        return FakeClient([_run(101)], artifacts=artifacts, zips=zips)

    def test_downloads_and_combines_attestations_and_findings(self):
        client = self._success_client()
        result = self._collect(client)
        self.assertTrue(result["ok"])
        self.assertEqual(result["run_id"], 101)
        self.assertEqual(result["attestations"], 2)
        self.assertEqual(result["findings"], 1)
        attestations = json.loads((self.base / "attestations.json").read_text())
        self.assertEqual(sorted(item["agent_id"] for item in attestations), [
            "agent:adversarial_reviewer",
            "agent:primary_reviewer",
        ])
        findings = json.loads((self.base / "findings.json").read_text())
        self.assertEqual(findings[0]["seat"], "primary_reviewer")

    def test_latest_failed_run_fails_closed_and_allow_missing_preserves_legacy(self):
        client = FakeClient([_run(102, conclusion="failure")])
        with self.assertRaises(COLLECTOR.CollectorError) as raised:
            self._collect(client)
        self.assertIn("concluded 'failure'", str(raised.exception))
        result = self._collect(client, allow_missing=True)
        self.assertFalse(result["ok"])
        self.assertFalse((self.base / "attestations.json").exists())

    def test_no_successful_run_fails_closed(self):
        client = FakeClient([])
        with self.assertRaises(COLLECTOR.CollectorError) as raised:
            self._collect(client)
        self.assertIn("no successful reviewer-evidence.yml run", str(raised.exception))
        result = self._collect(client, allow_missing=True)
        self.assertFalse(result["ok"])

    def test_missing_or_expired_artifact_fails_closed(self):
        client = self._success_client(
            artifacts={101: [{"id": 1, "name": "other-artifact", "expired": False}]}
        )
        with self.assertRaises(COLLECTOR.CollectorError) as raised:
            self._collect(client)
        self.assertIn("no reviewer-evidence-* artifacts", str(raised.exception))

        client = self._success_client(
            artifacts={101: [{"id": 1, "name": "reviewer-evidence-primary_reviewer", "expired": True}]}
        )
        with self.assertRaises(COLLECTOR.CollectorError) as raised:
            self._collect(client)
        self.assertIn("is expired", str(raised.exception))

    def test_malformed_or_wrong_shape_artifact_fails_closed(self):
        client = self._success_client(
            zips={1: _zip_bytes({"attestation.json": b"{not json"})},
            artifacts={101: [{"id": 1, "name": "reviewer-evidence-primary_reviewer", "expired": False}]},
        )
        with self.assertRaises(COLLECTOR.CollectorError) as raised:
            self._collect(client)
        self.assertIn("not valid JSON", str(raised.exception))

        client = self._success_client(
            zips={1: _zip_bytes({"attestation.json": b'{"unexpected": true}'})},
            artifacts={101: [{"id": 1, "name": "reviewer-evidence-primary_reviewer", "expired": False}]},
        )
        with self.assertRaises(COLLECTOR.CollectorError) as raised:
            self._collect(client)
        self.assertIn("unsupported shape", str(raised.exception))

    def test_no_attestations_is_rejected_unless_allow_missing(self):
        client = self._success_client(
            zips={1: _zip_bytes({"findings.json": json.dumps(FINDINGS).encode()})},
            artifacts={101: [{"id": 1, "name": "reviewer-evidence-primary_reviewer", "expired": False}]},
        )
        with self.assertRaises(COLLECTOR.CollectorError) as raised:
            self._collect(client)
        self.assertIn("produced no attestations", str(raised.exception))

    def test_wait_loop_waits_for_success(self):
        class WaitingClient(FakeClient):
            def __init__(self):
                super().__init__([_run(101, conclusion=None)])
                self.calls = 0
                self.downloads = []
                self.artifacts = self.artifacts if hasattr(self, "artifacts") else {}
                self.zips = {}

            def list_workflow_runs(self, workflow, head_sha):
                self.calls += 1
                if self.calls >= 2:
                    return [_run(101, conclusion="success")]
                return [_run(101, conclusion=None)]

        client = WaitingClient()
        client.artifacts = {101: [{"id": 1, "name": "reviewer-evidence-primary_reviewer", "expired": False}]}
        client.zips = {1: _zip_bytes({"attestation.json": json.dumps(ATTESTATION).encode()})}
        sleeps = []
        result = self._collect(client, wait_attempts=2, wait_seconds=3, sleep_fn=sleeps.append)
        self.assertTrue(result["ok"])
        self.assertEqual(client.calls, 2)
        self.assertEqual(sleeps, [3])


if __name__ == "__main__":
    unittest.main()


class ArtifactAcceptHeaderTests(unittest.TestCase):
    def test_artifact_download_uses_api_json_accept(self) -> None:
        import io
        import unittest.mock as mock
        from scripts.ops import collect_reviewer_attestations as mod

        client = mod.GitHubActionsClient(repo="owner/repo", token="token")
        captured = {}

        class Response(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        zip_bytes = None
        import zipfile
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("attestation.json", "{}")
        zip_bytes = buf.getvalue()

        def fake_urlopen(request, timeout=60):
            captured["accept"] = request.get_header("Accept")
            return Response(zip_bytes)

        with mock.patch.object(mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                client.download_artifact_zip(123, Path(tmp))
        self.assertEqual(captured["accept"], "application/vnd.github+json")


if __name__ == "__main__":
    unittest.main()
