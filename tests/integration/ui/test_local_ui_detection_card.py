"""Frontend-only contract guards for the repository detection card.

The backend detection endpoint may land after this frontend change, so these
tests pin the browser contract only: the exact read path, the Chinese card
fields, the truthful unavailable state, the single setup action, and the
absence of credential inputs. Browser behavior is covered by
``tests/ui/production/local-detection.spec.ts`` with a mocked detection
response.
"""

from __future__ import annotations

import unittest
from pathlib import Path

import change_harness.local_ui.server as ui_server

ASSETS = Path(ui_server.ASSETS)


def read(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def function_block(script: str, name: str) -> str:
    start = script.index(f"function {name}(")
    end = script.index("\n  function ", start + 1)
    return script[start:end]


class DetectionCardAssetContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.script = read("app.js")
        self.html = read("index.html")

    def test_uses_the_frozen_detection_read_path(self) -> None:
        self.assertIn("`/api/v1/repos/${parsed.repoId}/detection`", self.script)
        self.assertIn('"change-harness/repo-detection/v0.1"', self.script)
        self.assertIn('data-area="detection"', self.html)
        self.assertIn('detection: "检测"', self.script)

    def test_adding_a_repository_lands_on_detection(self) -> None:
        self.assertIn("navigate(`#/r/${result.repo.repo_id}/detection`)", self.script)

    def test_card_renders_every_contract_field_in_chinese(self) -> None:
        card = function_block(self.script, "detectionCard")
        for label in (
            "仓库",
            "路径",
            "来源",
            "托管平台",
            "可见性",
            "默认分支",
            "当前分支",
            "工作区",
            "语言",
            "测试命令",
            "CI 检查",
            "Change Harness",
            "Root",
            "评审席位",
            "App",
            "保护分支",
        ):
            with self.subTest(label=label):
                self.assertIn(f'"{label}"', card)
        for value in ("托管仓库", "本地代码", "公开", "私有", "有未提交改动", "工作区干净"):
            with self.subTest(value=value):
                self.assertIn(value, self.script)
        self.assertIn("未检测到 CI 检查", card)
        self.assertIn("未发现", function_block(self.script, "detectionAppsText"))

    def test_card_has_one_start_setup_action_and_no_credential_inputs(self) -> None:
        card = function_block(self.script, "detectionCard")
        self.assertEqual(card.count('text: "开始接入"'), 1)
        self.assertIn('class: "btn btn-primary"', card)
        self.assertIn("navigate(`#/r/${head.repo_id}/setup`)", card)
        for forbidden in (
            'type: "password"',
            "setup-root-principal",
            "setup-reviewer-",
            "setup-harness-sha",
            "<textarea",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, card)

    def test_protected_branch_stays_visible_and_read_only(self) -> None:
        card = function_block(self.script, "detectionCard")
        self.assertIn("detectionProtectedBranch(document)", card)
        self.assertIn("（默认；只读）", card)
        self.assertIn("（只读）", card)
        self.assertIn("protected_branch", card)

    def test_verification_config_card_is_reused_by_detection_and_prepare(self) -> None:
        card = function_block(self.script, "detectionCard")
        self.assertIn("verificationConfigCard(document)", card)
        self.assertIn("!setupReadOnly", self.script)
        self.assertIn(
            "verificationConfigCard(setupVerificationDocument(document), { compact: true })",
            self.script,
        )
        self.assertIn("function setupVerificationDocument", self.script)
        self.assertIn("state.setupDetection", self.script)
        self.assertIn("optionalApi(`/api/v1/repos/${parsed.repoId}/detection`)", self.script)
        block = function_block(self.script, "verificationConfigCard")
        self.assertIn('"验证配置（自动）"', block)
        for label in (
            "运行时",
            "依赖管理",
            "锁文件",
            "测试",
            "构建",
            "静态检查",
            "CI 矩阵",
            "CI 检查",
            "要求状态",
            "执行环境",
        ):
            with self.subTest(label=label):
                self.assertIn(f'"{label}"', block)
        for field in (
            "verification.runtime",
            "verification.dependency_manager",
            "verification.lockfiles",
            "commands.test",
            "commands.build",
            "commands.static",
            "verification.matrix",
            "verification.ci_checks",
            "verification.ready",
            "verification.reason",
        ):
            with self.subTest(field=field):
                self.assertIn(field, self.script)
        for value in ("pyproject", "CI", "config", "默认"):
            with self.subTest(value=value):
                self.assertIn(f'"{value}"', self.script)
        for state in ("自动检测", "配置未完成", "不兼容", "本地未托管"):
            with self.subTest(state=state):
                self.assertIn(f'"{state}"', self.script)
        self.assertNotIn('"需补充"', self.script)
        for needle in (
            '"配置检查"',
            '"使用检测到的 CI 命令"',
            '"配置 CI 绑定"',
            '"重新检查"',
            "verification?.missing",
            "verification.suggestions",
            "change_harness?.template_issues",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.script)

    def test_verification_missing_state_does_not_invent_python_or_pytest(self) -> None:
        block = function_block(self.script, "verificationConfigCard")
        model = function_block(self.script, "configurationCheckModel")
        self.assertIn("configurationCheckSection(document, configuration)", block)
        self.assertIn("verification_missing", model)
        self.assertIn("不会推测语言、依赖或测试命令", model)
        self.assertIn("可先 R0/shadow，R2 不启用", block)
        self.assertIn("不会在本机运行测试", block)
        self.assertNotIn("Python", block)
        self.assertNotIn("pytest", block)
        self.assertNotIn("验证要求待补充", block)

    def test_verification_advanced_details_are_collapsed_and_carry_sources(self) -> None:
        advanced = function_block(self.script, "verificationAdvanced")
        self.assertIn('"高级详情：来源与 digest"', advanced)
        self.assertIn('"details"', advanced)
        self.assertIn("运行时来源", advanced)
        self.assertIn("锁文件", advanced)
        self.assertIn("digest 未声明", advanced)
        self.assertNotIn("open:", advanced)

    def test_verification_readiness_and_reason_are_truthful(self) -> None:
        readiness = function_block(self.script, "verificationReadiness")
        self.assertIn("验证要求已就绪", readiness)
        self.assertIn("验证要求未就绪", readiness)
        self.assertIn("未提供原因", readiness)
        self.assertIn("verification.ready", readiness)
        self.assertIn("verification.reason", readiness)

    def test_verification_runner_states_are_truthful(self) -> None:
        runner = function_block(self.script, "verificationRunner")
        self.assertIn('status: "unbound"', runner)
        node = function_block(self.script, "verificationRunnerNode")
        for label in (
            "尚未绑定 runner",
            "runner 兼容",
            "runner 不兼容",
            "runner 状态未知",
        ):
            with self.subTest(label=label):
                self.assertIn(label, node)
        self.assertIn("未提供原因", node)
        self.assertNotIn("保护已生效", node)

    def test_verification_block_is_read_only_and_has_no_branch_control(self) -> None:
        block = function_block(self.script, "verificationConfigCard")
        for forbidden in (
            'type: "password"',
            "<input",
            "<textarea",
            "setup-branch",
            "开始接入",
            "setup-root-principal",
            "setup-reviewer-",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, block)
        self.assertIn("本页不会在本机运行测试", block)
        self.assertIn("不代表仓库已受保护", block)

    def test_configuration_check_lists_concrete_issues_and_truthful_actions(self) -> None:
        section = function_block(self.script, "configurationCheckSection")
        for needle in (
            '"配置检查"',
            '"使用检测到的 CI 命令"',
            '"配置 CI 绑定"',
            '"重新检查"',
            "未检测到可用的 CI 建议命令；不会自动编造命令",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, section)
        for label in ("测试命令仍为模板占位", "静态检查命令仍为模板占位", "执行环境尚未绑定 runner"):
            with self.subTest(label=label):
                self.assertIn(label, self.script)
        suggestions = function_block(self.script, "configurationSuggestionKinds")
        for needle in ("phases.static.command", "phases.tests.command", "phases.build.command"):
            with self.subTest(needle=needle):
                self.assertIn(needle, suggestions)
        drawer = function_block(self.script, "openCiSuggestionsDrawer")
        for needle in (
            '"使用检测到的 CI 命令"',
            "应用位置：",
            'kind.where',
            '"复制全部建议命令"',
            "本页不会直接写入仓库",
            "R2/真实保护",
            "模板占位未解决",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, drawer)
        binding_focus = function_block(self.script, "focusCiBindingCard")
        for needle in (
            'const card = $("ci-binding-card")',
            'const title = $("ci-binding-title")',
            "scrollIntoView",
            "focus",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, binding_focus)
        self.assertNotIn("openRunnerBindingDrawer", self.script)

    def test_placeholder_commands_never_render_as_valid_commands(self) -> None:
        command_node = function_block(self.script, "verificationCommandNode")
        self.assertIn("isPlaceholder(value)", command_node)
        self.assertIn('"模板占位，未验证"', command_node)
        test_command = function_block(self.script, "detectionTestCommandNode")
        self.assertIn("isPlaceholder(value)", test_command)
        self.assertIn('"模板占位，未验证"', test_command)
        safe = function_block(self.script, "safeSuggestionCommand")
        self.assertIn("isPlaceholder(command)", safe)
        self.assertIn("SETUP_SECRET_PATTERNS", safe)

    def test_template_placeholders_are_labeled_not_installed(self) -> None:
        apps = function_block(self.script, "detectionAppsText")
        self.assertIn("isPlaceholder", apps)
        self.assertIn("templateIssuesFor", apps)
        self.assertIn('"模板占位，未验证/未安装"', apps)
        root = function_block(self.script, "detectionRootText")
        self.assertIn("hasRootTemplateIssue", root)
        self.assertIn('"模板占位，未验证/未安装"', root)
        card = function_block(self.script, "detectionCard")
        self.assertIn("detectionRootText(changeHarness, document)", card)
        self.assertIn("detectionAppsText(changeHarness.apps, document)", card)
        self.assertIn('"模板占位，未验证/未安装"', card)

    def test_setup_preview_flow_explains_placeholder_blocking(self) -> None:
        for needle in (
            'text: "下一步：预览并生成接入配置"',
            '"预览并生成接入配置（仍有占位）"',
            "仍有 ${setupConfiguration.placeholderIssues.length} 项模板占位需要先解决",
            '"模板占位未解决，仍可预览将生成的配置"',
            "生成接入配置不会替换 profiles/change-harness.json 或 root/ 中的占位符",
            "R2/真实保护",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.script)

    def test_unavailable_state_is_truthful_and_retryable(self) -> None:
        unavailable = function_block(self.script, "renderDetectionUnavailable")
        self.assertIn('"检测暂不可用"', unavailable)
        self.assertIn('"重试检测"', unavailable)
        self.assertIn('onclick: () => route()', unavailable)
        self.assertIn("未推断保护状态", unavailable)
        self.assertIn('el("code", { text: "main" })', unavailable)
        self.assertNotIn('text: "开始接入"', unavailable)

    def test_detection_never_claims_protection(self) -> None:
        for name in ("detectionCard", "renderDetectionLoading", "renderDetectionUnavailable", "renderDetection"):
            with self.subTest(name=name):
                block = function_block(self.script, name)
                self.assertNotIn("保护已生效", block)
                self.assertNotIn("stateBadge(", block)
        self.assertIn("保护状态需另行确认", self.script)

    def test_loading_state_is_announced(self) -> None:
        loading = function_block(self.script, "renderDetectionLoading")
        self.assertIn('aria-busy": "true"', loading)
        self.assertIn("正在检测仓库", loading)
        self.assertIn("检测中", loading)


class ConfigurationGuidanceFixtureTests(unittest.TestCase):
    def test_browser_fixtures_cover_required_configuration_scenarios(self) -> None:
        repo_root = Path(__file__).resolve().parents[3]
        fixtures = (repo_root / "tests" / "ui" / "fixtures" / "verification.ts").read_text(
            encoding="utf-8"
        )
        for name in (
            "PPT_FORGE_PLACEHOLDER_DETECTION",
            "VERIFICATION_CLEAN_CONFIG",
            "VERIFICATION_MISSING_SUGGESTIONS",
            "ROOT_APPS_PLACEHOLDER_DETECTION",
        ):
            with self.subTest(name=name):
                self.assertIn(f"export const {name}", fixtures)
        for needle in (
            "REPLACE_WITH_TEST_COMMAND",
            "REPLACE_WITH_STATIC_COMMAND",
            "ruff check src tests && mypy src",
            "template_issues",
            "missing:",
            "suggestions:",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, fixtures)
        local_fixture = (
            repo_root / "tests" / "ui" / "fixtures" / "local_ui_fixture.py"
        ).read_text(encoding="utf-8")
        self.assertIn('"pptforge-placeholder"', local_fixture)
        self.assertIn("REPLACE_WITH_YOUR_ADJUDICATOR_SLUG", local_fixture)


if __name__ == "__main__":
    unittest.main()
