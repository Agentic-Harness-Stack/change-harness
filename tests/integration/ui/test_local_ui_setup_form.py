"""Focused contract guards for the Local Console setup-plan form.

The setup form is frontend-only: it must build the secret-free plan the merged
``/actions/setup`` endpoint expects, preview before writing, bind the write to
the returned token, and keep all operator-only actions out of the browser.
"""

from __future__ import annotations

import copy
import http.client
import json
import re
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

import change_harness.local_ui.server as ui_server

ROOT = Path(__file__).resolve().parents[3]
ASSETS = Path(ui_server.ASSETS)
TOKEN = "ui-setup-form-token"
REPO_SLUG = "acme/setup-form"
HARNESS_SHA = "a" * 40
CONFIG = (
    "schema: change-harness/consumer/v0.1\n"
    f"repo: {REPO_SLUG}\n"
    "mode: shadow\n"
    "layout: lightweight\n"
    "autonomy: R2\n"
    "profile: consumer-r2\n"
)


def read(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def ui_plan() -> dict:
    return {
        "schema": "change-harness/setup-plan/v0.1",
        "repo": REPO_SLUG,
        "root_principal": "human:acme",
        "harness_sha": HARNESS_SHA,
        "profile": "consumer-r2",
        "base_ref_check": "base-ref",
        "required_checks": [
            "base-ref",
            "change-harness/verdict",
            "change-harness/root-approval",
        ],
        "test_command": "python -m pytest",
        "reviewers": [
            {
                "seat": "primary_reviewer",
                "owner": "acme",
                "agent": "primary",
                "principal": "agent:primary",
                "vendor": "v-primary",
                "model_family": "m-primary",
                "framework": "f-primary",
                "context": "c-primary",
                "execution": "command",
                "signing": "runtime",
            },
            {
                "seat": "adversarial_reviewer",
                "owner": "acme",
                "agent": "adversarial",
                "principal": "agent:adversarial",
                "vendor": "v-adversarial",
                "model_family": "m-adversarial",
                "framework": "f-adversarial",
                "context": "c-adversarial",
                "execution": "command",
                "signing": "runtime",
            },
            {
                "seat": "contracts_reviewer",
                "owner": "acme",
                "agent": "contracts",
                "principal": "agent:contracts",
                "vendor": "v-contracts",
                "model_family": "m-contracts",
                "framework": "f-contracts",
                "context": "c-contracts",
                "execution": "command",
                "signing": "runtime",
            },
        ],
    }


class SetupFormAssetContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.script = read("app.js")
        self.styles = read("styles.css")
        self.html = read("index.html")

    def test_form_covers_every_secret_free_setup_field(self) -> None:
        for field_id in (
            "setup-root-principal",
            "setup-harness-sha",
            "setup-branch",
            "setup-profile",
            "setup-target-risk",
            "setup-mode",
            "setup-base-ref",
            "setup-test-command",
            "setup-required-checks",
        ):
            self.assertIn(field_id, self.script)
        for field in ("owner", "agent", "principal", "vendor", "model_family", "framework", "context"):
            self.assertIn(f'["{field}",', self.script)
        for option in ("execution", "signing"):
            self.assertIn(f'setup-reviewer-${{index}}-{option}', self.script)
        self.assertIn("SETUP_EXECUTION_OPTIONS", self.script)
        self.assertIn("SETUP_SIGNING_OPTIONS", self.script)
        self.assertIn('"change-harness/setup-plan/v0.1"', self.script)
        self.assertIn("required_checks:", self.script)
        self.assertIn("reviewers: draft.reviewers.map", self.script)

    def test_form_has_no_secret_inputs_and_rejects_secret_like_values(self) -> None:
        start = self.script.index("function setupFormPanel(document) {")
        end = self.script.index("async function previewSetup(", start)
        self.assertNotIn('type: "password"', self.script[start:end])
        self.assertNotIn("<textarea", self.html)
        self.assertIn("SETUP_SECRET_PATTERNS", self.script)
        self.assertIn("PRIVATE KEY", self.script)
        self.assertIn("GHP_", self.script)
        self.assertIn("github_pat_", self.script)
        self.assertIn("password|passwd|token|secret|api[_-]?key", self.script)
        self.assertIn("浏览器不会提交私钥、App 私钥、令牌或密码", self.script)
        self.assertIn("setupHasSecret(draft)", self.script)

    def test_preview_then_confirmed_write_binds_the_preview_token(self) -> None:
        self.assertIn("/actions/setup", self.script)
        self.assertIn('body: JSON.stringify({ preview: true, force, plan })', self.script)
        self.assertIn("state.setupPreview = {", self.script)
        self.assertIn("preview.repoId !== repoId", self.script)
        self.assertIn("preview.token !== token", self.script)
        self.assertIn("preview.force !== force", self.script)
        self.assertIn("JSON.stringify(preview.plan) !== JSON.stringify(plan)", self.script)
        self.assertIn("preview_token: token", self.script)
        self.assertIn("preview: false", self.script)

    def test_partial_write_error_never_claims_nothing_was_written(self) -> None:
        self.assertIn("ui.setup.partial", self.script)
        self.assertIn("写入中断：部分候选文件可能已更新", self.script)
        self.assertIn("error.partial_write = body?.partial_write", self.script)
        self.assertIn("error.written = body?.written", self.script)
        self.assertIn("Array.isArray(written?.files) ? written.files : array(written?.written)", self.script)

    def test_overwrite_and_force_are_explicit(self) -> None:
        self.assertIn("允许覆盖已有候选文件（force）", self.script)
        self.assertIn("setup-force-warning", self.script)
        self.assertIn("确认覆盖并写入", self.script)
        self.assertIn("启用覆盖（force）", self.script)
        self.assertIn("已有候选文件", self.script)
        self.assertIn("forceWarning.hidden = !draft.force", self.script)

    def test_chinese_validation_and_server_error_states(self) -> None:
        for message in (
            "请先勾选确认",
            "harness SHA 必须是 40 位小写十六进制提交 SHA。",
            "必需检查必须包含 change-harness/verdict",
            "所选 assurance 的评审席字段或独立性配置无效",
            "预览已失效：确认令牌缺失或与当前计划不匹配",
            "写入被拒绝：已有候选文件",
            "无法连接本地服务。请确认终端中的 ch ui 仍在运行，然后重试。",
        ):
            with self.subTest(message=message):
                self.assertIn(message, self.script)

    def test_setup_ui_shows_the_true_release_gate_without_claiming_protection(self) -> None:
        self.assertIn("pptforge-live-deployment", self.script)
        self.assertIn("true_release=${SETUP_RELEASE_GATE.trueRelease}", self.script)
        self.assertIn("trueRelease: false", self.script)
        self.assertIn("不能声称已受保护", self.script)
        self.assertIn("不会触发 live 操作", self.script)
        status = json.loads((ROOT / "docs" / "releases" / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(status["stage"], "preview")
        self.assertFalse(status["true_release"])
        self.assertEqual(status["true_release_gate"], "pptforge-live-deployment")

    def test_setup_form_layout_is_responsive(self) -> None:
        self.assertIn(".setup-form-grid", self.styles)
        self.assertIn(".setup-seat-grid", self.styles)
        self.assertRegex(self.styles, r"@media \(max-width: 760px\)[\s\S]*\.setup-seat-grid")

    def test_required_controls_expose_required_semantics(self) -> None:
        self.assertIn("function setupRequiredMarker", self.script)
        self.assertIn('required: required ? "required" : null', self.script)
        self.assertIn('"aria-required": required ? "true" : "false"', self.script)
        self.assertIn('id: "setup-confirm"', self.script)
        self.assertIn('required: "required"', self.script)
        self.assertIn('attrs: { "aria-required": "true" }', self.script)
        self.assertIn('attrs: { "aria-required": "false" }', self.script)
        self.assertIn("required-indicator", self.script)
        self.assertIn("setup-required-note", self.script)
        self.assertIn('el("span", { class: "optional-indicator", text: "可选" })', self.script)

    def test_dangling_describedby_is_resolved_by_the_hint_id(self) -> None:
        self.assertIn('hintId: "setup-checks-hint"', self.script)
        self.assertIn('id: hintId', self.script)
        self.assertIn('input.setAttribute("aria-describedby", describedBy)', self.script)
        self.assertNotIn('attrs: { "aria-describedby": "setup-checks-hint" }', self.script)

    def test_field_errors_are_summarized_inline_and_focus_the_first_invalid_field(self) -> None:
        self.assertIn("function showSetupValidationSummary", self.script)
        self.assertIn("setup-error-list", self.script)
        self.assertIn("function applySetupValidationErrors", self.script)
        self.assertIn('control.setAttribute("aria-invalid", "true")', self.script)
        self.assertIn("function focusFirstSetupError", self.script)
        self.assertIn("control.focus({ preventScroll: true })", self.script)
        self.assertIn("setupFieldControl(error.id)", self.script)
        self.assertIn('`${error.id}-error`', self.script)

    def test_harness_sha_is_the_audited_harness_release_commit(self) -> None:
        self.assertIn("Change Harness 发行提交 SHA（审计版本）", self.script)
        self.assertIn("不是目标仓库 HEAD", self.script)
        self.assertIn("470e1acde88d98d232dc057356bd5a8f6381e967", self.script)
        self.assertIn("base-ref caller", self.script)

    def test_form_is_optional_and_scoped_to_step_one(self) -> None:
        self.assertIn("可选候选生成", self.script)
        self.assertIn("可选：生成接入候选文件", self.script)
        self.assertIn("保护分支沿用上方步骤 1 的同一个输入", self.script)
        self.assertIn("selected.id === \"prepare\" &&", self.script)
        self.assertIn('array(document.safe_actions).includes("setup")', self.script)
        self.assertIn("!setupReadOnly", self.script)
        self.assertNotIn("? setupFormPanel(document) : null,\n      el(", self.script)

    def test_protected_branch_has_one_primary_control(self) -> None:
        self.assertIn("function prepareBranchPanel", self.script)
        self.assertIn("function protectedBranchError", self.script)
        self.assertIn("function normalizedDraftBranch", self.script)
        self.assertIn("branch_default", self.script)
        self.assertIn('id: "prepare-branch-error"', self.script)
        self.assertIn('syncSharedBranchValue(draft.branch)', self.script)
        self.assertIn('id: "setup-branch-shared-value"', self.script)
        self.assertEqual(
            len(re.findall(r'setupTextField\(\s*"setup-branch"', self.script)), 1
        )
        self.assertIn("PROTECTED_BRANCH_ERROR", self.script)
        self.assertIn("保护分支无效", self.script)
        self.assertIn(
            'array(document.safe_actions).includes("scaffold")', self.script
        )

    def test_successful_write_shows_persistent_next_actions(self) -> None:
        for needle in (
            "候选文件已写入，保护尚未生效",
            "setupWriteResults[repoId] = {",
            "审阅并开 PR（评审交接）",
            "git status --short",
            "sed -n '1,160p' SETUP.md",
            "继续生成接入配置",
            "重新检查状态",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.script)

    def test_preview_and_write_auth_errors_use_the_fatal_recovery_path(self) -> None:
        self.assertIn('setFatalFromError(error, "无法预览接入计划")', self.script)
        self.assertIn('setFatalFromError(error, "无法写入接入候选文件")', self.script)
        self.assertIn("isAuthError(error)", self.script)

    def test_server_independence_conflict_is_surfaced_specifically(self) -> None:
        self.assertIn("reviewer plan reuses (vendor|model_family|framework|context)", self.script)
        self.assertIn("评审席的 ${labels[independence[1]]} 必须互不相同", self.script)
        self.assertIn("seenIndependence", self.script)
        self.assertIn("必须互不相同", self.script)

    def test_help_defines_reviewer_and_harness_terms(self) -> None:
        self.assertIn("接入表单术语", self.script)
        for term in (
            "Agent",
            "Principal",
            "供应商（vendor）",
            "模型族（model_family）",
            "框架（framework）",
            "上下文（context）",
            "Harness SHA",
        ):
            with self.subTest(term=term):
                self.assertIn(term, self.script)


class SetupFormApiContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        self.root.mkdir()
        (self.root / "change-harness.yaml").write_text(CONFIG, encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        state = Path(self.tmp.name) / "state"
        state.mkdir()
        self.server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=state / "workspace.json",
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

    def request(self, payload: dict) -> tuple[int, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request(
            "POST",
            f"/api/v1/repos/{self.repo_id}/actions/setup",
            body=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {TOKEN}",
                "Content-Type": "application/json",
                "Origin": self.origin,
            },
        )
        response = connection.getresponse()
        body = response.read()
        connection.close()
        return response.status, json.loads(body)

    def snapshot(self) -> dict[str, bytes]:
        return {
            path.relative_to(self.root).as_posix(): path.read_bytes()
            for path in sorted(self.root.rglob("*"))
            if path.is_file() and ".git" not in path.parts and not path.is_symlink()
        }

    def test_ui_shaped_plan_previews_read_only_then_writes_with_token(self) -> None:
        before = self.snapshot()
        status, preview = self.request({"preview": True, "force": False, "plan": ui_plan()})
        self.assertEqual(status, 200, preview)
        self.assertTrue(preview["preview"])
        self.assertFalse(preview["writes_repository"])
        self.assertIn("preview_token", preview)
        self.assertIn("policies/consumer.policy.json", preview["would_write"])
        self.assertIn("seats", preview["reviewers"])
        self.assertIn("root key custody/public key", preview["external_actions"])
        self.assertEqual(self.snapshot(), before)

        status, error = self.request({"preview": False, "force": False, "plan": ui_plan()})
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.action.preview_required")

        status, written = self.request(
            {
                "preview": False,
                "force": False,
                "plan": ui_plan(),
                "preview_token": preview["preview_token"],
            }
        )
        self.assertEqual(status, 200, written)
        self.assertTrue(written["writes_repository"])
        self.assertTrue((self.root / "policies" / "consumer.policy.json").is_file())
        self.assertTrue((self.root / "SETUP.md").is_file())

    def test_secret_like_values_are_refused_without_writing(self) -> None:
        before = self.snapshot()
        plan = copy.deepcopy(ui_plan())
        plan["reviewers"][0]["context"] = "-----BEGIN PRIVATE KEY-----"
        status, error = self.request({"preview": True, "force": False, "plan": plan})
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.setup.invalid")
        self.assertEqual(self.snapshot(), before)

    def test_token_is_bound_to_plan_and_force(self) -> None:
        plan = ui_plan()
        status, preview = self.request({"preview": True, "force": False, "plan": plan})
        self.assertEqual(status, 200, preview)
        token = preview["preview_token"]

        changed = copy.deepcopy(plan)
        changed["test_command"] = "python -m pytest -q"
        status, error = self.request(
            {"preview": False, "force": False, "plan": changed, "preview_token": token}
        )
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")

        status, error = self.request(
            {"preview": False, "force": True, "plan": plan, "preview_token": token}
        )
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")

        status, written = self.request(
            {"preview": False, "force": False, "plan": plan, "preview_token": token}
        )
        self.assertEqual(status, 200, written)

        status, preview = self.request({"preview": True, "force": False, "plan": plan})
        self.assertEqual(status, 200, preview)
        status, error = self.request(
            {
                "preview": False,
                "force": False,
                "plan": plan,
                "preview_token": preview["preview_token"],
            }
        )
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.setup.failed")

        status, preview = self.request({"preview": True, "force": True, "plan": plan})
        self.assertEqual(status, 200, preview)
        status, written = self.request(
            {
                "preview": False,
                "force": True,
                "plan": plan,
                "preview_token": preview["preview_token"],
            }
        )
        self.assertEqual(status, 200, written)
        self.assertTrue(written["written"])

    def test_overview_next_action_tracks_root_and_verify_phases(self) -> None:
        from change_harness.local_ui import api as local_api

        setup = {
            "current_phase": "root",
            "identity": {
                "apps": [{"status": "installed"}, {"status": "installed"}],
                "environment": {
                    "status": "synced",
                    "sync": {"last_sync": {"status": "synced"}},
                },
                "reviewers": {"ready": True},
            },
        }
        self.assertEqual(
            local_api._overview_next_action(setup, "in_progress")["label"],
            "下一步：完成 Root 与密钥",
        )
        setup["current_phase"] = "verify"
        self.assertEqual(
            local_api._overview_next_action(setup, "in_progress")["label"],
            "下一步：完成验证与保护检查",
        )

    def test_overview_surfaces_verify_blocker_instead_of_dead_end_cta(self) -> None:
        from change_harness.local_ui import api as local_api

        setup = {
            "current_phase": "verify",
            "progress": {
                "next_step": {
                    "task_id": "rules",
                    "title": "启用 required check",
                    "status": "blocked",
                    "detail": "规则集尚未启用或无法校验：需要授权；当前无需你复制命令或手工操作。",
                    "action": {"kind": "automation_pending"},
                }
            },
        }
        action = local_api._overview_next_action(setup, "in_progress")
        self.assertEqual(action["label"], "当前受阻：启用 required check")
        self.assertEqual(action["kind"], "inspect")
        self.assertEqual(action["button_label"], "查看阻塞详情")
        self.assertIn("无需你复制命令", action["detail"])


if __name__ == "__main__":
    unittest.main()
