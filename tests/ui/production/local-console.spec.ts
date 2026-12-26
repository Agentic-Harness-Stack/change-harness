import {
  LOCAL_AREAS,
  expect,
  expectNoHorizontalScroll,
  expectNoSeriousAxeViolations,
  gotoLocalConsole,
  localSessionToken,
  openLocalArea,
  openLocalOverview,
  openLocalView,
  setViewport,
  startPythonFixture,
  test,
  type StartedFixture
} from "../fixtures/production";
import { PPT_FORGE_PLACEHOLDER_DETECTION, VERIFICATION_DETECTION } from "../fixtures/verification";
import type { Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

let fixture: StartedFixture;

const SETUP_TEXT_FIELDS = [
  "setup-root-principal",
  "setup-harness-sha",
  "setup-branch",
  "setup-profile",
  "setup-base-ref",
  "setup-test-command",
  "setup-required-checks"
] as const;

const HARNESS_SHA = "470e1acde88d98d232dc057356bd5a8f6381e967";

async function revealSetupForm(page: Page): Promise<void> {
  await openLocalArea(page, "setup");
  await page.locator(".stepper .step").first().click();
  await expect(page.locator("#setup-candidate-advanced")).toBeVisible();
  await page.locator("#setup-candidate-advanced > summary").click();
  await expect(page.locator("#setup-plan-form")).toBeVisible();
}

async function fillSetupForm(page: Page): Promise<void> {
  await page.locator("#setup-harness-sha").fill(HARNESS_SHA);
  const seats = ["primary", "adversarial", "contracts"] as const;
  for (const [index, seat] of seats.entries()) {
    await page.locator(`#setup-reviewer-${index}-agent`).fill(`agent-${seat}`);
    await page.locator(`#setup-reviewer-${index}-principal`).fill(`agent:${seat}`);
    await page.locator(`#setup-reviewer-${index}-vendor`).fill(`vendor-${seat}`);
    await page.locator(`#setup-reviewer-${index}-model_family`).fill(`model-${seat}`);
    await page.locator(`#setup-reviewer-${index}-framework`).fill(`framework-${seat}`);
    await page.locator(`#setup-reviewer-${index}-context`).fill(`context-${seat}`);
  }
  await page.locator("#setup-confirm").check();
}

test.beforeAll(async () => {
  fixture = await startPythonFixture("local_ui_fixture.py", ["--scenario", "configured"]);
});

test.afterAll(async () => {
  await fixture?.stop();
});

test.describe("real local console", () => {
  test("renders the overview from the real local API", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);

    await expect(page.locator("#context-kicker")).toHaveText("仓库");
    await expect(page.locator("#context-title")).toHaveText("acme/demo");
    await expect(page.locator("#context-status")).toHaveText("配置中");
    await expect(page.locator("#context-meta")).toContainText("本地检出");

    const overview = page.locator("#view");
    await expect(overview.locator(".hero h2")).toHaveText("接入尚未完成，保护尚未生效");
    await expect(overview.locator(".hero .status-pill")).toHaveText("配置中");
    await expect(overview.locator(".blocker-list > li")).toHaveCount(3);
    await expect(overview.locator(".summary-card")).toHaveCount(3);
    await expect(overview.locator(".repo-meta")).toHaveText("本地检出：repo");
    await expect(overview).toContainText("0/6 项信任材料已就绪");
    await expect(overview).not.toContainText("凭据元数据");
    await expect(
      overview.getByRole("button", { name: "下一步：完成接入准备", exact: true })
    ).toBeVisible();
    await expect(page.getByRole("button", { name: "下一步：完成接入准备", exact: true })).toHaveCount(1);

    await expectNoHorizontalScroll(page, "local overview");
  });

  test("keyboard walkthrough reaches skip link, setup steps, and evidence actions", async ({
    page
  }) => {
    await gotoLocalConsole(page, fixture.ready.url);

    await page.keyboard.press("Tab");
    await expect
      .poll(() => page.evaluate(() => document.activeElement?.textContent?.trim() || ""))
      .toBe("跳到主要内容");
    await page.keyboard.press("Enter");
    await expect(page.locator("#view .hero")).toBeVisible();
    await expect(page.locator("h1")).toHaveCount(1);

    await openLocalArea(page, "setup");
    await page.locator(".stepper .step").nth(1).focus();
    await page.keyboard.press("Enter");
    await expect(page.locator(".step-panel")).toContainText("身份与凭据");

    await openLocalArea(page, "evidence");
    await page
      .locator(".evidence-row:not(.head)")
      .first()
      .getByRole("button", { name: /查看/ })
      .focus();
    await page.keyboard.press("Enter");
    await expect(page.locator("#drawer")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.locator("#drawer")).toBeHidden();
  });

  test("exposes a screen-reader-usable accessibility tree", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    const client = await page.context().newCDPSession(page);
    const { nodes } = await client.send("Accessibility.getFullAXTree");
    const live = (
      nodes as Array<{ ignored?: boolean; role?: { value?: string }; name?: { value?: string } }>
    ).filter((node) => !node.ignored);
    const names = live.map((node) => node.name?.value).filter(Boolean) as string[];
    expect(names).toContain("跳到主要内容");
    expect(names).toContain("接入尚未完成，保护尚未生效");
    expect(names).toContain("下一步：完成接入准备");
    expect(names).toContain("查看证据");
    expect(names).toContain("概览");
    const controls = live.filter((node) => ["button", "link"].includes(node.role?.value || ""));
    expect(controls.length).toBeGreaterThan(5);
    expect(controls.every((node) => Boolean(node.name?.value))).toBe(true);
  });

  test("drives the setup stepper", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    await openLocalArea(page, "setup");

    const steps = page.locator(".stepper .step");
    await expect(steps).toHaveCount(4);
    await expect(page.locator(".step-panel")).toHaveCount(1);
    await expect(page.locator(".step-panel")).not.toContainText("页面只接收云 API key");

    await steps.nth(1).click();
    await expect(page.locator(".step-panel")).toContainText("页面只接收云 API key");

    await steps.nth(3).click();
    await expect(page.locator(".step-panel h2")).toHaveText("验证");
    await expect(page.locator(".step-panel")).toContainText("启用 required check");
    await expect(page.locator('input[type="password"], textarea')).toHaveCount(0);
  });

  test("shows detected C0 approval mode on the identity step without raw errors", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    await openLocalArea(page, "setup");
    await page.locator(".stepper .step").nth(1).click();

    const card = page.locator(".c0-approval-card");
    await expect(card).toBeVisible();
    await expect(card).toContainText("C0 审批方式");
    await expect(card).toContainText("启用前要求");
    await expect(card).not.toContainText("could not be read");
    await expect(card).not.toContainText("reviewer assurance");

    for (const [width, height] of [
      [1440, 1024],
      [1280, 800]
    ] as const) {
      await setViewport(page, width, height);
      await expectNoHorizontalScroll(page, `C0 approval card at ${width}x${height}`);
      await expectNoSeriousAxeViolations(page, `C0 approval card at ${width}x${height}`);
    }

    await page.emulateMedia({ colorScheme: "dark" });
    await setViewport(page, 1280, 800);
    await expectNoHorizontalScroll(page, "C0 approval card dark at 1280x800");
    await expectNoSeriousAxeViolations(page, "C0 approval card dark");
  });

  test("shows pending root approvals as an overview summary and detailed Root step", async ({ page }) => {
    await page.route("**/api/v1/repos/*/root-approvals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          schema: "change-harness/root-approvals/v0.1",
          state: "pending",
          available: true,
          pending: [
            {
              pr: 42,
              title: "Update deploy",
              state: "awaiting-root-approval",
              base_sha: "1".repeat(40),
              head_sha: "2".repeat(40),
              c0_paths: ["ops/deploy.yaml"],
              approve_command: "ch root approve 42",
              preview_command: "ch root approve 42 --dry-run",
              pr_url: "https://github.com/acme/demo/pull/42"
            }
          ],
          next_action: {
            note: "需要本机离线 root 私钥并完成终端确认；页面不会执行签名或上传。"
          },
          note: "UI 只读列出等待 root 审批的变更 PR，不接收 root 密钥或口令。"
        })
      })
    );

    await gotoLocalConsole(page, fixture.ready.url);
    const summary = page.locator("#root-approvals-summary");
    await expect(summary).toBeVisible();
    await expect(summary).toContainText("有 1 个变更等待所有者批准");
    await expect(summary).not.toContainText("C0 路径");
    await summary.getByRole("button", { name: "查看 Root 审批步骤", exact: true }).click();

    const card = page.locator("#root-approvals-card");
    await expect(card).toBeVisible();
    await expect(card).toContainText("等待所有者批准的变更");
    await expect(card).toContainText("#42 · Update deploy");
    await expect(card).toContainText("涉及路径：ops/deploy.yaml");
    await expect(card).not.toContainText("C0 路径");
    await expect(card).toContainText("ch root approve 42");

    for (const [width, height] of [
      [1440, 1024],
      [1280, 800]
    ] as const) {
      await setViewport(page, width, height);
      await expectNoHorizontalScroll(page, `Root approvals at ${width}x${height}`);
      await expectNoSeriousAxeViolations(page, `Root approvals at ${width}x${height}`);
    }

    await page.emulateMedia({ colorScheme: "dark" });
    await setViewport(page, 1280, 800);
    await expectNoHorizontalScroll(page, "Root approvals dark at 1280x800");
    await expectNoSeriousAxeViolations(page, "Root approvals dark");
  });

  test("setup form exposes required semantics, blocks empty submit, and previews without writing", async ({
    page
  }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    await revealSetupForm(page);

    for (const id of SETUP_TEXT_FIELDS) {
      const control = page.locator(`#${id}`);
      await expect(control).toHaveAttribute("required", "required");
      await expect(control).toHaveAttribute("aria-required", "true");
    }
    for (const index of [0, 1, 2]) {
      for (const field of ["agent", "principal"]) {
        const control = page.locator(`#setup-reviewer-${index}-${field}`);
        await expect(control).toHaveAttribute("required", "required");
        await expect(control).toHaveAttribute("aria-required", "true");
      }
      for (const field of ["vendor", "model_family", "framework", "context"]) {
        const control = page.locator(`#setup-reviewer-${index}-${field}`);
        await expect(control).not.toHaveAttribute("required", "required");
        await expect(control).toHaveAttribute("aria-required", "false");
      }
      await expect(page.locator(`#setup-reviewer-${index}-execution`)).toHaveAttribute(
        "aria-required",
        "false"
      );
      await expect(page.locator(`#setup-reviewer-${index}-signing`)).toHaveAttribute(
        "aria-required",
        "false"
      );
    }
    await expect(page.locator("#setup-confirm")).toHaveAttribute("required", "required");
    await expect(page.locator("#setup-confirm")).toHaveAttribute("aria-required", "true");
    await expect(page.locator("#setup-force")).not.toHaveAttribute("required", "required");
    await expect(page.locator("#setup-force")).toHaveAttribute("aria-required", "false");
    expect(await page.locator(".required-indicator").count()).toBeGreaterThan(0);

    const requests: string[] = [];
    page.on("request", (request) => {
      if (request.url().includes("/actions/setup")) requests.push(request.postData() ?? "");
    });

    await page.getByRole("button", { name: "预览候选文件", exact: true }).click();
    await expect(page.locator("#setup-form-error")).toBeVisible();
    await expect(page.locator("#setup-form-error")).toContainText("请修正以下");
    await expect(page.locator("#setup-harness-sha")).toHaveAttribute("aria-invalid", "true");
    await expect(page.locator("#setup-harness-sha")).toBeFocused();
    expect(requests, "an empty setup form must not send a preview request").toEqual([]);

    await fillSetupForm(page);
    await page.getByRole("button", { name: "预览候选文件", exact: true }).click();
    await expect(page.locator("#drawer")).toBeVisible();
    await expect(page.locator("#drawer-title")).toHaveText("预览接入计划");
    expect(requests).toHaveLength(1);
    const preview = JSON.parse(requests[0]) as {
      preview: boolean;
      plan: { harness_sha: string };
    };
    expect(preview.preview).toBe(true);
    expect(preview.plan.harness_sha).toBe(HARNESS_SHA);
    expect(
      requests.some((body) => body.includes('"preview":false')),
      "preview must not issue a setup write"
    ).toBe(false);

    await page.keyboard.press("Escape");
    await expect(page.locator("#drawer")).toBeHidden();
  });

  test("protected branch is one editable Prepare field shared by scaffold and candidate previews", async ({
    page
  }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    await revealSetupForm(page);

    const branchFields = page.getByLabel(/保护分支（base branch）/);
    await expect(branchFields).toHaveCount(1);
    await expect(page.locator("#setup-branch")).toHaveValue("main");

    await page.locator("#setup-branch").fill("release/2.0");
    await expect(page.locator("#setup-branch-shared-value")).toHaveText("release/2.0");

    const root = String(fixture.ready.root ?? "");
    const configPath = path.join(root, "change-harness.yaml");
    const before = readFileSync(configPath, "utf8");
    const scaffoldBodies: string[] = [];
    page.on("request", (request) => {
      if (request.method() === "POST" && request.url().includes("/actions/scaffold")) {
        scaffoldBodies.push(request.postData() ?? "");
      }
    });

    await page.getByRole("button", { name: "预览并生成接入配置", exact: true }).first().click();
    await expect(page.locator("#drawer")).toBeVisible();
    await expect(page.locator("#drawer")).toContainText("保护分支");
    await expect(page.locator("#drawer")).toContainText("release/2.0");
    expect(scaffoldBodies).toHaveLength(1);
    expect(JSON.parse(scaffoldBodies[0])).toMatchObject({
      preview: true,
      branch: "release/2.0"
    });
    expect(
      readFileSync(configPath, "utf8"),
      "scaffold preview must not write change-harness.yaml"
    ).toBe(before);
    await page.keyboard.press("Escape");
    await expect(page.locator("#drawer")).toBeHidden();

    const setupBodies: string[] = [];
    page.on("request", (request) => {
      if (request.method() === "POST" && request.url().includes("/actions/setup")) {
        setupBodies.push(request.postData() ?? "");
      }
    });
    await fillSetupForm(page);
    await page.getByRole("button", { name: "预览候选文件", exact: true }).click();
    await expect(page.locator("#drawer")).toBeVisible();
    expect(setupBodies).toHaveLength(1);
    expect(JSON.parse(setupBodies[0]).plan.branch).toBe("release/2.0");
    expect(
      JSON.parse(setupBodies[0]).preview,
      "candidate preview must not issue a write"
    ).toBe(true);
    await page.keyboard.press("Escape");
    await expect(page.locator("#drawer")).toBeHidden();
  });

  test("Prepare shows one read-only automatic verification configuration card", async ({
    page
  }) => {
    await page.route("**/api/v1/repos/*/detection", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(VERIFICATION_DETECTION)
      })
    );
    await gotoLocalConsole(page, fixture.ready.url);
    await revealSetupForm(page);

    const card = page.locator(".verification-config-card");
    await expect(card).toBeVisible();
    await expect(
      card.getByRole("heading", { name: "验证配置（自动）", exact: true })
    ).toBeVisible();
    await expect(card.getByText("自动检测", { exact: true })).toBeVisible();
    await expect(card).toContainText("尚未绑定 runner");
    await expect(card.locator("input, textarea, select")).toHaveCount(0);
    await expect(page.locator("#setup-branch")).toHaveCount(1);
    await expect(page.locator('input[id*="branch"], select[id*="branch"]')).toHaveCount(1);
    await expect(card.locator("details.verification-advanced")).not.toHaveAttribute("open");
    await expectNoHorizontalScroll(page, "Prepare verification configuration card");
    await expectNoSeriousAxeViolations(page, "Prepare verification configuration card");
  });

  test("Prepare keeps preview flow but labels placeholder issues truthfully", async ({ page }) => {
    await page.route("**/api/v1/repos/*/detection", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(PPT_FORGE_PLACEHOLDER_DETECTION)
      })
    );
    await gotoLocalConsole(page, fixture.ready.url);
    await openLocalArea(page, "setup");
    await page.locator(".stepper .step").first().click();

    const card = page.locator(".verification-config-card");
    await expect(card.getByRole("heading", { name: "配置检查", exact: true })).toBeVisible();
    await expect(card.locator(".configuration-check-list")).toContainText("REPLACE_WITH_TEST_COMMAND");
    await expect(card.locator(".configuration-check-list")).toContainText("模板占位，未验证/未安装");
    await expect(card.getByText("配置未完成", { exact: true })).toBeVisible();

    const nextAction = page.locator(".callout.next-action");
    await expect(nextAction).toContainText("下一步：预览并生成接入配置");
    await expect(nextAction).toContainText("仍有模板占位或配置检查未通过");
    await expect(nextAction).toContainText("R2/真实保护");
    const previewButton = nextAction.getByRole("button", {
      name: "预览并生成接入配置（仍有占位）",
      exact: true
    });
    await expect(previewButton).toBeVisible();

    const scaffoldBodies: string[] = [];
    page.on("request", (request) => {
      if (request.method() === "POST" && request.url().includes("/actions/scaffold")) {
        scaffoldBodies.push(request.postData() ?? "");
      }
    });
    await previewButton.click();
    await expect(page.locator("#drawer")).toBeVisible();
    await expect(page.locator("#drawer-title")).toHaveText("确认接入配置");
    const drawer = page.locator("#drawer");
    await expect(drawer).toContainText("模板占位未解决，仍可预览将生成的配置");
    await expect(drawer).toContainText("生成接入配置不会替换");
    await expect(drawer).toContainText("R2/真实保护");
    await expect(drawer).toContainText("仍待解决（占位）");
    await expect(drawer).toContainText("REPLACE_WITH_TEST_COMMAND");
    expect(scaffoldBodies).toHaveLength(1);
    expect(JSON.parse(scaffoldBodies[0]).preview).toBe(true);
    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();
    await expectNoHorizontalScroll(page, "Prepare placeholder configuration check");
    await expectNoSeriousAxeViolations(page, "Prepare placeholder configuration check");
  });

  test("setup form has no overflow or serious axe violations in light and dark at 1280 and 1440", async ({
    page
  }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    await revealSetupForm(page);

    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme });
      for (const viewport of [
        { width: 1280, height: 800 },
        { width: 1440, height: 1024 }
      ] as const) {
        await setViewport(page, viewport.width, viewport.height);
        const label = `${colorScheme} setup form at ${viewport.width}x${viewport.height}`;
        await expectNoHorizontalScroll(page, label);
        expect(
          await page
            .locator("#setup-plan-form")
            .evaluate((node) => node.scrollWidth - node.clientWidth),
          `${label} form-level overflow`
        ).toBeLessThanOrEqual(0);
        await expectNoSeriousAxeViolations(page, label);
      }
    }
  });

  test("partial setup write reports written files and never claims nothing was written", async ({
    page,
    consoleErrors
  }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    await revealSetupForm(page);
    await fillSetupForm(page);

    let wrote = false;
    await page.route("**/actions/setup", async (route) => {
      const body = JSON.parse(route.request().postData() ?? "{}");
      if (body.preview !== false) {
        await route.continue();
        return;
      }
      wrote = true;
      await route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({
          error: {
            code: "ui.setup.partial",
            message: "partial setup write"
          },
          partial_write: true,
          written: ["change-harness.candidate.yaml", "ruleset.candidate.json"],
          writes_repository: true
        })
      });
    });

    await page.getByRole("button", { name: "预览候选文件", exact: true }).click();
    await expect(page.locator("#drawer")).toBeVisible();
    await page.getByRole("button", { name: "确认写入", exact: true }).click();

    expect(wrote).toBe(true);
    await expect(page.locator("#setup-form-error")).toContainText("写入中断");
    await expect(page.locator("#setup-form-error")).toContainText(
      "change-harness.candidate.yaml"
    );
    await expect(page.locator("#setup-form-error")).not.toContainText(
      "未写入任何文件"
    );
    consoleErrors.splice(0, consoleErrors.length);
  });

  test("lists evidence and closes the drawer with Escape", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    await openLocalArea(page, "evidence");

    await expect(page.locator(".summary-card")).toHaveCount(3);
    await expect(page.locator(".filters .chip")).toHaveCount(4);
    const rows = page.locator(".evidence-row:not(.head)");
    expect(await rows.count()).toBeGreaterThan(0);

    await rows.first().click();
    const drawer = page.locator("#drawer");
    await expect(drawer).toBeVisible();
    await expect(drawer).toHaveAttribute("role", "dialog");
    await expect(page.locator("#drawer-title")).not.toBeEmpty();

    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();
    await expect(page.locator("#drawer-backdrop")).toBeHidden();
  });

  test("renders trust panels without credential inputs", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    await openLocalArea(page, "trust");

    await expect(page.getByRole("heading", { name: "评审席位", exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Root 与信任锚" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "实例级策略" })).toBeVisible();
    await expect(page.getByRole("button", { name: "查看实例运维" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "凭据与轮换" })).toBeVisible();
    await expect(page.locator('input[type="password"], textarea')).toHaveCount(0);

    await expect(page.locator(".seat-grid .seat")).toHaveCount(3);
    await page.getByRole("button", { name: "配置评审部署", exact: true }).click();
    await expect(page.locator("#drawer")).toBeVisible();
    await expect(page.locator("#drawer")).not.toContainText("ch reviewer setup");
    await expect(page.locator("#drawer")).not.toContainText("ch reviewer add");
    await page.keyboard.press("Escape");
    await expect(page.locator("#drawer")).toBeHidden();
  });

  test("renders instance operations from the real meta API", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    await openLocalArea(page, "operations");

    const view = page.locator("#view");
    await expect(view.getByRole("heading", { name: "R3 激活状态" })).toBeVisible();
    await expect(view.getByRole("heading", { name: "实例信息" })).toBeVisible();
    await expect(view).toContainText("本地绑定");
    await expect(view).toContainText("127.0.0.1");
    await expect(view).toContainText("网络");
    await expect(view).toContainText("关闭");
    await expectNoHorizontalScroll(page, "local operations");
  });

  test("supports skip-link, keyboard navigation, and Escape dialogs", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);

    await page.keyboard.press("Tab");
    await expect(page.locator(".skip-link")).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.locator("#main")).toBeFocused();

    const setupButton = page
      .getByRole("navigation", { name: "仓库区域" })
      .getByRole("button", { name: LOCAL_AREAS.setup.button, exact: true });
    await setupButton.focus();
    await page.keyboard.press("Enter");
    await expect(page.locator("#view .page-title")).toHaveText(LOCAL_AREAS.setup.title);

    await page.locator("#add-repo").click();
    await expect(page.locator("#add-repo-dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.locator("#add-repo-dialog")).toBeHidden();
    await expect(page.locator("#add-repo")).toBeFocused();
  });

  test("renders the repositories and help views without leaking checkout paths or the session token", async ({
    page
  }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    const token = localSessionToken(fixture.ready.url);
    const root = String(fixture.ready.root ?? "");
    expect(token).not.toBe("");

    await openLocalView(page, "repos");
    const repoTable = page.getByRole("table", { name: "仓库列表" });
    await expect(repoTable).toBeVisible();
    await expect(repoTable).toContainText("acme/demo");

    await openLocalView(page, "help");
    const helpView = page.locator("#view");
    await expect(helpView).toContainText("帮助与术语");
    await expect(helpView).toContainText("令牌");
    await expect(helpView).toContainText("安全边界");

    for (const area of Object.keys(LOCAL_AREAS) as Array<keyof typeof LOCAL_AREAS>) {
      if (area !== "overview") await openLocalArea(page, area);
      else await openLocalOverview(page);
      const html = await page.locator("#view").innerHTML();
      const text = await page.locator("#view").innerText();
      if (root) {
        expect(html, `local ${area} must not render the checkout path`).not.toContain(root);
        expect(text, `local ${area} must not render the checkout path`).not.toContain(root);
      }
      expect(html, `local ${area} must not render the session token`).not.toContain(token);
      expect(text, `local ${area} must not render the session token`).not.toContain(token);
    }
  });

  test("requires a fresh observation before local evidence renders as passing", async ({
    page
  }) => {
    const stale = new Date(Date.now() - 2 * 24 * 60 * 60 * 1000).toISOString();
    await page.route("**/api/v1/repos/*/evidence", async (route) => {
      const response = await route.fetch();
      const body = await response.json();
      if (body.readiness) body.readiness.generated_at = stale;
      if (body.trust) body.trust.generated_at = stale;
      if (Array.isArray(body.summary)) {
        body.summary = body.summary.map((item: Record<string, unknown>) => ({
          ...item,
          observed_at: stale
        }));
      }
      await route.fulfill({ response, json: body });
    });

    await gotoLocalConsole(page, fixture.ready.url);
    await openLocalArea(page, "evidence");

    await expect(page.locator("#view")).toContainText("已过期");
    await expect(page.locator("#view")).toContainText("最近一次观测超过 24 小时");
  });

  test("does not render a passing evidence result without an observation time", async ({
    page
  }) => {
    await page.route("**/api/v1/repos/*/evidence", async (route) => {
      const response = await route.fetch();
      const body = await response.json();
      if (body.readiness) body.readiness.generated_at = null;
      if (body.trust) body.trust.generated_at = null;
      if (Array.isArray(body.summary)) {
        body.summary = body.summary.map((item: Record<string, unknown>) => ({
          ...item,
          observed_at: null
        }));
      }
      await route.fulfill({ response, json: body });
    });

    await gotoLocalConsole(page, fixture.ready.url);
    await openLocalArea(page, "evidence");

    await expect(page.locator("#view")).toContainText("未检查");
    await expect(page.locator("#view")).toContainText("不能显示为通过");
    await expect(page.locator(".summary-grid")).not.toContainText(
      /本地\s*[:：]\s*通过/
    );

    const readinessRow = page
      .locator(".evidence-row")
      .filter({ hasText: "验证配置" })
      .first();
    await readinessRow.getByRole("button", { name: /查看/ }).click();
    await expect(page.locator("#drawer")).toContainText("未检查");
    await expect(page.locator("#drawer .status-pill.ok")).toHaveCount(0);
    await page.keyboard.press("Escape");

    const tracks = await page
      .locator(".evidence-row")
      .first()
      .evaluate((node) => getComputedStyle(node).gridTemplateColumns.split(" ").length);
    expect(tracks).toBe(6);
  });

  test("keeps sidebar controls named when the sidebar is collapsed", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);

    await page.locator(".sidebar-collapse").click();
    await expect(page.locator("#sidebar-toggle")).toBeChecked();

    for (const [selector, name] of [
      ["#add-repo", "添加仓库"],
      ["#all-repos", "全部仓库"],
      ["#help", "帮助与术语"],
      ["#theme", "切换主题"]
    ] as const) {
      const control = page.locator(selector);
      await expect(control).toBeVisible();
      await expect(control).toHaveAccessibleName(new RegExp(name));
    }

    await expect(page.locator(".repo-row[data-repo-id]").first()).toHaveAccessibleName(
      /acme\/demo/
    );
  });

  test("retries a fatal load failure from the fatal state", async ({ page }) => {
    let fail = true;
    await page.route("**/api/v1/workspace", async (route) => {
      if (!fail) {
        await route.continue();
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: "{not-json"
      });
    });

    await page.goto(fixture.ready.url);
    const fatal = page.locator("#fatal");
    await expect(fatal).toBeVisible();
    await expect(fatal).toContainText("无法读取仓库");

    const retry = fatal.getByRole("button", { name: "重试" });
    await expect(retry).toBeVisible();
    fail = false;
    await retry.click();

    await expect(fatal).toBeHidden();
    await expect(page.locator("#view .hero")).toBeVisible();
  });

  test("has no horizontal overflow at 1440x1024 and true 1280x800", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);

    for (const viewport of [
      { width: 1440, height: 1024 },
      { width: 1280, height: 800 }
    ] as const) {
      await setViewport(page, viewport.width, viewport.height);
      expect(page.viewportSize()).toEqual(viewport);
      await openLocalOverview(page);

      for (const area of Object.keys(LOCAL_AREAS) as Array<keyof typeof LOCAL_AREAS>) {
        await openLocalArea(page, area);
        await expectNoHorizontalScroll(
          page,
          `local ${area} at ${viewport.width}x${viewport.height}`
        );
      }

      for (const view of ["repos", "help"] as const) {
        await openLocalView(page, view);
        await expectNoHorizontalScroll(
          page,
          `local ${view} at ${viewport.width}x${viewport.height}`
        );
      }
    }
  });

  test("has no serious or critical axe violations on any page", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    await expectNoSeriousAxeViolations(page, "local overview");

    for (const area of ["setup", "evidence", "trust", "operations"] as const) {
      await openLocalArea(page, area);
      await expectNoSeriousAxeViolations(page, `local ${area}`);
    }

    for (const view of ["repos", "help"] as const) {
      await openLocalView(page, view);
      await expectNoSeriousAxeViolations(page, `local ${view}`);
    }

    await openLocalOverview(page);
    await openLocalArea(page, "evidence");
    await page.locator(".evidence-row:not(.head)").first().click();
    await expect(page.locator("#drawer")).toBeVisible();
    await expectNoSeriousAxeViolations(page, "local evidence drawer");
  });

  test("has dark-mode overflow and axe coverage across local views", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await gotoLocalConsole(page, fixture.ready.url);
    expect(
      await page.evaluate(() => matchMedia("(prefers-color-scheme: dark)").matches)
    ).toBe(true);

    await setViewport(page, 1280, 800);
    await expectNoSeriousAxeViolations(page, "dark local overview");
    await expectNoHorizontalScroll(page, "dark local overview at 1280x800");

    for (const area of ["setup", "evidence", "trust", "operations"] as const) {
      await openLocalArea(page, area);
      await expectNoSeriousAxeViolations(page, `dark local ${area}`);
      await expectNoHorizontalScroll(page, `dark local ${area} at 1280x800`);
    }

    for (const view of ["repos", "help"] as const) {
      await openLocalView(page, view);
      await expectNoSeriousAxeViolations(page, `dark local ${view}`);
      await expectNoHorizontalScroll(page, `dark local ${view} at 1280x800`);
    }

    await openLocalOverview(page);
    await openLocalArea(page, "evidence");
    await page.locator(".evidence-row:not(.head)").first().click();
    await expect(page.locator("#drawer")).toBeVisible();
    await expectNoSeriousAxeViolations(page, "dark local evidence drawer");
  });
});
