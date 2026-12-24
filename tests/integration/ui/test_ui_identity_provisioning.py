from __future__ import annotations

import http.client
import json
import stat
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from change_harness.hosts.github_settings import HttpResponse
from change_harness.hosts.identity import SecretReference
from change_harness.local_ui import server as ui_server
from change_harness.local_ui.api import _parse_apps

TOKEN = "ui-identity-token-value"
REPO_SLUG = "acme/demo"
REPO_ROOT = Path(__file__).resolve().parents[3]
VALID_PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "fixture",
    "phases": {
        "static": {"command": "true", "timeout": 30},
        "tests": {"command": "true", "timeout": 30},
    },
    "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
    "risks": {"R0": ["static"], "R1": ["static", "tests"]},
    "capability": {},
    "autonomy_ceiling": "R0",
}
CONFIG = (
    "schema: change-harness/consumer/v0.1\n"
    f"repo: {REPO_SLUG}\n"
    "mode: shadow\n"
    "layout: lightweight\n"
    "autonomy: R0\n"
    "profile: profiles/change-harness.json\n"
)
APPS_TEMPLATE = (REPO_ROOT / "root" / "apps.example.yaml").read_text(encoding="utf-8")
ADJUDICATOR_SECRETS = (
    "PRIVATE-KEY-MARKER-ADJUDICATOR",
    "CLIENT-SECRET-MARKER-ADJUDICATOR",
    "WEBHOOK-SECRET-MARKER-ADJUDICATOR",
)
MERGER_SECRETS = (
    "PRIVATE-KEY-MARKER-MERGER",
    "CLIENT-SECRET-MARKER-MERGER",
    "WEBHOOK-SECRET-MARKER-MERGER",
)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    )


class FakeGitHubTransport:
    def __init__(self) -> None:
        self.requests: list[tuple[str, str]] = []

    def request(self, method, url, token, payload=None):
        self.requests.append((method, url))
        role = "merger" if "merger" in url else "adjudicator"
        secrets = MERGER_SECRETS if role == "merger" else ADJUDICATOR_SECRETS
        payload_doc = {
            "id": 22222 if role == "merger" else 11111,
            "slug": f"acme-change-harness-{role}",
            "client_id": f"Iv-client-{role}",
            "client_secret": secrets[1],
            "pem": (
                "-----BEGIN RSA PRIVATE KEY-----\n"
                f"{secrets[0]}\n"
                "-----END RSA PRIVATE KEY-----"
            ),
            "webhook_secret": secrets[2],
            "html_url": f"https://github.com/apps/acme-change-harness-{role}",
            "owner": {"login": "acme"},
            "permissions": (
                {
                    "actions": "read",
                    "checks": "read",
                    "contents": "write",
                    "metadata": "read",
                    "pull_requests": "write",
                }
                if role == "merger"
                else {
                    "checks": "write",
                    "contents": "read",
                    "metadata": "read",
                    "pull_requests": "read",
                }
            ),
        }
        return HttpResponse(201, payload_doc)


