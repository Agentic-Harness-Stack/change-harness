"""Frontend-only contract guards for no-CI verification guidance.

The backend ``GET /api/v1/repos/{repo_id}/ci-guidance`` endpoint may land in a
separate change, so these tests pin the browser-side contract: the exact read
path on Detection and Prepare, Chinese guidance states, candidate preview
without writes, truthful write gating, Gerrit unsupported handling, and the
no-protection claims. Browser behavior is covered by
``tests/ui/production/local-ci-guidance.spec.ts`` with fixture payloads from
``tests/ui/fixtures/ci-guidance.ts``.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import change_harness.local_ui.server as ui_server

ASSETS = Path(ui_server.ASSETS)
ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "tests" / "ui" / "fixtures" / "ci-guidance.ts"


def read(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def function_block(script: str, name: str) -> str:
    start = script.index(f"function {name}(")
    end = script.index("\n  function ", start + 1)
    return script[start:end]


class CiGuidanceAssetContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.script = read("app.js")
        self.styles = read("styles.css")
        self.html = read("index.html")

    def test_uses_the_frozen_ci_guidance_read_path_on_detection_and_setup(self) -> None:
        self.assertIn("`/api/v1/repos/${parsed.repoId}/ci-guidance`", self.script)
        self.assertGreaterEqual(
            self.script.count("optionalApi(`/api/v1/repos/${parsed.repoId}/ci-guidance`)"),
            2,
        )
        self.assertIn("renderDetection(document, fallbackRepo, ciGuidance)", self.script)
        self.assertIn("state.setupCiGuidance = ciGuidance", self.script)
        self.assertIn("!setupReadOnly", self.script)
        self.assertIn(
            "ciGuidanceCard(state.setupCiGuidance, setupVerificationDocument(document))",
            self.script,
        )

    def test_tolerates_absent_fields_and_unavailable_endpoint(self) -> None:
        document = function_block(self.script, "ciGuidanceDocument")
        for needle in (
            "raw.schema === \"change-harness/ui-error/v0.1\"",
            "available: false",
            "array(raw.existing_checks)",
            "ciGuidanceActions(raw.actions)",
            "typeof raw.platform",
            "typeof raw.reason",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, document)
        candidate = function_block(self.script, "ciGuidanceCandidate")
        for needle in (
            "value.path",
            "typeof value.content",
            "array(value.prerequisites)",
            "array(value.requires)",
            "value.write_supported === true",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, candidate)
        card = function_block(self.script, "ciGuidanceCard")
        self.assertIn("CI 验证指引暂不可用", card)
        self.assertIn("不会生成或写入工作流", card)

    def test_summary_copy_covers_existing_missing_and_unsupported_states(self) -> None:
        card = function_block(self.script, "ciGuidanceCard")
        for needle in (
            '"CI 验证"',
            '"已有 CI"',
            '"未发现 CI"',
            '"待绑定"',
            '"已有候选"',
            "待绑定/已有候选",
            '"不支持自动生成"',
            "外部 CI",
            "不提供生成按钮",
            "仅列出检测结果",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, card)
        labels = function_block(self.script, "ciGuidanceActionLabel")
        for label in (
            "生成推荐验证工作流",
            "使用外部 CI",
            "稍后配置",
            "预览推荐验证工作流",
        ):
            with self.subTest(label=label):
                self.assertIn(label, labels)

    def test_missing_without_tests_shows_r0_shadow_guidance_and_offers_no_workflow(self) -> None:
        card = function_block(self.script, "ciGuidanceCard")
        self.assertIn("可先 R0/shadow，R2 不启用", card)
        self.assertIn("ciGuidanceHasTest", self.script)
        self.assertIn("showGenerate = missing && testsReady && !unsupported", card)
        self.assertIn("if (showGenerate)", card)
        self.assertIn("if (candidate && testsReady && !unsupported)", card)
        has_test = function_block(self.script, "ciGuidanceHasTest")
        self.assertIn("verificationDocument(context)", has_test)
        self.assertIn("commands.test", has_test)
        self.assertIn("test_command", has_test)

    def test_gerrit_unsupported_never_offers_a_generate_button(self) -> None:
        card = function_block(self.script, "ciGuidanceCard")
        self.assertIn('platformKey === "gerrit"', card)
        self.assertIn('guidance.status === "unsupported"', card)
        self.assertIn("actions = [external, later]", card)
        unsupported_branch = card.split("} else if (unsupported) {", 1)[1].split("} else {", 1)[0]
        self.assertNotIn("generate", unsupported_branch)

    def test_candidate_preview_shows_path_full_yaml_prerequisites_requires_and_warning(self) -> None:
        preview = function_block(self.script, "openCiCandidatePreview")
        for needle in (
            "预览不会写入任何文件",
            "candidate.path",
            "candidate.content",
            "candidate.prerequisites",
            "candidate.requires",
            "完整 YAML 内容",
            "前置条件",
            "要求",
            "复制 YAML",
            "copyText(content, copyButton)",
            "pre",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, preview)
        for forbidden in (
            'type: "password"',
            "setup-root-principal",
            "setup-reviewer-",
            "setup-harness-sha",
            "private key",
            "密钥输入",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, preview)

    def test_write_action_requires_write_supported_and_backend_support(self) -> None:
        preview = function_block(self.script, "openCiCandidatePreview")
        self.assertIn("const canWrite = candidate.write_supported === true && Boolean(writeAction)", preview)
        self.assertIn("后端未提供写入动作", preview)
        self.assertIn("仅支持预览与复制", preview)
        resolver = function_block(self.script, "ciGuidanceWriteAction")
        self.assertIn('action.kind === "write"', resolver)
        self.assertIn("action.enabled", resolver)
        apply = function_block(self.script, "applyCiGuidanceWrite")
        self.assertIn("candidate.write_supported !== true", apply)
        self.assertIn('method: "POST"', apply)
        self.assertNotIn("protected_branch", apply)

    def test_guidance_never_claims_checks_passed_or_protection(self) -> None:
        for name in (
            "ciGuidanceCard",
            "ciGuidanceActionButton",
            "openCiCandidatePreview",
            "openCiExternalDrawer",
        ):
            with self.subTest(name=name):
                block = function_block(self.script, name)
                self.assertNotIn("保护已生效", block)
                self.assertNotIn("已通过", block)
                self.assertNotIn("全部通过", block)
                self.assertNotIn("stateBadge(", block)
        card = function_block(self.script, "ciGuidanceCard")
        self.assertNotIn('"ok"', card)
        self.assertIn("不代表检查已运行", card)

    def test_card_has_no_inputs_branch_controls_or_credential_fields(self) -> None:
        card = function_block(self.script, "ciGuidanceCard")
        for forbidden in (
            'type: "password"',
            "<input",
            "<textarea",
            "setup-branch",
            "setup-root-principal",
            "setup-reviewer-",
            "setup-harness-sha",
            "protected_branch",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, card)
        self.assertNotIn('type="password"', self.html)

    def test_card_exposes_accessible_status_and_disabled_actions(self) -> None:
        card = function_block(self.script, "ciGuidanceCard")
        self.assertIn('"aria-labelledby": "ci-guidance-title"', card)
        self.assertIn('role: "status"', card)
        self.assertIn('"aria-live": "polite"', card)
        button = function_block(self.script, "ciGuidanceActionButton")
        self.assertIn('"aria-disabled": String(disabled)', button)
        self.assertIn('disabled: disabled ? "disabled" : null', button)
        self.assertIn('type: "button"', button)

    def test_preview_drawer_handles_long_yaml_without_page_overflow(self) -> None:
        self.assertIn(".ci-candidate-yaml", self.styles)
        self.assertIn("overflow: auto;", self.styles)
        self.assertIn("max-width: 100%;", self.styles)
        self.assertIn("overflow-wrap: anywhere;", self.styles)

    def test_single_column_content_width_stays_880px(self) -> None:
        self.assertIn("grid-template-columns: minmax(0, 880px) var(--rail-width);", self.styles)
        self.assertRegex(self.styles, r"\.main\s*\{[^}]*max-width:\s*880px;")

    def test_prepare_keeps_one_branch_input_and_reuses_the_card(self) -> None:
        self.assertIn("!setupReadOnly", self.script)
        self.assertIn(
            "ciGuidanceCard(state.setupCiGuidance, setupVerificationDocument(document))",
            self.script,
        )
        self.assertEqual(
            len(re.findall(r'setupTextField\(\s*"setup-branch"', self.script)),
            1,
        )
        self.assertNotIn("ciGuidanceBranch", self.script)


class CiGuidanceFixtureContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = FIXTURE.read_text(encoding="utf-8")
        self.script = read("app.js")

    def test_fixtures_cover_every_required_scenario(self) -> None:
        for name in (
            "CI_GUIDANCE_EXISTING",
            "CI_GUIDANCE_MISSING_CANDIDATE",
            "CI_GUIDANCE_MISSING_NO_TESTS",
            "CI_GUIDANCE_GITLAB_PREREQUISITES",
            "CI_GUIDANCE_GERRIT_UNSUPPORTED",
        ):
            with self.subTest(name=name):
                self.assertIn(f"export const {name} =", self.fixture)
        for value in (
            'status: "existing"',
            'status: "missing"',
            'status: "unsupported"',
            'platform: "gitlab"',
            'platform: "gerrit"',
            'path: ".gitlab-ci.yml"',
            "prerequisites:",
            "requires:",
            "write_supported: false",
            "write_supported: true",
        ):
            with self.subTest(value=value):
                self.assertIn(value, self.fixture)

    def test_fixture_payloads_use_the_frozen_contract_fields(self) -> None:
        for field in (
            "schema:",
            "platform:",
            "status:",
            "existing_checks:",
            "candidate:",
            "actions:",
            "reason:",
        ):
            with self.subTest(field=field):
                self.assertIn(field, self.fixture)
        for field in (
            "candidate_id",
            "path: candidate.path",
            "content: candidate.content",
            "write_supported",
        ):
            with self.subTest(field=field):
                self.assertIn(field, self.script)
