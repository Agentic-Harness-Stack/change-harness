import {
  expect,
  expectNoHorizontalScroll,
  gotoLocalConsole,
  openLocalArea,
  startPythonFixture,
  test,
  type StartedFixture
} from "../fixtures/production";

const REPO = {
  repo_id: "r-progress",
  full_name: "acme/demo",
  display_name: "demo",
  remote_url: "https://github.com/acme/demo"
};

function setupDocument({
  label,
  rootStatus,
  protectionState
}: {
  label: string;
  rootStatus: "pending_verification" | "done";
  protectionState: "pending_verification" | "in_progress";
}) {
  return {
    schema: "change-harness/setup/v0.1",
    repo: REPO,
    classification: "enforce",
    current_phase: "root",
    current_task: rootStatus === "done" ? null : "root",
    phases: [
      {
        id: "prepare",
        title: "准备",
        status: "done",
        tasks: [
          { id: "detect", title: "检测仓库", why: "", status: "done", action: { kind: "none" }, detail: "已发现 change-harness.yaml" },
          { id: "profile", title: "验证配置", why: "", status: "done", action: { kind: "none" }, detail: "profiles/r2.json" },
          { id: "scaffold", title: "生成接入配置", why: "", status: "done", action: { kind: "none" }, detail: "0 个配置文件待生成" }
        ],
        task_progress: { total: 3, done: 3, pending_verification: 0, needs_operator: 0, blocked: 0, todo: 0, doing: 0 }
      },
      {
        id: "identity",
        title: "身份与凭据",
        status: "done",
        tasks: [
          { id: "apps", title: "安装两个 App", why: "", status: "done", action: { kind: "none" }, detail: "2/2 App(s)" },
          { id: "environment", title: "创建 admission 环境与密钥", why: "", status: "done", action: { kind: "none" }, detail: "远端环境通过" },
          { id: "reviewer_primary_reviewer", title: "主评审席", why: "", status: "done", action: { kind: "none" }, detail: "ready" }
        ],
        task_progress: { total: 3, done: 3, pending_verification: 0, needs_operator: 0, blocked: 0, todo: 0, doing: 0 }
      },
      {
        id: "root",
        title: "Root 与评审",
        status: rootStatus,
        tasks: [
          {
            id: "root",
            title: "完成 root 签名与验证",
            why: "Root 策略与签名文件已生成",
            status: rootStatus,
            action: rootStatus === "done" ? { kind: "none", label: "已完成" } : { kind: "refresh", label: "运行保护检查", action: "refresh" },
            detail: rootStatus === "done" ? "保护检查已确认。" : "Root 策略与签名文件已存在；等待保护检查确认签名与指纹。"
          }
        ],
        task_progress: { total: 1, done: rootStatus === "done" ? 1 : 0, pending_verification: rootStatus === "done" ? 0 : 1, needs_operator: 0, blocked: 0, todo: 0, doing: 0 }
      },
      {
        id: "verify",
        title: "验证",
        status: "todo",
        tasks: [
          { id: "rules", title: "应用 ruleset", why: "", status: "todo", action: { kind: "terminal", command: "ch consumer-apply apply" }, detail: "" }
        ],
        task_progress: { total: 1, done: 0, pending_verification: 0, needs_operator: 0, blocked: 0, todo: 1, doing: 0 }
      }
    ],
    progress: {
      counts: {
        total: 8,
        done: rootStatus === "done" ? 8 : 7,
        pending_verification: rootStatus === "done" ? 0 : 1,
        needs_operator: 0,
        blocked: 0,
        todo: rootStatus === "done" ? 0 : 0,
        doing: 0
      },
      configured: 8,
      remaining: rootStatus === "done" ? 0 : 1,
      label,
      summary: rootStatus === "done" ? "已完成 7 / 8 项；running protection refresh。" : "已完成 7 / 8 项；其中 1 项已配置、等待保护检查确认。",
      current_phase: "root",
      next_step: {
        phase_id: "root",
        task_id: "root",
        title: "完成 root 签名与验证",
        why: "Root 策略与签名文件已生成",
        detail: rootStatus === "done" ? "保护检查已确认。" : "Root 策略与签名文件已存在；等待保护检查确认签名与指纹。",
        status: rootStatus,
        action: rootStatus === "done" ? { kind: "none" } : { kind: "refresh", label: "运行保护检查", action: "refresh" }
      }
    },
    protection: {
      state: protectionState,
      display_state: protectionState,
      checks: {},
      snapshot: {}
    },
    identity: {},
    safe_actions: [],
    reconcile: {},
    plan_defaults: {}
  };
}

test.describe("setup progress clarity", () => {
  let fixture: StartedFixture;

  test.beforeEach(async () => {
    fixture = await startPythonFixture("local_ui_fixture.py", ["--scenario", "configured"]);
  });

  test.afterEach(async () => {
    await fixture?.stop();
  });

  test("real setup page shows the progress summary and phase counts", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    await openLocalArea(page, "setup");
    const progress = page.locator('[data-testid="setup-progress"]');
    await expect(progress).toBeVisible();
    await expect(progress).toContainText("当前进度");
    await expect(progress.locator('[role="progressbar"]')).toHaveAttribute("aria-valuetext", /已完成/);
    await expect(page.locator(".stepper .step small").first()).toContainText(/已完成|待开始/);
    await expectNoHorizontalScroll(page, "setup progress");
  });

  test("next action runs protection refresh in the UI and refreshes the page", async ({ page }) => {
    let refreshed = false;
    let refreshPosts = 0;
    await page.route("**/api/v1/repos/*/setup", (route) => {
      const doc = refreshed
        ? setupDocument({ label: "保护检查已运行", rootStatus: "done", protectionState: "in_progress" })
        : setupDocument({ label: "本地配置已写入，等待保护检查确认", rootStatus: "pending_verification", protectionState: "pending_verification" });
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(doc) });
    });
    await page.route("**/api/v1/repos/*/actions/protection/refresh", (route) => {
      refreshPosts += 1;
      refreshed = true;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ schema: "change-harness/ui-protection-refresh/v0.1", ok: true, protection: {}, snapshot: {} })
      });
    });

    await gotoLocalConsole(page, fixture.ready.url);
    await openLocalArea(page, "setup");
    await page.locator('.stepper .step[data-step="root"]').click();

    const progress = page.locator('[data-testid="setup-progress"]');
    await expect(progress).toContainText("本地配置已写入，等待保护检查确认");
    await expect(progress.locator(".setup-next")).toContainText("下一步");
    await expect(progress).toContainText("已配置，待保护检查");
    const refreshButton = progress.getByRole("button", { name: "运行保护检查", exact: true });
    await expect(refreshButton).toBeVisible();
    await refreshButton.click();

    await expect.poll(() => refreshPosts).toBe(1);
    await expect(progress).toContainText("保护检查已运行");
    await expect(page.locator("#drawer")).toBeHidden();
    await expectNoHorizontalScroll(page, "setup progress action");
  });
});
