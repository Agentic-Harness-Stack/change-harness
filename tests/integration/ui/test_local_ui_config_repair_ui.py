"""Frontend contract guards for actionable config repair in the local UI.

These tests pin the browser-side wiring to the merged repair-plan and
repair-config action API: detection/setup read the repair plan, preview never
writes and shows exact before/after command replacements plus remaining manual
blockers, confirm uses the preview token and refreshes the page, no verified
suggestion disables the action with a Chinese reason, and the UI never accepts
secret/token inputs or claims protection.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import change_harness.local_ui.server as ui_server

ASSETS = Path(ui_server.ASSETS)
ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "tests" / "ui" / "fixtures" / "config_repair_ui_fixture.py"
SPEC = ROOT / "tests" / "ui" / "production" / "config-repair.spec.ts"


def read(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def function_block(script: str, name: str) -> str:
    start = script.index(f"function {name}(")
    if script[max(0, start - 6) : start] == "async ":
        start -= 6
    match = re.search(r"\n  (?:async )?function ", script[start + 1 :])
    end = start + 1 + match.start() if match else len(script)
    return script[start:end]


class ConfigRepairUiAssetContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.script = read("app.js")
        self.styles = read("styles.css")
        self.html = read("index.html")

    def test_detection_and_setup_read_repair_plan_and_refresh_after_success(self) -> None:
        self.assertGreaterEqual(
            self.script.count(
                "optionalApi(`/api/v1/repos/${parsed.repoId}/repair-plan`)"
            ),
            2,
        )
        self.assertIn(
            "state.repairPlanByRepo[parsed.repoId] = repairPlan", self.script
        )
        self.assertIn("currentRepairPlan(document)", self.script)
        self.assertIn(
            "configurationRepairNode(\n      repairPlan,\n      repairState,\n      repairError,\n      repairSuccess\n    )",
            self.script,
        )

        preview = function_block(self.script, "previewRepairConfig")
        for needle in (
            "/api/v1/repos/${repoId}/actions/repair-config",
            "JSON.stringify({ preview: true })",
            "openRepairConfigPreviewDrawer(repoId, document)",
            "repairErrorText(error)",
        ):
            with self.subTest(preview=needle):
                self.assertIn(needle, preview)
        self.assertNotIn("preview_token:", preview)
        self.assertNotIn("profile:", preview)
        self.assertIn("JSON.stringify({ preview: true })", preview)

        confirm = function_block(self.script, "confirmRepairConfig")
        for needle in (
            "/api/v1/repos/${repoId}/actions/repair-config",
            "JSON.stringify({ preview: false, preview_token: token })",
            "repairErrorText(error)",
            "await refreshCurrent()",
            "保护尚未生效",
            "state.repairSuccess[repoId]",
        ):
            with self.subTest(confirm=needle):
                self.assertIn(needle, confirm)
        self.assertIn("closeDrawer()", confirm)

    def test_repair_plan_normalization_and_disabled_reason_are_truthful(self) -> None:
        normalize = function_block(self.script, "repairPlanDocument")
        for needle in (
            'raw.schema !== "change-harness/ui-error/v0.1"',
            "raw.changes",
            "raw.remaining_manual_blockers",
            "raw.manual_blockers",
            "raw.confirmable === true",
            "raw.already_repaired === true",
            "raw.profile_blocked === true",
            "raw.preview_token",
            "raw.preview_expires_at",
            "command_kind",
            "before",
            "after",
        ):
            with self.subTest(normalize=needle):
                self.assertIn(needle, normalize)

        state = function_block(self.script, "repairPlanState")
        for needle in (
            "document.confirmable === true && document.changes.length > 0",
            'document.status === "no_changes"',
            'item.code === "missing_suggestion"',
            "未检测到已校验的 CI 建议命令",
            "不会自动编造命令",
            "没有需要自动替换的模板占位验证命令",
            "人工处理",
            "repairErrorText({ code: document.errorCode })",
        ):
            with self.subTest(state=needle):
                self.assertIn(needle, state)

        section = function_block(self.script, "configurationCheckSection")
        for needle in (
            'id: "repair-config-preview"',
            'text: "应用检测到的 CI 命令"',
            "disabled: repairState.canApply ? null : \"disabled\"",
            '"aria-describedby": repairState.canApply',
            "repair-config-disabled-reason",
            "previewRepairConfig(repoId, event.currentTarget)",
            "configurationRepairNode(",
        ):
            with self.subTest(section=needle):
                self.assertIn(needle, section)

    def test_preview_shows_exact_before_after_and_remaining_manual_blockers(self) -> None:
        node = function_block(self.script, "configurationRepairNode")
        for needle in (
            '"修复验证命令"',
            "只替换验证配置档案中精确占位的 phase 命令",
            "不修改 root/、App 或密钥",
            "document.changes",
            "repairField: change.field",
            "change.after",
            "root/apps.yaml 模板占位",
            "不会启用 R2/真实保护",
            "repair-config-error",
            "repair-config-success",
        ):
            with self.subTest(node=needle):
                self.assertIn(needle, node)

        drawer = function_block(self.script, "openRepairConfigPreviewDrawer")
        for needle in (
            '"预览修复验证命令"',
            "预览不会写入任何文件",
            "不会修改 root/、App、环境密钥或业务代码",
            "不会启用 R2/真实保护或声称保护生效",
            "plan.preview_token",
            "剩余人工阻塞项（不会自动修改）",
            "remaining_manual_blockers",
            "repairBlockerText(blocker)",
            "精确替换（前 → 后）",
            "repair-before",
            "repair-after",
            "repair-change",
            "profile",
            'id: "repair-config-confirm"',
            "plan.preview_expires_at",
            "canConfirm ? null : \"disabled\"",
            "confirmRepairConfig(repoId, token, confirm)",
            'class: "repair-blockers"',
            "确认令牌只对本次预览",
            "页面不会显示或接收令牌、私钥或密码",
        ):
            with self.subTest(drawer=needle):
                self.assertIn(needle, drawer)
        self.assertNotIn("text: token", drawer)
        self.assertNotIn("text: previewToken", drawer)
        self.assertNotIn("protected", drawer.lower().replace("protected_branch", ""))

        blockers = function_block(self.script, "repairBlockerText")
        for needle in (
            "template_placeholder",
            "root/apps.yaml",
            "App 条目仍是模板占位",
            "自动修复不会修改该文件",
            "secret_like_content",
            "不会显示具体值",
            "missing_suggestion",
            "不会自动编造命令",
            "placeholder_only",
            "只替换精确占位",
            "manual_placeholder",
            "phase 命令占位",
        ):
            with self.subTest(blocker=needle):
                self.assertIn(needle, blockers)

    def test_errors_are_chinese_without_raw_codes_and_never_claim_protection(self) -> None:
        errors = function_block(self.script, "repairErrorText")
        for code in (
            "ui.repair.invalid_config",
            "ui.repair.invalid_profile",
            "ui.repair.invalid_profile_path",
            "ui.repair.unsupported_profile",
            "ui.repair.profile_missing",
            "ui.repair.detection_failed",
            "ui.repair.invalid_preview",
            "ui.repair.secret_material",
            "ui.repair.blocked",
            "ui.repair.write_failed",
            "ui.repair.failed",
            "ui.action.preview_required",
            "ui.action.preview_invalid",
            "ui.action.unsafe_path",
        ):
            with self.subTest(code=code):
                self.assertIn(code, errors)
        for needle in ("error.message", "String(error)", "raw.message"):
            with self.subTest(no_raw_error=needle):
                self.assertNotIn(needle, errors)

        names = (
            "configurationCheckSection",
            "configurationRepairNode",
            "openRepairConfigPreviewDrawer",
            "previewRepairConfig",
            "confirmRepairConfig",
            "repairPlanDocument",
            "repairPlanState",
            "repairBlockerText",
            "repairErrorText",
        )
        for name in names:
            block = function_block(self.script, name)
            for forbidden in (
                "保护已生效",
                "已受保护",
                "已通过",
                "全部通过",
                "stateBadge(",
                'type: "password"',
                "<input",
                "<textarea",
                "<select",
                "setup-branch",
            ):
                with self.subTest(name=name, forbidden=forbidden):
                    self.assertNotIn(forbidden, block)
        self.assertNotIn('type="password"', self.html)
        self.assertIn(".repair-change", self.styles)
        self.assertIn(".repair-blockers", self.styles)
        self.assertIn("overflow-wrap: anywhere;", self.styles)

    def test_chinese_layout_has_no_raw_secret_or_token_inputs(self) -> None:
        drawer = function_block(self.script, "openRepairConfigPreviewDrawer")
        self.assertNotIn("preview_token:", drawer)
        self.assertNotIn("type: \"password\"", drawer)
        confirm = function_block(self.script, "confirmRepairConfig")
        self.assertIn("preview_token: token", confirm)
        self.assertIn("页面不会显示或接收令牌、私钥或密码", self.script)
        self.assertIn("不修改 root/、App 或密钥", self.script)
        self.assertIn('text: "应用检测到的 CI 命令"', self.script)
        self.assertIn("修复验证命令", self.script)

    def test_fixture_and_browser_spec_cover_required_scenarios(self) -> None:
        fixture = FIXTURE.read_text(encoding="utf-8")
        for needle in (
            "def prepare_checkout",
            "REPLACE_WITH_STATIC_COMMAND",
            "REPLACE_WITH_TEST_COMMAND",
            "REPLACE_WITH_YOUR_ADJUDICATOR_SLUG",
            'write(root / "root" / "lightweight-policy.json"',
            'write(root / "root" / "authority.yaml"',
            'write(root / "root" / "trustees.yaml"',
            'write(root / "root" / "apps.yaml"',
            "config-repair-browser-fixture-token",
            "no-suggestion",
            "create_server",
            "profile_path",
        ):
            with self.subTest(fixture=needle):
                self.assertIn(needle, fixture)
        # The fixture must include a ready scenario with verified CI commands
        # and a blocked scenario without them.
        for needle in (
            "python -m ruff check src tests",
            "python -m pytest",
            "choices=(\"ready\", \"no-suggestion\")",
            "ready",
        ):
            with self.subTest(fixture=needle):
                self.assertIn(needle, fixture)

        spec = SPEC.read_text(encoding="utf-8")
        for needle in (
            "data-repair-state",
            "data-repair-confirmable",
            "repair-config-preview",
            "repair-config-confirm",
            "预览修复验证命令",
            "REPLACE_WITH_STATIC_COMMAND",
            "REPLACE_WITH_TEST_COMMAND",
            "python -m ruff check src tests",
            "python -m pytest",
            "剩余人工阻塞项（不会自动修改）",
            "root/apps.yaml",
            "root/lightweight-policy.json",
            "root/authority.yaml",
            "root/trustees.yaml",
            "readFileSync(profile",
            "rootFiles(fixture)",
            "未检测到已校验的 CI 建议命令",
            "不会自动编造命令",
            "预览令牌无效、已过期或修复计划已变化",
            "preview_token",
            "not.toContainText(\"已受保护\")",
            "not.toContainText(\"保护已生效\")",
        ):
            with self.subTest(spec=needle):
                self.assertIn(needle, spec)


if __name__ == "__main__":
    unittest.main()
