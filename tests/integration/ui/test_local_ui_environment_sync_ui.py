"""Frontend contract guards for admission environment secret sync.

These tests pin the browser-side wiring to the merged environment sync API:
preview then confirm with a preview token, Chinese secret-name availability and
GitHub CLI auth states, missing-secret blockers, no secret values or credential
inputs, branch single-source, and no protection/R2 claims.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import change_harness.local_ui.server as ui_server

ASSETS = Path(ui_server.ASSETS)
ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "tests" / "ui" / "fixtures" / "ci_sync_ui_fixture.py"
SPEC = ROOT / "tests" / "ui" / "production" / "environment-sync.spec.ts"


def read(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def function_block(script: str, name: str) -> str:
    start = script.index(f"function {name}(")
    if script[max(0, start - 6) : start] == "async ":
        start -= 6
    match = re.search(r"\n  (?:async )?function ", script[start + 1 :])
    end = start + 1 + match.start() if match else len(script)
    return script[start:end]


class EnvironmentSyncUiAssetContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.script = read("app.js")
        self.styles = read("styles.css")
        self.html = read("index.html")

    def test_identity_environment_card_embeds_sync_panel_and_keeps_existing_wizard(self) -> None:
        self.assertIn("environmentSyncPanel(env, index, repoId)", self.script)
        self.assertIn(
            "identityEnvironmentCard(identity.environment, cards.length + 1, document.repo?.repo_id)",
            self.script,
        )
        card = function_block(self.script, "identityEnvironmentCard")
        for needle in (
            "admission 环境",
            "environmentSyncPanel(env, index, repoId)",
            "identity-secret-list",
            "浏览器不接收或显示 secret 值",
            "不声称保护已生效",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, card)
        # Existing identity wizard primary actions stay unchanged (2 buttons).
        self.assertIn("创建准入身份", self.script)
        self.assertIn("创建合并身份", self.script)

    def test_sync_panel_shows_secret_availability_auth_and_preview_action(self) -> None:
        panel = function_block(self.script, "environmentSyncPanel")
        for needle in (
            "admission 环境密钥同步",
            "本机 GitHub CLI 认证",
            "environmentSyncAuthState(repoId, sync)",
            "environmentSyncBlockerTexts(sync)",
            "environmentSyncSecretRows(sync)",
            "App 凭据 ${appAvailableCount}/6 已准备；签名密钥",
            "不接收或显示 secret 值",
            "预览环境同步",
            'id: "environment-sync-preview"',
            "environmentSyncState: syncState",
            "environmentSyncMeta(sync)",
            "不会编造缺失值",
            "不会声称分支保护、verified 或 R2 已启用",
            "先预览再确认",
            "sync.available === true && sync.can_preview === true",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, panel)
        for forbidden in (
            'type: "password"',
            "<input",
            "<textarea",
            "<select",
            "type: \"file\"",
            "btn-primary",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, panel)
        self.assertIn("disabled: canPreview ? null : \"disabled\"", panel)

    def test_secret_rows_show_present_missing_and_synced_names_without_values(self) -> None:
        rows = function_block(self.script, "environmentSyncSecretRows")
        for needle in (
            "sync?.secret_mapping",
            "sync?.available_secret_names",
            "sync?.missing_secret_names",
            "last_sync",
            "written_secret_names",
            "environmentSecretSourceText(entry.source)",
            "environmentSecretReasonText(entry.reason)",
            'label = "可用"',
            'label = "缺失"',
            'label = "待后续签名步骤"',
            'label = "已同步"',
            "identitySecretHint(name)",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, rows)
        self.assertNotIn("material", rows)
        self.assertNotIn("value", rows)
        reasons = function_block(self.script, "environmentSecretReasonText")
        for needle in ("本地 SecretStore 中缺失", "仍是占位值", "缺少本地私钥引用", "缺失或不可用"):
            with self.subTest(needle=needle):
                self.assertIn(needle, reasons)
        source = function_block(self.script, "environmentSecretSourceText")
        for needle in ("local-secret-store", "本地 SecretStore", "root/apps.yaml", "未配置"):
            with self.subTest(needle=needle):
                self.assertIn(needle, source)

    def test_auth_state_and_errors_are_chinese_with_gh_guidance(self) -> None:
        auth = function_block(self.script, "environmentSyncAuthState")
        for needle in (
            "仅 GitHub 支持",
            "预览时检查",
            "需要本机 GitHub CLI 已登录且可访问该仓库",
            "可用",
            "不可用",
            "未检测到已登录的本机 GitHub CLI",
            "gh auth login",
            "浏览器不会读取或显示令牌",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, auth)
        errors = function_block(self.script, "environmentSyncErrorText")
        self.assertIn("environmentSyncCodeText(code)", errors)
        self.assertNotIn("error.message", errors)
        self.assertNotIn("String(error)", errors)
        codes = function_block(self.script, "environmentSyncCodeText")
        for key in (
            "environment.secret_material",
            "environment.not_authenticated",
            "environment.transport_failed",
            "environment.repository_mismatch",
            "environment.identity_missing",
            "environment.identity_placeholder",
            "environment.missing_secret",
            "environment.branch_mismatch",
            "environment.preview_required",
            "environment.preview_invalid",
            "environment.preview_stale",
            "environment.unsupported_host",
            "environment.verification_failed",
            "environment.state_failed",
            "environment.failed",
        ):
            with self.subTest(key=key):
                self.assertIn(key, codes)
        auth_failure = function_block(self.script, "environmentSyncAuthFailure")
        self.assertIn("environment.not_authenticated", auth_failure)
        blockers = function_block(self.script, "environmentSyncBlockerTexts")
        for needle in (
            "仅 GitHub 仓库支持 admission 环境 secret 同步",
            "缺少必需的 App 环境密钥",
            "当前无法同步 admission 环境",
            "environmentSyncCodeText(sync.error_code)",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, blockers)

    def test_preview_then_confirm_requires_token_and_posts_no_branch_or_secrets(self) -> None:
        preview = function_block(self.script, "previewEnvironmentSync")
        for needle in (
            "/identity/environment/sync",
            "/api/v1/repos/${repoId}/identity/environment/sync",
            "JSON.stringify({ preview: true })",
            "updateEnvironmentSyncAuthNode(repoId)",
            "environmentSyncPreviewDrawer(repoId, document)",
            "environmentSyncErrorText(error)",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, preview)
        self.assertNotIn("branch:", preview)
        self.assertNotIn("protected_branch", preview)
        drawer = function_block(self.script, "environmentSyncPreviewDrawer")
        for needle in (
            '"预览 admission 环境与 App 凭据同步"',
            "预览只读，确认后才会写入",
            "不会声称 verified、protected 或 R2 已启用",
            "确认前仍有阻塞",
            "签名密钥",
            "将写入的 App 凭据",
            "environmentActionText(document.environment_action)",
            "branchPolicyActionText(policies.action)",
            'id: "environment-sync-confirm"',
            "document.preview_token",
            "document.preview_expires_at",
            "canConfirm ? null : \"disabled\"",
            "confirmEnvironmentSync(repoId, token, confirm)",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, drawer)
        self.assertNotIn("text: token", drawer)
        self.assertNotIn("preview_token:", drawer)
        confirm = function_block(self.script, "confirmEnvironmentSync")
        for needle in (
            "preview: false, preview_token: token",
            "environmentSyncErrorText(error)",
            "App 凭据已同步",
            "保护尚未验证",
            "已同步",
            "await refreshCurrent()",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, confirm)
        self.assertNotIn("branch:", confirm)
        self.assertNotIn("protected_branch", confirm)
        self.assertEqual(
            len(re.findall(r'setupTextField\(\s*"setup-branch"', self.script)),
            1,
        )

    def test_no_credential_inputs_branch_controls_or_false_protection_claims(self) -> None:
        for name in (
            "environmentSyncPanel",
            "environmentSyncPreviewDrawer",
            "environmentSyncSecretRows",
            "environmentSyncBlockerTexts",
            "environmentSyncAuthState",
            "previewEnvironmentSync",
            "confirmEnvironmentSync",
        ):
            block = function_block(self.script, name)
            for forbidden in (
                "保护已生效",
                "已通过",
                "全部通过",
                "已受保护",
                "stateBadge(",
                'type: "password"',
                "<input",
                "<textarea",
                "setup-branch",
            ):
                with self.subTest(name=name, forbidden=forbidden):
                    self.assertNotIn(forbidden, block)
        for name in ("previewEnvironmentSync", "confirmEnvironmentSync"):
            block = function_block(self.script, name)
            self.assertNotIn("public_key", block)
            self.assertNotIn("private_key", block)
        self.assertIn("不声称保护已生效", function_block(self.script, "identityEnvironmentCard"))
        self.assertIn("保护尚未验证", function_block(self.script, "confirmEnvironmentSync"))
        self.assertIn("不会声称分支保护、verified 或 R2 已启用", function_block(self.script, "environmentSyncPanel"))
        self.assertNotIn('type="password"', self.html)
        self.assertIn(".identity-sync-panel", self.styles)
        self.assertIn("overflow-wrap: anywhere;", self.styles)

    def test_fixture_and_browser_spec_cover_environment_sync_scenarios(self) -> None:
        fixture = FIXTURE.read_text(encoding="utf-8")
        spec = SPEC.read_text(encoding="utf-8")
        for needle in (
            "FakeEnvironmentAdminTransport",
            "auth_status",
            "--secrets",
            "--env-auth",
            "missing-signing",
            "missing-app",
            "BROWSER-EVIDENCE-KEY-MARKER",
        ):
            with self.subTest(fixture=needle):
                self.assertIn(needle, fixture)
        for needle in (
            "data-environment-sync-state",
            "environment-sync-preview",
            "environment-sync-confirm",
            "environment-sync-auth",
            "预览 admission 环境与 App 凭据同步",
            "未检测到已登录的本机 GitHub CLI",
            "缺少必需的 App 环境密钥",
            "环境设置保持不变",
            "待 Root / 签名阶段生成",
            "environment-sync-",
            'getByText("保护已生效", { exact: true })',
        ):
            with self.subTest(spec=needle):
                self.assertIn(needle, spec)
        for marker in (
            "BROWSER-APP-PRIVATE-KEY-MARKER",
            "BROWSER-EVIDENCE-KEY-MARKER",
            "BROWSER-EVIDENCE-PASSWORD-MARKER",
            "BROWSER-PERMIT-KEY-MARKER",
            "BROWSER-PERMIT-PASSWORD-MARKER",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, spec)


if __name__ == "__main__":
    unittest.main()
