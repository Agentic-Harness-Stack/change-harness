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


if __name__ == "__main__":
    unittest.main()
