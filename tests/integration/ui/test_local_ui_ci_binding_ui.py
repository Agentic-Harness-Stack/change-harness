"""Frontend contract guards for the CI binding/observation card.

These tests pin the browser-side wiring to the merged CI binding API without
starting a server: detection/prepare read the binding document, candidate checks
stay separate from observed checks, authentication/transport states and errors
are Chinese and truthful, binding/observation use the preview-token flow, and
the UI never asks for credentials or claims protection.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import change_harness.local_ui.server as ui_server

ASSETS = Path(ui_server.ASSETS)
ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "tests" / "ui" / "fixtures" / "ci_sync_ui_fixture.py"
SPEC = ROOT / "tests" / "ui" / "production" / "ci-binding.spec.ts"


def read(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def function_block(script: str, name: str) -> str:
    start = script.index(f"function {name}(")
    if script[max(0, start - 6) : start] == "async ":
        start -= 6
    match = re.search(r"\n  (?:async )?function ", script[start + 1 :])
    end = start + 1 + match.start() if match else len(script)
    return script[start:end]


class CiBindingUiAssetContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.script = read("app.js")
        self.styles = read("styles.css")
        self.html = read("index.html")

    def test_reads_binding_on_detection_and_prepare_and_removes_generic_runner_drawer(self) -> None:
        self.assertGreaterEqual(
            self.script.count('optionalApi(`/api/v1/repos/${parsed.repoId}/ci-binding`)'),
            2,
        )
        self.assertIn("state.ciBindingByRepo[parsed.repoId] = ciBinding", self.script)
        self.assertIn(
            "ciBindingCard(state.ciBindingByRepo[head.repo_id] || null, document)",
            self.script,
        )
        self.assertIn(
            "ciBindingCard(state.ciBindingByRepo[repo.repo_id] || null, document)",
            self.script,
        )
        self.assertIn('text: "配置 CI 绑定"', self.script)
        self.assertIn("focusCiBindingCard()", self.script)
        self.assertNotIn("openRunnerBindingDrawer", self.script)
        self.assertNotIn("绑定现有 CI/runner", self.script)

    def test_document_normalization_keeps_candidates_and_observed_evidence_separate(self) -> None:
        document = function_block(self.script, "ciBindingDocument")
        for needle in (
            'raw.schema !== "change-harness/ui-error/v0.1"',
            "raw.candidates",
            "candidate_check_names",
            "expected_check_names",
            "observed_check_names",
            "observed_checks",
            "missing_check_names",
            "raw.binding",
            "raw.head_sha",
            "raw.local_head_sha",
            "raw.supported === true",
            "raw.binding_supported === true",
            "raw.observation_supported === true",
            "raw.reason_code",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, document)
        self.assertNotIn("detection", document)
        self.assertNotIn("ci-checks", document)

    def test_card_shows_candidates_target_auth_transport_head_sha_and_actions(self) -> None:
        card = function_block(self.script, "ciBindingCard")
        for needle in (
            '"CI 绑定与观测"',
            '"候选检查（本地检测，非观测证据）"',
            '"已观测检查"',
            '"认证 / 传输"',
            '"本地 HEAD"',
            '"观测 head SHA"',
            '"绑定目标"',
            '"期望检查名（绑定）"',
            '"缺失期望检查"',
            '"检查状态"',
            '"观测检查运行"',
            '"预览绑定"',
            "ciBindingCheckChips(document.candidate_check_names",
            "ciBindingObservedNode(document)",
            "ciBindingAuthState(document)",
            "ciBindingBlockerText(document)",
            "ciBindingCanBind(document)",
            "document.candidate_check_names",
            "document.expected_check_names",
            "ciBindingObservedNode(document)",
            "document.local_head_sha",
            "document.head_sha",
            "document.protected_branch",
            "document.repo",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, card)
        node = function_block(self.script, "ciBindingObservedNode")
        self.assertIn("document?.observed_checks", node)
        self.assertIn("document?.observed_check_names", node)
        self.assertIn("尚未观测到匹配的检查运行", node)
        self.assertIn("ciBindingConclusionText(check.conclusion)", node)

    def test_bind_is_gated_by_supported_transport_and_real_candidates(self) -> None:
        can_bind = function_block(self.script, "ciBindingCanBind")
        self.assertIn("document.supported", can_bind)
        self.assertIn("document.binding_supported", can_bind)
        self.assertIn("document.candidates.length > 0", can_bind)
        self.assertIn("unsupported_host", can_bind)
        self.assertIn("state_invalid", can_bind)
        card = function_block(self.script, "ciBindingCard")
        self.assertIn("const canBind = ciBindingCanBind(document)", card)
        self.assertIn("const candidateSection = canBind", card)
        blocker = function_block(self.script, "ciBindingBlockerText")
        for needle in (
            "CI 绑定接口暂不可用",
            "未检测到可绑定的 GitHub workflow job",
            "ciBindingHostBlocker(document)",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, blocker)
        host = function_block(self.script, "ciBindingHostBlocker")
        for needle in ("GitLab", "Gerrit", "不支持绑定观测"):
            with self.subTest(needle=needle):
                self.assertIn(needle, host)

    def test_auth_transport_and_errors_are_chinese_without_raw_codes(self) -> None:
        auth = function_block(self.script, "ciBindingAuthState")
        for needle in (
            "缺少只读凭据",
            "GitHub 拒绝只读凭据",
            "观测/传输错误",
            "只读传输已调用",
            "尚未验证",
            "后端注入只读 GitHub 凭据",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, auth)
        reasons = function_block(self.script, "ciBindingReasonText")
        for needle in (
            "auth_required",
            "auth_rejected",
            "token_provider_failed",
            "api_request_failed",
            "api_http_error",
            "evidence_mismatch",
            "需要后端注入只读 GitHub 凭据",
            "GitHub check-run API 返回错误",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, reasons)
        errors = function_block(self.script, "ciBindingErrorText")
        for code in (
            "ui.ci_binding.secret_material",
            "ui.ci_binding.unsupported_host",
            "ui.ci_binding.no_candidates",
            "ui.ci_binding.branch_mismatch",
            "ui.action.preview_required",
            "ui.action.preview_invalid",
        ):
            with self.subTest(code=code):
                self.assertIn(code, errors)
        for needle in ("error.message", "String(error)", "raw.message"):
            with self.subTest(no_raw_error=needle):
                self.assertNotIn(needle, errors)

    def test_preview_then_confirm_uses_token_without_accepting_credentials(self) -> None:
        preview = function_block(self.script, "previewCiBinding")
        self.assertIn("/actions/ci-binding", preview)
        self.assertIn("preview: true", preview)
        self.assertIn("workflow: candidate.workflow", preview)
        self.assertIn("job: candidate.job", preview)
        self.assertNotIn("expected_check_names", preview)
        self.assertNotIn("check_names:", preview)
        drawer = function_block(self.script, "openCiBindingPreviewDrawer")
        for needle in (
            '"预览 CI 绑定"',
            "只保存本地非 secret 绑定",
            "不会修改仓库、启用保护",
            "候选检查（仅本地检测，非观测证据）",
            "确认绑定",
            'id: "ci-binding-confirm"',
            "document.preview_token",
            "document.preview_expires_at",
            "openDrawer",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, drawer)
        self.assertNotIn("text: token", drawer)
        self.assertNotIn("type: \"password\"", drawer)
        confirm = function_block(self.script, "confirmCiBinding")
        self.assertIn("preview: false", confirm)
        self.assertIn("preview_token: token", confirm)
        self.assertIn("expected_check_names: array(binding.expected_check_names)", confirm)
        self.assertIn("已保存本地 CI 绑定", confirm)
        self.assertNotIn("保护已生效", confirm)

    def test_no_credential_inputs_branch_duplication_or_false_protection_claims(self) -> None:
        for name in (
            "ciBindingCard",
            "ciBindingObservedNode",
            "ciBindingReasonText",
            "ciBindingStatusMeta",
            "openCiBindingPreviewDrawer",
            "previewCiBinding",
            "confirmCiBinding",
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
        card = function_block(self.script, "ciBindingCard")
        self.assertIn("不代表分支保护、R2 或合并授权", card)
        self.assertNotIn("protected_branch", function_block(self.script, "previewCiBinding"))
        self.assertNotIn('type="password"', self.html)
        self.assertIn("ci-binding-card code", self.styles)
        self.assertIn("overflow-wrap: anywhere;", self.styles)

    def test_browser_and_fixture_cover_required_scenarios(self) -> None:
        fixture = FIXTURE.read_text(encoding="utf-8")
        spec = SPEC.read_text(encoding="utf-8")
        for needle in (
            "class FakeCiTransport",
            "class FakeEnvironmentAdminTransport",
            "--ci-auth",
            "--ci-mode",
            "--secrets",
            "BROWSER-APP-PRIVATE-KEY-MARKER",
            "BROWSER-CHECK-OUTPUT-MARKER",
            "ghs_ciSyncBrowserFixtureSecretInstallationToken",
        ):
            with self.subTest(fixture=needle):
                self.assertIn(needle, fixture)
        for needle in (
            "data-ci-binding-status",
            "data-ci-binding-can-bind",
            "ci-binding-preview-0",
            "ci-binding-confirm",
            "ci-binding-observe",
            "尚未观测到匹配的检查运行",
            "等待 GitHub 认证",
            "GitHub check-run API 返回错误",
            "未检测到可绑定的 GitHub workflow job",
            'not.toContainText("保护已生效")',
        ):
            with self.subTest(spec=needle):
                self.assertIn(needle, spec)
        self.assertIsNone(re.search(r'type="password"', self.html))


if __name__ == "__main__":
    unittest.main()