class _ServerBase(unittest.TestCase):
    remote_url: str | None = "https://github.com/acme/demo.git"
    apps_yaml: str | None = APPS_TEMPLATE

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / "repo"
        self.root.mkdir()
        write(self.root / "change-harness.yaml", CONFIG)
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(VALID_PROFILE, indent=2, sort_keys=True) + "\n",
        )
        git(self.root, "init", "-q")
        if self.remote_url:
            git(self.root, "remote", "add", "origin", self.remote_url)
        git(self.root, "config", "user.email", "ui@example.com")
        git(self.root, "config", "user.name", "UI Test")
        if self.apps_yaml is not None:
            write(self.root / "root" / "apps.yaml", self.apps_yaml)
        git(self.root, "add", ".")
        if (self.root / ".git").is_dir():
            git(self.root, "commit", "-qm", "init")
        self.workspace_path = base / "workspace.json"
        self.state_dir = base / "identity-state"
        self.transport = FakeGitHubTransport()
        self.server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=self.workspace_path,
            identity_state_dir=self.state_dir,
            identity_transport=self.transport,
        )
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.port = self.server.server_address[1]
        self.repo_id = self.server.workspace.entries()[0].repo_id

    def _stop(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=3)

    def _restart_server(self) -> None:
        old_server = self.server
        self._stop()
        old_server.server_close()
        transport = FakeGitHubTransport()
        server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=self.workspace_path,
            identity_state_dir=self.state_dir,
            identity_transport=transport,
        )
        self.server = server
        self.transport = transport
        self.addCleanup(server.server_close)
        self.thread = threading.Thread(target=server.serve_forever, daemon=True)
        self.thread.start()
        self.port = server.server_address[1]

    def request(
        self,
        path: str,
        *,
        token: str | None = TOKEN,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        merged: dict[str, str] = {}
        if token is not None:
            merged["Authorization"] = f"Bearer {token}"
        if headers:
            merged.update(headers)
        connection.request(method, path, body=body, headers=merged)
        response = connection.getresponse()
        payload = response.read()
        result_headers = dict(response.getheaders())
        connection.close()
        return response.status, result_headers, payload

    def json(self, path: str) -> tuple[int, dict[str, str], dict]:
        status, headers, body = self.request(path)
        return status, headers, json.loads(body)

    def post_json(
        self, path: str, document: dict, *, origin: str | None = None
    ) -> tuple[int, dict]:
        headers = {
            "Content-Type": "application/json",
            "Origin": origin or f"http://127.0.0.1:{self.port}",
        }
        status, _headers, body = self.request(
            path,
            method="POST",
            headers=headers,
            body=json.dumps(document).encode("utf-8"),
        )
        return status, json.loads(body)

    def callback(self, params: dict[str, str]) -> tuple[int, dict[str, str], bytes]:
        return self.request(
            "/identity/callback?" + urlencode(params),
            token=None,
            method="GET",
        )

    def setup_document(self) -> dict:
        status, _headers, document = self.json(
            f"/api/v1/repos/{self.repo_id}/setup"
        )
        self.assertEqual(status, 200, document)
        return document

    def identity_state_text(self) -> str:
        files = sorted(self.state_dir.glob("identity-*.json"))
        return "\n".join(path.read_text(encoding="utf-8") for path in files)

    def apps(self) -> list[dict]:
        return _parse_apps(self.root / "root" / "apps.yaml")


class IdentitySetupDocumentTests(_ServerBase):
    def test_setup_identity_exposes_ordered_templates_and_no_protection_claim(self) -> None:
        document = self.setup_document()
        identity = document["identity"]
        self.assertEqual(identity["host"], "github")
        self.assertEqual(identity["order"], ["adjudicator", "merger", "environment", "reviewers"])
        self.assertFalse(identity["protected"])
        self.assertFalse(document["protection"].get("protected", False))
        cards = identity["apps"]
        self.assertEqual([card["role"] for card in cards], ["adjudicator", "merger"])
        self.assertEqual([card["status"] for card in cards], ["template", "template"])
        self.assertEqual(
            [card["next_action"]["label"] for card in cards],
            ["创建准入身份", "创建合并身份"],
        )
        for card in cards:
            self.assertFalse(card["installed"])
            self.assertFalse(card["verified"])
            self.assertEqual(card["verification"], "unverified")
            self.assertTrue(card["blockers"])
            self.assertEqual(card["secret_handoff"]["environment"], "admission")
            self.assertFalse(card["secret_handoff"]["private_key_in_browser"])
        self.assertEqual(identity["apps_status"]["registered"], 0)
        self.assertEqual(identity["apps_status"]["template"], 2)
        env = identity["environment"]
        self.assertEqual(env["name"], "admission")
        self.assertEqual(env["deployment_branch"], "main")
        self.assertEqual(env["admin_bypass"], "must_be_disabled")
        self.assertEqual(len(env["secret_names"]), 10)
        self.assertEqual(
            [item["id"] for item in env["checklist"]],
            ["branch", "bypass", "secrets"],
        )
        self.assertFalse(env["verified"])
        reviewers = identity["reviewers"]
        self.assertEqual(reviewers["assurance"], "triple")
        self.assertEqual(reviewers["reviewer_count"], 3)
        self.assertEqual(reviewers["required_seats"], 3)
        self.assertTrue(reviewers["dual_supported"])
        self.assertFalse(reviewers["single_supported"])
        self.assertFalse(reviewers["c0_blocked"])
        self.assertTrue(reviewers["c0_requires_triple"])
        self.assertIn("默认 triple", reviewers["limitation"])
        self.assertIn("dual", reviewers["limitation"])
        self.assertIn("C0", reviewers["limitation"])
        self.assertIn("R1/pilot", reviewers["limitation"])
        self.assertEqual(len(reviewers["seats"]), 3)
        serialized_reviewers = json.dumps(reviewers, ensure_ascii=False)
        self.assertNotIn("ch reviewer setup", serialized_reviewers)
        self.assertNotIn("ch reviewer add", serialized_reviewers)
        for seat in reviewers["seats"]:
            self.assertEqual(seat["public_key_state"], "missing")
            self.assertEqual(seat["commands"], [])
            self.assertNotIn("next_action", seat)
        self.assertNotIn(
            "已受保护",
            json.dumps(identity, ensure_ascii=False),
        )
        self.assertNotIn(
            "保护已生效",
            " ".join(card.get("next_action", {}).get("label", "") for card in cards),
        )

    def test_app_permission_profiles_are_fixed_and_distinct(self) -> None:
        cards = self.setup_document()["identity"]["apps"]
        adjudicator = cards[0]["host_permissions"]
        merger = cards[1]["host_permissions"]
        self.assertEqual(adjudicator["checks"], "write")
        self.assertEqual(adjudicator["contents"], "read")
        self.assertEqual(merger["contents"], "write")
        self.assertEqual(merger["pull_requests"], "write")
        self.assertNotEqual(merger.get("checks"), "write")
        self.assertNotEqual(cards[0]["secret_handoff"]["names"], cards[1]["secret_handoff"]["names"])


class IdentitySetupMissingTests(_ServerBase):
    apps_yaml = None

    def test_missing_apps_are_not_counted_as_registered(self) -> None:
        identity = self.setup_document()["identity"]
        cards = identity["apps"]
        self.assertEqual([card["status"] for card in cards], ["missing", "missing"])
        self.assertEqual(
            [card["next_action"]["kind"] for card in cards], ["begin", "begin"]
        )
        self.assertEqual(identity["apps_status"]["registered"], 0)
        self.assertEqual(identity["apps_status"]["missing"], 2)


class IdentityProvisioningFlowTests(_ServerBase):
    def begin(self, role: str = "adjudicator") -> dict:
        status, document = self.post_json(
            f"/api/v1/repos/{self.repo_id}/identity/begin", {"role": role}
        )
        self.assertEqual(status, 200, document)
        return document

    def test_manifest_callback_created_then_install_flow_without_secret_leak(self) -> None:
        before = (self.root / "root" / "apps.yaml").read_bytes()
        started = self.begin("adjudicator")
        self.assertEqual(started["host"], "github")
        self.assertEqual(started["result"]["status"], "consent_pending")
        self.assertEqual(started["result"]["role"], "adjudicator")
        self.assertEqual(started["result"]["secret_refs"], {})
        consent_url = started["consent_url"]
        parsed = urlsplit(consent_url)
        query = parse_qs(parsed.query)
        state = query["state"][0]
        manifest = json.loads(query["manifest"][0])
        self.assertEqual(
            manifest["default_permissions"],
            {
                "checks": "write",
                "contents": "read",
                "metadata": "read",
                "pull_requests": "read",
            },
        )
        self.assertIn("/identity/callback", manifest["redirect_url"])
        self.assertIn("state=", manifest["setup_url"])
        self.assertNotIn("PRIVATE", json.dumps(started))
        self.assertNotIn("SECRET", json.dumps(started))
        self.assertEqual((self.root / "root" / "apps.yaml").read_bytes(), before)
        self.assertNotIn("PRIVATE-KEY-MARKER", self.identity_state_text())

        # CSRF: missing or wrong state must not consume anything.
        status, _headers, body = self.callback({"code": "good-code"})
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.identity.state_missing")
        status, _headers, body = self.callback({"code": "good-code", "state": "wrong-state"})
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.identity.state_invalid")
        status, _headers, body = self.callback(
            {
                "code": "good-code",
                "state": state,
                "code_verifier": "attacker-verifier",
            }
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.identity.callback_invalid")

        status, headers, body = self.callback({"code": "good-code", "state": state})
        self.assertEqual(status, 302, body)
        location = headers["Location"]
        self.assertTrue(location.startswith("/#token="))
        self.assertIn(f"&next=/r/{self.repo_id}/setup?step=identity", location)
        self.assertNotIn("good-code", headers["Location"])
        self.assertEqual(self.transport.requests, [("POST", "https://api.github.com/app-manifests/good-code/conversions")])
        self.assertNotIn(ADJUDICATOR_SECRETS[0], body.decode("utf-8", "replace"))
        self.assertNotIn(ADJUDICATOR_SECRETS[1], body.decode("utf-8", "replace"))
        self.assertNotIn(ADJUDICATOR_SECRETS[2], body.decode("utf-8", "replace"))

        setup = self.setup_document()
        identity = setup["identity"]
        self.assertFalse(identity["protected"])
        card = identity["apps"][0]
        self.assertEqual(card["status"], "created")
        self.assertFalse(card["verified"])
        self.assertFalse(card["installed"])
        self.assertEqual(card["slug"], "acme-change-harness-adjudicator")
        self.assertEqual(str(card["app_id"]), "11111")
        self.assertEqual(card["next_action"]["kind"], "external")
        self.assertEqual(card["next_action"]["label"], "打开 GitHub 完成安装")
        self.assertIn("installation", card["next_action"]["url"])
        self.assertIn("human click", " ".join(card["blockers"]))
        self.assertEqual(
            card["secret_refs"]["private_key"]["name"],
            "github/adjudicator/11111/private-key",
        )
        self.assertEqual(
            card["secret_refs"]["client_secret"]["name"],
            "github/adjudicator/11111/client-secret",
        )
        self.assertEqual(identity["apps_status"]["created"], 1)
        self.assertEqual(identity["apps_status"]["registered"], 0)

        # The private key is stored behind a reference only.
        secrets = self.server.identity.secrets
        reference = SecretReference(**card["secret_refs"]["private_key"])
        self.assertIn(ADJUDICATOR_SECRETS[0], secrets.read(reference) or "")
        secret_files = list((self.state_dir / "secrets").glob("*.secret"))
        self.assertEqual(len(secret_files), 3)
        for secret_file in secret_files:
            self.assertEqual(stat.S_IMODE(secret_file.stat().st_mode), 0o600)
            content = secret_file.read_text(encoding="utf-8")
            self.assertNotIn(content, json.dumps(setup))

        apps = self.apps()
        self.assertEqual(apps[0]["slug"], "acme-change-harness-adjudicator")
        self.assertEqual(apps[0]["app_id"], 11111)
        self.assertEqual(apps[0]["installation_id"], 0)
        self.assertEqual(apps[1]["role"], "merger")
        self.assertEqual(apps[1]["app_id"], 0)
        for marker in (*ADJUDICATOR_SECRETS, *MERGER_SECRETS):
            self.assertNotIn(marker, (self.root / "root" / "apps.yaml").read_text())
            self.assertNotIn(marker, self.identity_state_text())
            self.assertNotIn(marker, json.dumps(setup))

        # Replaying the consumed manifest callback is rejected.
        status, _headers, body = self.callback({"code": "good-code", "state": state})
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.identity.state_invalid")

        # The unavoidable install click comes back as installation_id on the same state.
        status, headers, body = self.callback(
            {"installation_id": "99999", "setup_action": "install", "state": state}
        )
        self.assertEqual(status, 302, body)
        location = headers["Location"]
        self.assertTrue(location.startswith("/#token="))
        self.assertIn(f"&next=/r/{self.repo_id}/setup?step=identity", location)
        setup = self.setup_document()
        identity = setup["identity"]
        card = identity["apps"][0]
        self.assertEqual(card["status"], "installed")
        self.assertFalse(card["verified"])
        self.assertEqual(card["verification"], "unverified")
        self.assertTrue(card["installed"])
        self.assertIn("permission verification", " ".join(card["blockers"]))
        self.assertEqual(card["next_action"]["kind"], "anchor")
        self.assertEqual(identity["apps_status"]["installed"], 1)
        self.assertEqual(identity["apps_status"]["registered"], 1)
        self.assertFalse(identity["protected"])
        apps = self.apps()
        self.assertEqual(apps[0]["installation_id"], 99999)
        self.assertEqual(apps[0]["slug"], "acme-change-harness-adjudicator")
        self.assertEqual(apps[1]["app_id"], 0)

        # Install callback is also single-use.
        status, _headers, body = self.callback(
            {"installation_id": "99999", "setup_action": "install", "state": state}
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.identity.state_invalid")

    def test_inflight_manifest_and_install_transactions_survive_restart(self) -> None:
        started = self.begin("adjudicator")
        state = parse_qs(urlsplit(started["consent_url"]).query)["state"][0]
        consent_dir = self.state_dir / "consents"
        self.assertEqual(stat.S_IMODE(consent_dir.stat().st_mode), 0o700)
        manifest_files = sorted(consent_dir.glob("consent-*.json"))
        self.assertEqual(len(manifest_files), 1)
        self.assertEqual(stat.S_IMODE(manifest_files[0].stat().st_mode), 0o600)

        self._restart_server()
        card = self.setup_document()["identity"]["apps"][0]
        self.assertEqual(card["status"], "consent_pending")
        self.assertTrue(card["pending_callback"])
        self.assertEqual(card["next_action"]["kind"], "begin")
        self.assertEqual(card["next_action"]["label"], "继续创建身份")
        self.assertEqual(card["next_action"]["role"], "adjudicator")

        status, headers, body = self.callback(
            {"code": "restart-code", "state": state}
        )
        self.assertEqual(status, 302, body)
        location = headers["Location"]
        self.assertTrue(location.startswith("/#token="))
        self.assertIn(f"&next=/r/{self.repo_id}/setup?step=identity", location)
        card = self.setup_document()["identity"]["apps"][0]
        self.assertEqual(card["status"], "created")
        self.assertTrue(card["pending_callback"])
        self.assertEqual(card["next_action"]["label"], "打开 GitHub 完成安装")
        self.assertIn("installations/new?state=", card["next_action"]["url"])

        install_files = sorted(consent_dir.glob("consent-*.json"))
        self.assertEqual(len(install_files), 1)
        self.assertEqual(stat.S_IMODE(install_files[0].stat().st_mode), 0o600)
        install_text = install_files[0].read_text(encoding="utf-8")
        for marker in (*ADJUDICATOR_SECRETS, *MERGER_SECRETS):
            self.assertNotIn(marker, install_text)
            self.assertNotIn(marker, self.identity_state_text())
            self.assertNotIn(marker, (self.root / "root" / "apps.yaml").read_text())

        self._restart_server()
        card = self.setup_document()["identity"]["apps"][0]
        self.assertEqual(card["status"], "created")
        self.assertTrue(card["pending_callback"])

        status, headers, body = self.callback(
            {
                "installation_id": "99999",
                "setup_action": "install",
                "state": state,
            }
        )
        self.assertEqual(status, 302, body)
        location = headers["Location"]
        self.assertTrue(location.startswith("/#token="))
        self.assertIn(f"&next=/r/{self.repo_id}/setup?step=identity", location)
        card = self.setup_document()["identity"]["apps"][0]
        self.assertEqual(card["status"], "installed")
        self.assertFalse(card["pending_callback"])
        self.assertEqual(self.apps()[0]["installation_id"], 99999)
        self.assertEqual(sorted(consent_dir.glob("consent-*.json")), [])

        self._restart_server()
        status, _headers, body = self.callback(
            {
                "installation_id": "99999",
                "setup_action": "install",
                "state": state,
            }
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.identity.state_invalid")
        self.assertNotIn(state, body.decode("utf-8", "replace"))

    def test_merger_role_uses_distinct_permissions_secrets_and_record(self) -> None:
        started = self.begin("merger")
        consent = urlsplit(started["consent_url"])
        state = parse_qs(consent.query)["state"][0]
        manifest = json.loads(parse_qs(consent.query)["manifest"][0])
        self.assertEqual(
            manifest["default_permissions"],
            {
                "actions": "read",
                "checks": "read",
                "contents": "write",
                "metadata": "read",
                "pull_requests": "write",
            },
        )
        self.assertNotEqual(manifest["default_permissions"].get("checks"), "write")
        status, headers, body = self.callback(
            {"code": "merger-code", "state": state}
        )
        self.assertEqual(status, 302, body)
        setup = self.setup_document()
        card = setup["identity"]["apps"][1]
        self.assertEqual(card["role"], "merger")
        self.assertEqual(card["status"], "created")
        self.assertEqual(card["slug"], "acme-change-harness-merger")
        self.assertEqual(card["secret_refs"]["private_key"]["name"], "github/merger/22222/private-key")
        self.assertEqual(
            self.server.identity.secrets.read(
                SecretReference(**card["secret_refs"]["private_key"])
            ),
            "-----BEGIN RSA PRIVATE KEY-----\n" + MERGER_SECRETS[0] + "\n-----END RSA PRIVATE KEY-----",
        )
        adjudicator_card = setup["identity"]["apps"][0]
        self.assertEqual(adjudicator_card["status"], "template")
        self.assertEqual(adjudicator_card["secret_refs"], {})
        apps = self.apps()
        self.assertEqual(apps[0]["role"], "adjudicator")
        self.assertEqual(apps[0]["app_id"], 0)
        self.assertEqual(apps[1]["role"], "merger")
        self.assertEqual(apps[1]["app_id"], 22222)
        self.assertEqual(apps[1]["slug"], "acme-change-harness-merger")
        self.assertNotIn(ADJUDICATOR_SECRETS[0], self.identity_state_text())
        self.assertNotIn(MERGER_SECRETS[0], self.identity_state_text())
        status, _headers, body = self.callback(
            {"installation_id": "88888", "setup_action": "install", "state": state}
        )
        self.assertEqual(status, 302, body)
        self.assertEqual(self.apps()[1]["installation_id"], 88888)
        self.assertFalse(self.setup_document()["identity"]["apps"][1]["verified"])

    def test_callback_state_csrf_and_cross_origin_begin_are_rejected(self) -> None:
        status, error = self.post_json(
            f"/api/v1/repos/{self.repo_id}/identity/begin",
            {"role": "adjudicator"},
            origin="https://evil.example",
        )
        self.assertEqual(status, 403)
        self.assertEqual(error["error"]["code"], "ui.origin.rejected")

        status, error = self.post_json(
            f"/api/v1/repos/{self.repo_id}/identity/begin",
            {"role": "adjudicator", "private_key": "do-not-accept"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.identity.secret_material")
        self.assertNotIn("do-not-accept", json.dumps(error))
        self.assertEqual(self.transport.requests, [])
        self.assertFalse(list(self.state_dir.glob("identity-*.json")) if self.state_dir.exists() else [])

        status, error = self.post_json(
            f"/api/v1/repos/{self.repo_id}/identity/begin",
            {"role": "adjudicator", "token": "ghp_do_not_accept"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.identity.secret_material")

        started = self.begin("adjudicator")
        state = parse_qs(urlsplit(started["consent_url"]).query)["state"][0]
        status, _headers, body = self.callback(
            {"installation_id": "123", "state": state}
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.identity.state_invalid")
        status, _headers, body = self.request(
            "/identity/callback?" + urlencode({"code": "x", "state": state}) + "&state=wrong-state",
            token=None,
            method="GET",
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.identity.callback_invalid")
        # GitHub appends the same state again on install callbacks; identical
        # duplicates are safe, conflicting duplicates are rejected.
        status, headers, body = self.request(
            "/identity/callback?" + urlencode({"code": "ok-code", "state": state}) + f"&state={state}",
            token=None,
            method="GET",
        )
        self.assertEqual(status, 302, body)
        self.assertEqual(len(self.transport.requests), 1)


class GitLabGuidanceTests(_ServerBase):
    remote_url = "https://gitlab.com/acme/demo.git"

    def test_gitlab_shows_adapter_guidance_without_fake_github_flow(self) -> None:
        document = self.setup_document()
        identity = document["identity"]
        self.assertEqual(identity["host"], "gitlab")
        for card in identity["apps"]:
            self.assertEqual(card["next_action"]["kind"], "docs")
            self.assertIsNone(card["install_url"])
            self.assertIsNotNone(card["guidance"])
            guidance = card["guidance"]
            self.assertEqual(guidance["kind"], "gitlab_contract_only")
            self.assertTrue(guidance["no_github_app"])
            steps = " ".join(guidance["steps"])
            self.assertIn("bot", steps)
            self.assertIn("token", steps)
            self.assertIn("webhook", steps)
            self.assertIn("protected variable", steps)
            self.assertNotIn("begin", card["next_action"]["kind"])
            self.assertNotIn("https://github.com/settings/apps/new", json.dumps(card))


class GerritGuidanceTests(_ServerBase):
    remote_url = "https://gerrit.example.org/acme/demo"

    def test_gerrit_shows_unsupported_guidance_without_fake_flow(self) -> None:
        document = self.setup_document()
        identity = document["identity"]
        self.assertEqual(identity["host"], "gerrit")
        for card in identity["apps"]:
            self.assertEqual(card["next_action"]["kind"], "docs")
            self.assertIsNone(card["install_url"])
            self.assertEqual(card["guidance"]["kind"], "gerrit_manual_preflight")
            self.assertTrue(card["guidance"]["no_github_app"])
            self.assertTrue(card["blockers"])
            self.assertIn("preflight", " ".join(card["guidance"]["steps"]))
            self.assertNotIn(
                '"private_key_in_browser": true', json.dumps(card)
            )
            self.assertNotIn("https://github.com/settings/apps/new", json.dumps(card))


class UnknownHostGuidanceTests(_ServerBase):
    remote_url = None

    def test_unknown_host_offers_no_fake_creation_flow(self) -> None:
        document = self.setup_document()
        identity = document["identity"]
        self.assertEqual(identity["host"], "unknown")
        for card in identity["apps"]:
            self.assertEqual(card["next_action"]["kind"], "docs")
            self.assertIsNone(card["install_url"])
            self.assertEqual(card["guidance"]["kind"], "unknown_host")
            self.assertTrue(card["blockers"])
        status, error = self.post_json(
            f"/api/v1/repos/{self.repo_id}/identity/begin", {"role": "adjudicator"}
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.identity.unsupported_host")


class AppsRegistrationActionTests(_ServerBase):
    def preview(self, **payload) -> tuple[int, dict]:
        body = {"preview": True, "role": "adjudicator", **payload}
        return self.post_json(f"/api/v1/repos/{self.repo_id}/actions/apps", body)

    def write(self, preview_token: str, **payload) -> tuple[int, dict]:
        body = {
            "preview": False,
            "role": "adjudicator",
            "preview_token": preview_token,
            **payload,
        }
        return self.post_json(f"/api/v1/repos/{self.repo_id}/actions/apps", body)

    def test_placeholder_detection_and_valid_preview_write_transition(self) -> None:
        setup = self.setup_document()
        self.assertEqual(
            [card["local_status"] for card in setup["identity"]["apps"]],
            ["template", "template"],
        )
        before = (self.root / "root" / "apps.yaml").read_bytes()
        status, document = self.preview(
            slug="acme-adjudicator",
            app_id="12345",
            installation_id="67890",
        )
        self.assertEqual(status, 200, document)
        self.assertTrue(document["preview"])
        self.assertFalse(document["writes_repository"])
        self.assertEqual(document["would_write"], ["root/apps.yaml"])
        self.assertEqual(document["status"], "registered")
        self.assertIn("preview_token", document)
        self.assertEqual((self.root / "root" / "apps.yaml").read_bytes(), before)

        # No overwrite without preview.
        status, error = self.post_json(
            f"/api/v1/repos/{self.repo_id}/actions/apps",
            {
                "preview": False,
                "role": "adjudicator",
                "slug": "acme-adjudicator",
                "app_id": "12345",
                "installation_id": "67890",
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_required")
        self.assertEqual((self.root / "root" / "apps.yaml").read_bytes(), before)

        status, written = self.write(
            document["preview_token"],
            slug="acme-adjudicator",
            app_id="12345",
            installation_id="67890",
        )
        self.assertEqual(status, 200, written)
        self.assertTrue(written["writes_repository"])
        self.assertEqual(written["written"], ["root/apps.yaml"])
        self.assertEqual(written["status"], "registered")
        self.assertFalse(written["protected"])
        self.assertEqual(written["verification"], "unverified")
        self.assertNotIn(document["preview_token"], json.dumps(written))

        apps = self.apps()
        self.assertEqual(apps[0]["slug"], "acme-adjudicator")
        self.assertEqual(apps[0]["app_id"], 12345)
        self.assertEqual(apps[0]["installation_id"], 67890)
        self.assertEqual(apps[1]["slug"], "REPLACE_WITH_YOUR_MERGER_SLUG")
        self.assertIn("notes", (self.root / "root" / "apps.yaml").read_text())

        setup = self.setup_document()
        card = setup["identity"]["apps"][0]
        self.assertEqual(card["local_status"], "registered")
        self.assertEqual(card["status"], "registered")
        self.assertFalse(card["verified"])
        self.assertFalse(card["installed"])
        self.assertEqual(setup["identity"]["apps_status"]["registered"], 1)
        self.assertEqual(setup["identity"]["apps_status"]["template"], 1)
        self.assertIn("不会声称已安装或已验证", " ".join(card["blockers"]))

    def test_invalid_ids_placeholders_duplicates_and_secrets_are_rejected(self) -> None:
        cases = [
            (
                {"slug": "REPLACE_WITH_ADJ", "app_id": "1", "installation_id": "2"},
                "ui.apps.placeholder",
            ),
            (
                {"slug": "", "app_id": "1", "installation_id": "2"},
                "ui.apps.placeholder",
            ),
            (
                {"slug": "bad slug", "app_id": "1", "installation_id": "2"},
                "ui.apps.invalid_slug",
            ),
            (
                {"slug": "ok-slug", "app_id": "", "installation_id": "2"},
                "ui.apps.invalid_id",
            ),
            (
                {"slug": "ok-slug", "app_id": "0", "installation_id": "2"},
                "ui.apps.invalid_id",
            ),
            (
                {"slug": "ok-slug", "app_id": "abc", "installation_id": "2"},
                "ui.apps.invalid_id",
            ),
            (
                {"slug": "ok-slug", "app_id": "1", "installation_id": "REPLACE_WITH_INSTALL"},
                "ui.apps.placeholder",
            ),
        ]
        for payload, code in cases:
            with self.subTest(payload=payload):
                status, error = self.preview(**payload)
                self.assertEqual(status, 400, error)
                self.assertEqual(error["error"]["code"], code)
        status, error = self.preview(
            slug="ok-slug",
            app_id="1",
            installation_id="2",
            private_key="-----BEGIN PRIVATE KEY-----\nmarker\n-----END PRIVATE KEY-----",
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.apps.secret_material")
        self.assertNotIn("marker", json.dumps(error))
        status, error = self.preview(
            slug="ok-slug",
            app_id="1",
            installation_id="2",
            secret="do-not-store",
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.apps.secret_material")
        status, error = self.preview(
            slug="-----BEGIN PRIVATE KEY-----",
            app_id="1",
            installation_id="2",
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.apps.secret_material")

        # First register adjudicator, then reject duplicate identity for merger.
        status, preview = self.preview(
            slug="acme-adjudicator", app_id="111", installation_id="222"
        )
        self.assertEqual(status, 200, preview)
        status, _written = self.write(
            preview["preview_token"],
            slug="acme-adjudicator",
            app_id="111",
            installation_id="222",
        )
        self.assertEqual(status, 200)
        status, error = self.post_json(
            f"/api/v1/repos/{self.repo_id}/actions/apps",
            {
                "preview": True,
                "role": "merger",
                "slug": "acme-adjudicator",
                "app_id": "333",
                "installation_id": "444",
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.apps.duplicate_identity")
        status, error = self.post_json(
            f"/api/v1/repos/{self.repo_id}/actions/apps",
            {
                "preview": True,
                "role": "merger",
                "slug": "acme-merger",
                "app_id": "111",
                "installation_id": "444",
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.apps.duplicate_identity")

    def test_token_is_bound_to_previewed_values(self) -> None:
        status, preview = self.preview(
            slug="acme-adjudicator", app_id="111", installation_id="222"
        )
        self.assertEqual(status, 200, preview)
        before = (self.root / "root" / "apps.yaml").read_bytes()
        status, error = self.write(
            preview["preview_token"],
            slug="acme-other",
            app_id="111",
            installation_id="222",
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")
        self.assertEqual((self.root / "root" / "apps.yaml").read_bytes(), before)

    def test_missing_apps_file_is_created_atomically_after_preview(self) -> None:
        (self.root / "root" / "apps.yaml").unlink()
        status, preview = self.preview(
            slug="acme-merger", app_id="333", installation_id="444", role="merger"
        )
        self.assertEqual(status, 200, preview)
        self.assertFalse((self.root / "root" / "apps.yaml").exists())
        status, written = self.write(
            preview["preview_token"],
            slug="acme-merger",
            app_id="333",
            installation_id="444",
            role="merger",
        )
        self.assertEqual(status, 200, written)
        apps = self.apps()
        self.assertEqual(len(apps), 2)
        self.assertEqual(apps[0]["role"], "adjudicator")
        self.assertEqual(apps[0]["slug"], "REPLACE_WITH_YOUR_ADJUDICATOR_SLUG")
        self.assertEqual(apps[1]["role"], "merger")
        self.assertEqual(apps[1]["slug"], "acme-merger")
        self.assertEqual(apps[1]["installation_id"], 444)


class SshRemoteHostDetectionTests(_ServerBase):
    remote_url = "git@github.com:acme/demo.git"

    def test_scp_style_github_remote_is_detected(self) -> None:
        identity = self.setup_document()["identity"]
        self.assertEqual(identity["host"], "github")
        self.assertEqual(
            [card["next_action"]["kind"] for card in identity["apps"]],
            ["begin", "begin"],
        )


if __name__ == "__main__":
    unittest.main()
