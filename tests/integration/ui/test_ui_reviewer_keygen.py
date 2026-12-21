"""Contract tests for local per-seat reviewer key generation."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import http.client
import io
import json
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from change_harness.hosts.identity import MemorySecretStore, SecretReference
from change_harness.local_ui import reviewer_keys as reviewer_keys_module
from change_harness.local_ui import server as ui_server
from change_harness.local_ui.api import _reviewer_public_key_bytes
from change_harness.review import reviewer_onboarding

ROOT = Path(__file__).resolve().parents[3]
TOKEN = "ui-reviewer-keygen-token"
REPO_SLUG = "acme/keygen"
CONFIG = (
    "schema: change-harness/consumer/v0.1\n"
    "repo: {repo}\n"
    "mode: shadow\n"
    "layout: lightweight\n"
    "autonomy: R0\n"
    "profile: profiles/change-harness.json\n"
)
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "keygen",
    "phases": {
        "static": {"command": "true", "timeout": 30},
        "tests": {"command": "true", "timeout": 30},
    },
    "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
    "risks": {"R0": ["static"], "R1": ["static", "tests"]},
    "capability": {},
    "autonomy_ceiling": "R0",
}


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def public_key(seed: int) -> str:
    der = b"\x30" + bytes([((seed + index) % 251) + 1 for index in range(63)])
    return (
        "-----BEGIN PUBLIC KEY-----\n"
        + base64.b64encode(der).decode("ascii")
        + "\n-----END PUBLIC KEY-----\n"
    )


def private_key(marker: str) -> str:
    return (
        "-----BEGIN PRIVATE KEY-----\n"
        f"{marker}\n"
        "-----END PRIVATE KEY-----\n"
    )


def key_id(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def seat(name: str, agent: str, tag: str) -> dict[str, str]:
    return {
        "seat": name,
        "owner": "acme",
        "agent": agent,
        "principal": f"agent:{agent}",
        "vendor": f"vendor-{tag}",
        "model_family": f"model-{tag}",
        "framework": f"framework-{tag}",
        "context": f"context-{tag}",
        "execution": "command",
        "signing": "runtime",
    }


def dual_plan() -> dict:
    return {
        "schema": "change-harness/reviewer-plan/v0.1",
        "assurance": "dual",
        "reviewer_count": 2,
        "seats": [
            seat("primary_reviewer", "local-agent-primary", "local-agent"),
            seat("adversarial_reviewer", "vendor-agent-adversarial", "vendor-managed"),
        ],
    }


class RecordingSecretStore(MemorySecretStore):
    def __init__(self) -> None:
        super().__init__()
        self.stored: list[tuple[SecretReference, str]] = []

    def store(self, reference: SecretReference, material: str) -> None:
        self.stored.append((reference, material))
        super().store(reference, material)


class QueueKeygen:
    def __init__(self, *pairs: reviewer_keys_module.ReviewerKeyPair) -> None:
        self.pairs = list(pairs)
        self.calls = 0

    def __call__(self) -> reviewer_keys_module.ReviewerKeyPair:
        if self.calls >= len(self.pairs):
            raise AssertionError("unexpected extra keygen call")
        pair = self.pairs[self.calls]
        self.calls += 1
        return pair


class ReviewerKeygenServerBase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / "repo"
        write(self.root / "change-harness.yaml", CONFIG.format(repo=REPO_SLUG))
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(PROFILE, indent=2, sort_keys=True) + "\n",
        )
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(
            ["git", "config", "user.email", "ui@example.com"], cwd=self.root, check=True
        )
        subprocess.run(
            ["git", "config", "user.name", "UI Test"], cwd=self.root, check=True
        )
        subprocess.run(["git", "add", "."], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=self.root, check=True)
        self.state_dir = base / "state"
        self.state_dir.mkdir()
        self.secret_store = RecordingSecretStore()
        self.keygen = QueueKeygen()
        self.server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=self.state_dir / "workspace.json",
            identity_state_dir=self.state_dir,
            reviewer_keygen=self.keygen,
            reviewer_secret_store=self.secret_store,
        )
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.port = self.server.server_address[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        entry = self.server.workspace.active()
        assert entry is not None
        self.repo_id = entry.repo_id

    def _stop(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=3)

    def request(
        self, path: str, payload: dict | None = None
    ) -> tuple[int, dict, str]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Authorization": f"Bearer {TOKEN}"}
        if payload is None:
            connection.request("GET", path, headers=headers)
        else:
            headers.update(
                {
                    "Content-Type": "application/json",
                    "Origin": self.origin,
                }
            )
            connection.request(
                "POST",
                path,
                body=json.dumps(payload).encode("utf-8"),
                headers=headers,
            )
        response = connection.getresponse()
        body = response.read()
        connection.close()
        return response.status, json.loads(body), ""

    def keygen_request(self, seat_name: str, **extra: object) -> tuple[int, dict]:
        payload: dict[str, object] = {"seat": seat_name}
        payload.update(extra)
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            status, document, _ = self.request(
                f"/api/v1/repos/{self.repo_id}/actions/reviewer-keygen",
                payload,
            )
        self.last_log = log.getvalue()
        return status, document

    def snapshot(self) -> dict[str, bytes]:
        return {
            path.relative_to(self.root).as_posix(): path.read_bytes()
            for path in sorted(self.root.rglob("*"))
            if path.is_file() and ".git" not in path.parts and not path.is_symlink()
        }

    def reviewers_request(
        self, payload: dict
    ) -> tuple[int, dict]:
        status, document, _ = self.request(
            f"/api/v1/repos/{self.repo_id}/actions/reviewers", payload
        )
        return status, document


class ReviewerKeygenApiTests(ReviewerKeygenServerBase):
    def test_generate_returns_only_public_metadata_and_stores_private_key(self) -> None:
        pub_a = public_key(1)
        priv_a = private_key("PRIVATE-MARKER-PRIMARY")
        pub_b = public_key(2)
        priv_b = private_key("PRIVATE-MARKER-ADVERSARIAL")
        self.keygen.pairs = [
            reviewer_keys_module.ReviewerKeyPair(public_key=pub_a, private_key=priv_a),
            reviewer_keys_module.ReviewerKeyPair(public_key=pub_b, private_key=priv_b),
        ]
        before = self.snapshot()

        status, document = self.keygen_request("primary_reviewer")
        self.assertEqual(status, 200, document)
        self.assertEqual(set(document), {"public_key", "key_id", "status"})
        self.assertEqual(document["public_key"], pub_a)
        self.assertEqual(document["key_id"], key_id(pub_a))
        self.assertEqual(document["status"], "generated")
        serialized = json.dumps(document)
        self.assertNotIn("PRIVATE-MARKER-PRIMARY", serialized)
        self.assertNotIn("PRIVATE KEY", serialized)
        self.assertNotIn("PRIVATE-MARKER-PRIMARY", self.last_log)
        self.assertNotIn("PRIVATE KEY", self.last_log)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(len(self.secret_store.stored), 1)
        reference, material = self.secret_store.stored[0]
        self.assertEqual(reference.backend, "local")
        self.assertIn(self.repo_id, reference.name)
        self.assertIn("primary_reviewer", reference.name)
        self.assertEqual(material, priv_a)
        self.assertEqual(self.secret_store.read(reference), priv_a)
        metadata = (self.state_dir / "reviewer-keys.json").read_text(encoding="utf-8")
        self.assertNotIn("PRIVATE-MARKER-PRIMARY", metadata)
        self.assertNotIn("PRIVATE KEY", metadata)
        self.assertIn(key_id(pub_a), metadata)

        status, second = self.keygen_request("adversarial_reviewer")
        self.assertEqual(status, 200, second)
        self.assertEqual(second["public_key"], pub_b)
        self.assertEqual(second["key_id"], key_id(pub_b))
        self.assertNotEqual(second["key_id"], document["key_id"])
        self.assertEqual(second["status"], "generated")
        self.assertNotIn("PRIVATE-MARKER-ADVERSARIAL", json.dumps(second))
        self.assertNotIn("PRIVATE-MARKER-ADVERSARIAL", self.last_log)
        self.assertEqual(len(self.secret_store.stored), 2)
        self.assertNotEqual(
            self.secret_store.stored[0][0], self.secret_store.stored[1][0]
        )
        self.assertEqual(self.snapshot(), before)

    def test_duplicate_key_material_is_rejected_across_seats(self) -> None:
        shared_pub = public_key(3)
        self.keygen.pairs = [
            reviewer_keys_module.ReviewerKeyPair(
                public_key=shared_pub,
                private_key=private_key("PRIVATE-MARKER-ONE"),
            ),
            reviewer_keys_module.ReviewerKeyPair(
                public_key=shared_pub,
                private_key=private_key("PRIVATE-MARKER-TWO"),
            ),
        ]
        before = self.snapshot()
        status, first = self.keygen_request("primary_reviewer")
        self.assertEqual(status, 200, first)
        status, error = self.keygen_request("adversarial_reviewer")
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.key_duplicate")
        self.assertIn("重复", error["error"]["message"])
        self.assertNotIn("PRIVATE-MARKER", json.dumps(error))
        self.assertEqual(len(self.secret_store.stored), 1)
        self.assertEqual(self.snapshot(), before)

    def test_existing_local_key_requires_explicit_replace_and_rotates_secret(self) -> None:
        pub_a = public_key(4)
        priv_a = private_key("PRIVATE-MARKER-OLD")
        pub_b = public_key(5)
        priv_b = private_key("PRIVATE-MARKER-NEW")
        self.keygen.pairs = [
            reviewer_keys_module.ReviewerKeyPair(public_key=pub_a, private_key=priv_a),
            reviewer_keys_module.ReviewerKeyPair(public_key=pub_b, private_key=priv_b),
        ]
        before = self.snapshot()
        status, first = self.keygen_request("primary_reviewer")
        self.assertEqual(status, 200, first)

        status, error = self.keygen_request("primary_reviewer")
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.key_exists")
        self.assertIn("replace", error["error"]["message"])
        self.assertNotIn("PRIVATE-MARKER", json.dumps(error))
        self.assertEqual(self.keygen.calls, 1)
        self.assertEqual(len(self.secret_store.stored), 1)
        self.assertEqual(self.snapshot(), before)

        status, error = self.keygen_request("primary_reviewer", replace=False)
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.key_exists")

        status, replaced = self.keygen_request("primary_reviewer", replace=True)
        self.assertEqual(status, 200, replaced)
        self.assertEqual(set(replaced), {"public_key", "key_id", "status"})
        self.assertEqual(replaced["public_key"], pub_b)
        self.assertEqual(replaced["key_id"], key_id(pub_b))
        self.assertEqual(replaced["status"], "replaced")
        self.assertNotIn("PRIVATE-MARKER-NEW", json.dumps(replaced))
        reference = self.secret_store.stored[0][0]
        self.assertEqual(self.secret_store.read(reference), priv_b)
        metadata = (self.state_dir / "reviewer-keys.json").read_text(encoding="utf-8")
        self.assertIn(key_id(pub_b), metadata)
        self.assertNotIn("PRIVATE-MARKER", metadata)
        self.assertEqual(self.snapshot(), before)

        self.keygen.pairs.append(
            reviewer_keys_module.ReviewerKeyPair(
                public_key=pub_b,
                private_key=private_key("PRIVATE-MARKER-DUP"),
            )
        )
        status, error = self.keygen_request("primary_reviewer", replace=True)
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.key_duplicate")
        self.assertEqual(self.secret_store.read(reference), priv_b)

    def test_custom_plan_seat_roles_are_supported_provider_agnostically(self) -> None:
        plan = dual_plan()
        plan["seats"][0]["seat"] = "reviewer_alpha"
        plan["seats"][1]["seat"] = "reviewer_beta"
        plan["seats"][0]["agent"] = "local-agent-alpha"
        plan["seats"][0]["principal"] = "agent:local-agent-alpha"
        plan["seats"][1]["agent"] = "vendor-agent-beta"
        plan["seats"][1]["principal"] = "agent:vendor-agent-beta"
        status, preview = self.reviewers_request(
            {"preview": True, "force": False, "plan": plan, "public_keys": []}
        )
        self.assertEqual(status, 200, preview)
        status, written = self.reviewers_request(
            {
                "preview": False,
                "force": False,
                "plan": plan,
                "public_keys": [],
                "preview_token": preview["preview_token"],
            }
        )
        self.assertEqual(status, 200, written)
        before = self.snapshot()
        pub = public_key(13)
        self.keygen.pairs = [
            reviewer_keys_module.ReviewerKeyPair(
                public_key=pub,
                private_key=private_key("PRIVATE-MARKER-CUSTOM-SEAT"),
            )
        ]
        status, document = self.keygen_request("reviewer_alpha")
        self.assertEqual(status, 200, document)
        self.assertEqual(document["public_key"], pub)
        self.assertEqual(document["key_id"], key_id(pub))
        self.assertEqual(document["status"], "generated")
        self.assertNotIn("PRIVATE-MARKER-CUSTOM-SEAT", json.dumps(document))
        self.assertEqual(self.snapshot(), before)
        status, error = self.keygen_request("primary_reviewer")
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.invalid")

    def test_existing_published_public_key_requires_explicit_replace(self) -> None:
        pub_a = public_key(6)
        pub_b = public_key(7)
        pub_c = public_key(8)
        plan = dual_plan()
        status, preview = self.reviewers_request(
            {
                "preview": True,
                "force": False,
                "plan": plan,
                "public_keys": [
                    {"seat": "primary_reviewer", "public_key": pub_a},
                    {"seat": "adversarial_reviewer", "public_key": pub_b},
                ],
            }
        )
        self.assertEqual(status, 200, preview)
        status, written = self.reviewers_request(
            {
                "preview": False,
                "force": False,
                "plan": plan,
                "public_keys": [
                    {"seat": "primary_reviewer", "public_key": pub_a},
                    {"seat": "adversarial_reviewer", "public_key": pub_b},
                ],
                "preview_token": preview["preview_token"],
            }
        )
        self.assertEqual(status, 200, written)
        before = self.snapshot()
        self.keygen.pairs = [
            reviewer_keys_module.ReviewerKeyPair(
                public_key=pub_c,
                private_key=private_key("PRIVATE-MARKER-ROTATE"),
            )
        ]
        status, error = self.keygen_request("primary_reviewer")
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.key_exists")
        self.assertEqual(len(self.secret_store.stored), 0)
        self.assertEqual(self.snapshot(), before)

        status, replaced = self.keygen_request("primary_reviewer", replace=True)
        self.assertEqual(status, 200, replaced)
        self.assertEqual(replaced["status"], "replaced")
        self.assertEqual(replaced["public_key"], pub_c)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_or_unavailable_dependency_fails_closed(self) -> None:
        before = self.snapshot()

        def unavailable() -> reviewer_keys_module.ReviewerKeyPair:
            raise reviewer_keys_module.ReviewerKeyError(
                "ui.reviewer.keygen_unavailable",
                "无法生成本机 reviewer 密钥：未找到 OpenSSL 可执行文件（需要 OpenSSL 生成 ECDSA P-256 密钥）。",
            )

        self.keygen = unavailable  # type: ignore[assignment]
        self.server.reviewer_keys._keygen = unavailable
        status, error = self.keygen_request("primary_reviewer")
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.keygen_unavailable")
        self.assertIn("无法生成本机 reviewer 密钥", error["error"]["message"])
        self.assertIn("OpenSSL", error["error"]["message"])
        self.assertNotIn("PRIVATE KEY", json.dumps(error))
        self.assertEqual(len(self.secret_store.stored), 0)
        self.assertEqual(self.snapshot(), before)

        def invalid_pair() -> reviewer_keys_module.ReviewerKeyPair:
            return reviewer_keys_module.ReviewerKeyPair(
                public_key="not-a-public-key",
                private_key=private_key("PRIVATE-MARKER-INVALID"),
            )

        self.server.reviewer_keys._keygen = invalid_pair
        status, error = self.keygen_request("primary_reviewer")
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.keygen_failed")
        self.assertIn("无法生成本机 reviewer 密钥", error["error"]["message"])
        self.assertNotIn("PRIVATE-MARKER-INVALID", json.dumps(error))
        self.assertEqual(len(self.secret_store.stored), 0)
        self.assertEqual(self.snapshot(), before)

        def public_with_private_marker() -> reviewer_keys_module.ReviewerKeyPair:
            return reviewer_keys_module.ReviewerKeyPair(
                public_key=(
                    "-----BEGIN PUBLIC KEY-----\n"
                    "PRIVATE KEY\n"
                    "-----END PUBLIC KEY-----\n"
                ),
                private_key=private_key("PRIVATE-MARKER-BAD"),
            )

        self.server.reviewer_keys._keygen = public_with_private_marker
        status, error = self.keygen_request("primary_reviewer")
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.keygen_failed")
        self.assertNotIn("PRIVATE-MARKER-BAD", json.dumps(error))
        self.assertEqual(len(self.secret_store.stored), 0)
        self.assertEqual(self.snapshot(), before)

    def test_private_fields_and_bad_requests_are_rejected_without_writes(self) -> None:
        before = self.snapshot()
        marker = "PRIVATE-MARKER-INPUT"
        status, error = self.keygen_request(
            "primary_reviewer", private_key=private_key(marker)
        )
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.secret_material")
        self.assertNotIn(marker, json.dumps(error))
        self.assertNotIn(marker, self.last_log)
        self.assertEqual(len(self.secret_store.stored), 0)
        self.assertEqual(self.snapshot(), before)

        status, error = self.keygen_request("primary_reviewer", unexpected=True)
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.invalid")

        status, error = self.keygen_request("primary_reviewer", replace="yes")
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.invalid_replace")

        status, error = self.keygen_request("not_a_seat")
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.invalid")

        status, error = self.keygen_request("author")
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.invalid")
        self.assertEqual(self.keygen.calls, 0)
        self.assertEqual(len(self.secret_store.stored), 0)
        self.assertEqual(self.snapshot(), before)

    def test_generated_key_fills_preview_confirm_without_private_key_or_preview_writes(
        self,
    ) -> None:
        pub_a = public_key(9)
        pub_b = public_key(10)
        self.keygen.pairs = [
            reviewer_keys_module.ReviewerKeyPair(
                public_key=pub_a,
                private_key=private_key("PRIVATE-MARKER-KILO"),
            ),
            reviewer_keys_module.ReviewerKeyPair(
                public_key=pub_b,
                private_key=private_key("PRIVATE-MARKER-WORKBUDDY"),
            ),
        ]
        before = self.snapshot()
        status, first = self.keygen_request("primary_reviewer")
        self.assertEqual(status, 200, first)
        status, second = self.keygen_request("adversarial_reviewer")
        self.assertEqual(status, 200, second)
        public_keys = [
            {"seat": "primary_reviewer", "public_key": first["public_key"]},
            {"seat": "adversarial_reviewer", "public_key": second["public_key"]},
        ]
        plan = dual_plan()
        preview_payload = {
            "preview": True,
            "force": False,
            "plan": plan,
            "public_keys": public_keys,
        }
        status, preview = self.reviewers_request(preview_payload)
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview["missing_public_keys"], [])
        self.assertEqual(
            [item["key_id"] for item in preview["public_keys"]],
            [first["key_id"], second["key_id"]],
        )
        self.assertNotIn("PRIVATE-MARKER", json.dumps(preview))
        self.assertNotIn("PRIVATE KEY", json.dumps(preview))
        self.assertEqual(self.snapshot(), before)

        status, written = self.reviewers_request(
            {
                **preview_payload,
                "preview": False,
                "preview_token": preview["preview_token"],
            }
        )
        self.assertEqual(status, 200, written)
        self.assertEqual(written["status"]["overall_state"], "test_pending")
        self.assertNotIn("PRIVATE-MARKER", json.dumps(written))
        self.assertNotIn("PRIVATE KEY", json.dumps(written))
        self.assertEqual(
            (self.root / "root" / "reviewer-pubkeys" / "local-agent-primary.pub").read_text(
                encoding="utf-8"
            ),
            pub_a,
        )
        self.assertEqual(
            (self.root / "root" / "reviewer-pubkeys" / "vendor-agent-adversarial.pub").read_text(
                encoding="utf-8"
            ),
            pub_b,
        )
        for path in self.root.rglob("*"):
            if path.is_file() and ".git" not in path.parts:
                self.assertNotIn(
                    "PRIVATE-MARKER", path.read_text(encoding="utf-8", errors="ignore")
                )
        metadata = (self.state_dir / "reviewer-keys.json").read_text(encoding="utf-8")
        self.assertNotIn("PRIVATE-MARKER", metadata)
        status, error = self.keygen_request("primary_reviewer")
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.reviewer.key_exists")

    def test_local_secret_store_permissions_and_metadata_file_are_restrictive(self) -> None:
        base = Path(self.tmp.name)
        repo = base / "repo-local-store"
        write(repo / "change-harness.yaml", CONFIG.format(repo=REPO_SLUG))
        write(
            repo / "profiles" / "change-harness.json",
            json.dumps(PROFILE, indent=2, sort_keys=True) + "\n",
        )
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(
            ["git", "config", "user.email", "ui@example.com"], cwd=repo, check=True
        )
        subprocess.run(
            ["git", "config", "user.name", "UI Test"], cwd=repo, check=True
        )
        subprocess.run(["git", "add", "."], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, check=True)
        state = base / "state-local"
        state.mkdir()
        pub = public_key(11)
        priv = private_key("PRIVATE-MARKER-LOCAL-STORE")
        server = ui_server.create_server(
            repo,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=state / "workspace.json",
            identity_state_dir=state,
            reviewer_keygen=QueueKeygen(
                reviewer_keys_module.ReviewerKeyPair(public_key=pub, private_key=priv)
            ),
        )
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), thread.join(timeout=3)))
        port = server.server_address[1]
        entry = server.workspace.active()
        assert entry is not None
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request(
            "POST",
            f"/api/v1/repos/{entry.repo_id}/actions/reviewer-keygen",
            body=json.dumps({"seat": "primary_reviewer"}).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {TOKEN}",
                "Content-Type": "application/json",
                "Origin": f"http://127.0.0.1:{port}",
            },
        )
        response = conn.getresponse()
        body = json.loads(response.read())
        conn.close()
        self.assertEqual(response.status, 200, body)
        self.assertEqual(set(body), {"public_key", "key_id", "status"})
        self.assertNotIn("PRIVATE-MARKER-LOCAL-STORE", json.dumps(body))
        secret_files = list((state / "secrets").glob("*.secret"))
        self.assertEqual(len(secret_files), 1)
        self.assertIn(
            "PRIVATE-MARKER-LOCAL-STORE",
            secret_files[0].read_text(encoding="utf-8"),
        )
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(secret_files[0].stat().st_mode), 0o600)
            self.assertEqual(
                stat.S_IMODE((state / "secrets").stat().st_mode), 0o700
            )
            self.assertEqual(
                stat.S_IMODE((state / "reviewer-keys.json").stat().st_mode), 0o600
            )
        metadata = (state / "reviewer-keys.json").read_text(encoding="utf-8")
        self.assertNotIn("PRIVATE-MARKER", metadata)
        for path in repo.rglob("*"):
            if path.is_file() and ".git" not in path.parts:
                self.assertNotIn(
                    "PRIVATE-MARKER",
                    path.read_text(encoding="utf-8", errors="ignore"),
                )


class ReviewerKeygenUnitTests(unittest.TestCase):
    def test_reviewer_key_pair_repr_hides_private_key(self) -> None:
        pair = reviewer_keys_module.ReviewerKeyPair(
            public_key=public_key(12),
            private_key=private_key("PRIVATE-MARKER-REPR"),
        )
        self.assertNotIn("PRIVATE-MARKER-REPR", repr(pair))
        self.assertNotIn("PRIVATE KEY", repr(pair))

    @unittest.skipUnless(shutil.which("openssl"), "openssl is required")
    def test_internal_keygen_generates_unique_cosign_compatible_public_keys(self) -> None:
        first = reviewer_keys_module.generate_ecdsa_p256_keypair()
        second = reviewer_keys_module.generate_ecdsa_p256_keypair()
        self.assertNotEqual(first.public_key, second.public_key)
        self.assertNotIn(first.private_key, repr(first))
        self.assertTrue(first.public_key.startswith("-----BEGIN PUBLIC KEY-----\n"))
        self.assertTrue(first.public_key.strip().endswith("-----END PUBLIC KEY-----"))
        self.assertIn("PRIVATE KEY", first.private_key)
        raw, identifier = _reviewer_public_key_bytes(first.public_key, "generated")
        self.assertEqual(identifier, key_id(first.public_key))
        self.assertEqual(
            reviewer_onboarding.key_id(raw), key_id(first.public_key)
        )
        derived = subprocess.run(
            ["openssl", "pkey", "-pubout"],
            input=first.private_key,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        self.assertEqual(derived.stdout, first.public_key)

    def test_missing_openssl_fails_closed_with_chinese_error(self) -> None:
        with mock.patch.object(
            reviewer_keys_module,
            "_generate_ecdsa_p256_keypair_with_cryptography",
            return_value=None,
        ):
            with self.assertRaises(reviewer_keys_module.ReviewerKeyError) as caught:
                reviewer_keys_module.generate_ecdsa_p256_keypair(
                    openssl="ch-no-such-openssl-executable"
                )
        error = caught.exception
        self.assertEqual(error.code, "ui.reviewer.keygen_unavailable")
        self.assertIn("无法生成本机 reviewer 密钥", error.message)
        self.assertIn("OpenSSL", error.message)

    def test_missing_openssl_uses_cryptography_fallback(self) -> None:
        if reviewer_keys_module._generate_ecdsa_p256_keypair_with_cryptography() is None:
            self.skipTest("cryptography is not installed")
        pair = reviewer_keys_module.generate_ecdsa_p256_keypair(
            openssl="ch-no-such-openssl-executable"
        )
        self.assertIn("BEGIN PUBLIC KEY", pair.public_key)
        self.assertIn("PRIVATE KEY", pair.private_key)
        self.assertNotEqual(pair.public_key, pair.private_key)


class ReviewerKeygenUiAssetContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.script = (
            ROOT / "src" / "change_harness" / "local_ui" / "assets" / "app.js"
        ).read_text(encoding="utf-8")
        cls.styles = (
            ROOT / "src" / "change_harness" / "local_ui" / "assets" / "styles.css"
        ).read_text(encoding="utf-8")

    def test_ui_has_automatic_keygen_status_and_minimal_provider_runner_cards(self) -> None:
        for needle in (
            "REVIEWER_KEY_SYNC_STATUS",
            "自动生成并同步 reviewer 密钥",
            "reviewer-register-${seatIndex}-keygen-status",
            "reviewer-register-${seatIndex}-key-status",
            "${prefix}-${index}-api_key",
            "/actions/reviewer-keygen",
            "function ensureReviewerKeyForPreview",
            "function reviewerKeygenErrorText",
            "ui.reviewer.keygen_unavailable",
            "ui.reviewer.key_exists",
            "REVIEWER_PROVIDER_PRESETS",
            'id: "local-agent"',
            'id: "workbuddy-code-cli"',
            'id: "vendor-managed-agent"',
            'id: "raw-model-api"',
            'id: "local-agent-openclaw"',
            'id: "local-agent-hermes"',
            'id: "kilo-cloud"',
            'id: "workbuddy-managed-agent"',
            "function reviewerProviderField",
            "function reviewerRunnerLocationField",
            "GitHub Actions（推荐，cloud API）",
            "function reviewerCredentialField",
            "function setupPasswordField",
            'type: "password"',
            "function deploymentSummaryCard",
            "function reviewerCloudAdvancedFields",
            "function ensureProviderCredentials",
            "/actions/providers/credentials",
            "已保存",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.script)
        for forbidden in (
            "reviewer-register-${seatIndex}-public_key",
            "reviewer-register-${seatIndex}-public_key_file",
            "reviewer-register-${seatIndex}-keygen-replace",
            "reviewer-register-${seatIndex}-toggle-public-key",
            "reviewer-register-${seatIndex}-remote-invite",
            "确认替换/轮换该席位已有公钥与本机密钥（replace）",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, self.script)
        self.assertNotIn('name: "private', self.script)
        self.assertIn(".deployment-summary", self.styles)

if __name__ == "__main__":
    unittest.main()
