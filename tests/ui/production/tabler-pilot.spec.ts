import {
  expect,
  expectNoHorizontalScroll,
  expectNoSeriousAxeViolations,
  localSessionToken,
  setViewport,
  startPythonFixture,
  test,
  type StartedFixture
} from "../fixtures/production";

let fixture: StartedFixture;

test.beforeAll(async () => {
  fixture = await startPythonFixture("local_ui_fixture.py", ["--scenario", "configured"]);
});

test.afterAll(async () => {
  await fixture?.stop();
});

async function gotoPilot(page: import("@playwright/test").Page): Promise<void> {
  const base = new URL(fixture.ready.url);
  const token = localSessionToken(fixture.ready.url);
  await page.goto(`${base.origin}/preview/tabler#token=${token}`);
  await expect(page.locator("#app .sp-hero")).toBeVisible();
}

async function gotoSetupPilot(page: import("@playwright/test").Page): Promise<void> {
  const base = new URL(fixture.ready.url);
  const token = localSessionToken(fixture.ready.url);
  await page.goto(`${base.origin}/preview/tabler/setup#token=${token}`);
  await expect(page.locator("#app .sp-hero")).toBeVisible();
}

async function gotoEvidencePilot(page: import("@playwright/test").Page): Promise<void> {
  const base = new URL(fixture.ready.url);
  const token = localSessionToken(fixture.ready.url);
  await page.goto(`${base.origin}/preview/tabler/evidence#token=${token}`);
  await expect(page.locator("#app h1")).toHaveText("证据与验证");
}

test.describe("Tabler overview pilot", () => {
  test("renders the real Local API overview with Tabler components", async ({ page }) => {
    await gotoPilot(page);

    await expect(page.locator("#context-status")).toHaveText("配置中");
    await expect(page.locator("#repo-name")).toHaveText("acme/demo");
    await expect(page.locator("#app h1")).toHaveCount(1);
    await expect(page.locator("#app h1")).toHaveText("接入尚未完成，保护尚未生效");
    await expect(page.locator("#app .sp-hero")).toContainText("先确认验证命令并生成接入配置");
    await expect(page.locator("#app .list-group-item.sp-list-row")).toHaveCount(6);
    await expect(page.locator("#area-nav a[aria-current='page']")).toHaveText("概览");
    await expect(page.locator("#overview-activity")).toContainText("最近活动");
    await expect(page.locator("#overview-activity")).toContainText("尚无批准、失败或重试记录。");
    await expect(page.locator("#app")).toContainText("尚无裁决记录");
    await expect(page.locator("#app")).toContainText("本地通过，远程尚未运行");

    const primary = page.locator("#app .sp-hero a.btn-primary");
    await expect(primary).toHaveText("下一步：完成接入准备");
    await expect(primary).toHaveAttribute("href", /\/preview\/tabler\/setup$/);
    await expect(page.locator("#app .sp-hero a.btn-outline-secondary")).toHaveAttribute(
      "href",
      /\/preview\/tabler\/evidence$/
    );
  });

  test("keyboard walkthrough reaches skip link, main, and theme toggle", async ({ page }) => {
    await gotoPilot(page);
    await expect(page.locator("h1")).toHaveCount(1);

    await page.keyboard.press("Tab");
    await expect
      .poll(() => page.evaluate(() => document.activeElement?.textContent?.trim() || ""))
      .toBe("跳到主要内容");
    await page.keyboard.press("Enter");
    await expect(page.locator("#main")).toBeFocused();

    await page.getByRole("button", { name: "切换深色", exact: true }).focus();
    await page.keyboard.press("Enter");
    await expect(page.locator("html")).toHaveAttribute("data-bs-theme", "dark");
    await expect(page.locator("#area-nav a[aria-current='page']")).toHaveText("概览");
  });

  test("exposes a screen-reader-usable accessibility tree", async ({ page, browserName }) => {
    test.skip(browserName !== "chromium", "CDP accessibility tree requires Chromium");
    await gotoPilot(page);
    const client = await page.context().newCDPSession(page);
    const { nodes } = await client.send("Accessibility.getFullAXTree");
    const live = (nodes as Array<{ ignored?: boolean; role?: { value?: string }; name?: { value?: string } }>).filter(
      (node) => !node.ignored
    );
    const names = live.map((node) => node.name?.value).filter(Boolean) as string[];
    expect(names).toContain("跳到主要内容");
    expect(names).toContain("接入尚未完成，保护尚未生效");
    expect(names).toContain("下一步：完成接入准备");
    expect(names).toContain("查看证据");
    expect(names).toContain("仓库导航");
    const controls = live.filter((node) => ["button", "link"].includes(node.role?.value || ""));
    expect(controls.length).toBeGreaterThan(3);
    expect(controls.every((node) => Boolean(node.name?.value))).toBe(true);
  });

  test("keeps Tabler pilot accessible in light/dark at 1440 and 1280", async ({ page }) => {
    await gotoPilot(page);

    for (const [width, height] of [
      [1440, 1024],
      [1280, 800]
    ] as const) {
      await setViewport(page, width, height);
      await expectNoHorizontalScroll(page, `Tabler pilot at ${width}x${height}`);
      await expectNoSeriousAxeViolations(page, `Tabler pilot at ${width}x${height}`);
    }

    await page.getByRole("button", { name: "切换深色", exact: true }).click();
    await expect(page.locator("html")).toHaveAttribute("data-bs-theme", "dark");
    await expect(page.getByRole("button", { name: "切换浅色", exact: true })).toHaveAttribute(
      "aria-pressed",
      "true"
    );
    await setViewport(page, 1280, 800);
    await expectNoHorizontalScroll(page, "Tabler pilot dark at 1280x800");
    await expectNoSeriousAxeViolations(page, "Tabler pilot dark at 1280x800");
  });
});

async function gotoTrustPilot(page: import("@playwright/test").Page): Promise<void> {
  const base = new URL(fixture.ready.url);
  const token = localSessionToken(fixture.ready.url);
  await page.goto(`${base.origin}/preview/tabler/trust#token=${token}`);
  await expect(page.locator("#app h1")).toHaveText("信任与评审");
}

test.describe("Tabler root approval handoff", () => {
  test("shows pending owner approval as a summary and terminal command handoff", async ({
    page
  }) => {
    await page.route("**/api/v1/repos/*/root-approvals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          state: "pending",
          available: true,
          pending: [
            {
              pr: 42,
              title: "Update deploy policy",
              c0_paths: ["ops/deploy.yaml"],
              approve_command: "ch root approve 42"
            }
          ]
        })
      })
    );
    await gotoPilot(page);
    await expect(page.locator("#app")).toContainText("有 1 个变更等待所有者批准");
    await expect(page.locator("#app")).toContainText("签名与上传只在终端完成");
    const link = page.getByRole("link", { name: "查看 Root 审批步骤", exact: true });
    await expect(link).toBeVisible();
    await link.click();

    const card = page.locator("#root-approvals-card");
    await expect(card).toBeVisible();
    await expect(card).toContainText("等待所有者批准的变更");
    await expect(card).toContainText("#42 · Update deploy policy");
    await expect(card).toContainText("涉及路径：ops/deploy.yaml");
    await expect(card).toContainText("ch root approve 42");
    await expect(card.getByRole("button", { name: "复制命令", exact: true })).toBeVisible();
    await expect(card.getByRole("button", { name: /批准/ })).toHaveCount(0);

    await setViewport(page, 1280, 800);
    await expectNoHorizontalScroll(page, "Tabler root approval handoff");
    await expectNoSeriousAxeViolations(page, "Tabler root approval handoff");
  });
});

test.describe("Tabler trust pilot", () => {
  test("renders real reviewer seats and trust root materials with plain language", async ({
    page
  }) => {
    await gotoTrustPilot(page);

    await expect(page.locator("#app h1")).toHaveCount(1);
    await expect(page.locator("#area-nav a[aria-current='page']")).toHaveText("信任");
    const main = page.locator("#app");
    await expect(main).toContainText("三席评审：已列出 3 席，0 席已就绪");
    await expect(main).toContainText("主评审");
    await expect(main).toContainText("对抗评审");
    await expect(main).toContainText("Root 与信任材料");
    await expect(main).toContainText("信任根策略");
    await expect(main).toContainText("证据验证公钥");
    await expect(main).toContainText("环境密钥");
    await expect(main).not.toContainText("Reviewer");
    await expect(main).not.toContainText("reviewer");
    await expect(main.locator("table tbody tr")).toHaveCount(6);
  });

  test("keeps Tabler trust pilot accessible at 1440 and 1280 in light and dark", async ({
    page
  }) => {
    await gotoTrustPilot(page);
    for (const [width, height] of [
      [1440, 1024],
      [1280, 800]
    ] as const) {
      await setViewport(page, width, height);
      await expectNoHorizontalScroll(page, `Tabler trust pilot at ${width}x${height}`);
      await expectNoSeriousAxeViolations(page, `Tabler trust pilot at ${width}x${height}`);
    }
    await page.getByRole("button", { name: "切换深色", exact: true }).click();
    await setViewport(page, 1280, 800);
    await expectNoHorizontalScroll(page, "Tabler trust pilot dark at 1280x800");
    await expectNoSeriousAxeViolations(page, "Tabler trust pilot dark at 1280x800");
  });
});

test.describe("Tabler evidence pilot", () => {
  test("renders real evidence summary, readiness checks and user-facing trust materials", async ({
    page
  }) => {
    await gotoEvidencePilot(page);

    await expect(page.locator("#app h1")).toHaveCount(1);
    await expect(page.locator("#area-nav a[aria-current='page']")).toHaveText("证据");
    const main = page.locator("#app");
    await expect(main).toContainText("裁决");
    await expect(main).toContainText("就绪");
    await expect(main).toContainText("信任");
    await expect(main).toContainText("尚无裁决记录");
    await expect(main).toContainText("就绪检查");
    await expect(main).toContainText("验证配置");
    await expect(main).toContainText("Root 产物");
    await expect(main).toContainText("信任材料");
    await expect(main).toContainText("信任根策略");
    await expect(main).toContainText("证据验证公钥");
    await expect(main).toContainText("Root 托管人公钥");
    await expect(main).toContainText("环境密钥");
    await expect(main).not.toContainText("root policy");
    await expect(main).not.toContainText("admission environment secrets");
    await expect(main.locator("table tbody tr")).toHaveCount(6);
    await main.locator("table tbody tr").first().getByRole("button", { name: /查看/ }).click();
    await expect(page.locator("#app-dialog")).toBeVisible();
    await expect(page.locator("#app-dialog")).toContainText("GitHub App");
    await expect(page.locator("#app-dialog")).toContainText("root/apps.yaml");
    await page.locator("#app-dialog").getByRole("button", { name: "关闭", exact: true }).last().click();
    await expect(page.locator("#app-dialog")).not.toBeVisible();
  });

  test("keeps Tabler evidence pilot accessible at 1440 and 1280 in light and dark", async ({
    page
  }) => {
    await gotoEvidencePilot(page);
    for (const [width, height] of [
      [1440, 1024],
      [1280, 800]
    ] as const) {
      await setViewport(page, width, height);
      await expectNoHorizontalScroll(page, `Tabler evidence pilot at ${width}x${height}`);
      await expectNoSeriousAxeViolations(page, `Tabler evidence pilot at ${width}x${height}`);
    }
    await page.getByRole("button", { name: "切换深色", exact: true }).click();
    await setViewport(page, 1280, 800);
    await expectNoHorizontalScroll(page, "Tabler evidence pilot dark at 1280x800");
    await expectNoSeriousAxeViolations(page, "Tabler evidence pilot dark at 1280x800");
  });
});

test.describe("Tabler setup pilot", () => {
  test("renders real setup progress, tasks, identity and approval summary", async ({ page }) => {
    await gotoSetupPilot(page);

    await expect(page.locator("#app h1")).toHaveCount(1);
    await expect(page.locator("#app h1")).toHaveText("接入尚未完成");
    await expect(page.locator("#app .sp-hero")).toContainText("已完成 2 / 13 项");
    await expect(page.locator("#app .sp-step")).toHaveCount(4);
    await expect(page.locator("#app .sp-step[aria-current='step']")).toContainText("1. 准备");
    await expect(page.locator("#area-nav a[aria-current='page']")).toHaveText("接入");

    const main = page.locator("#app");
    await expect(main).toContainText("本步：准备");
    await expect(main).toContainText("Adjudicator App");
    await expect(main).toContainText("Merger App");
    await expect(page.locator(".sp-identity-warning")).toHaveCount(1);
    await expect(page.locator(".sp-identity-warning")).toContainText("请先为当前仓库配置 git remote");
    await expect(main.getByRole("link", { name: "打开身份接入文档" }).first()).toBeVisible();
    await expect(main).toContainText("审批方式");
    await expect(main).toContainText("单所有者审批");
    await expect(main).toContainText("待操作");
    await expect(main).toContainText("查看启用要求与当前阻塞");
    await expect(main).not.toContainText("could not be read");
  });

  test("keeps Tabler setup pilot accessible at 1440 and 1280 in dark mode", async ({ page }) => {
    await gotoSetupPilot(page);
    await page.getByRole("button", { name: "切换深色", exact: true }).click();
    await expect(page.locator("html")).toHaveAttribute("data-bs-theme", "dark");

    for (const [width, height] of [
      [1440, 1024],
      [1280, 800]
    ] as const) {
      await setViewport(page, width, height);
      await expectNoHorizontalScroll(page, `Tabler setup pilot dark at ${width}x${height}`);
      await expectNoSeriousAxeViolations(page, `Tabler setup pilot dark at ${width}x${height}`);
    }
  });
});

async function gotoV2(page: import("@playwright/test").Page, suffix = ""): Promise<void> {
  const base = new URL(fixture.ready.url);
  const token = localSessionToken(fixture.ready.url);
  await page.goto(`${base.origin}/v2${suffix}#token=${token}`);
  await expect(page.locator("#app .sp-hero")).toBeVisible();
}

test.describe("UI reset Phase 1 v2 slice", () => {
  test("refreshes overview and performs real setup scaffold preview and confirm", async ({
    page
  }) => {
    await gotoV2(page);
    await expect(page.locator("#app h1")).toHaveText("接入尚未完成，保护尚未生效");
    await page.getByRole("button", { name: "刷新", exact: true }).click();
    await expect(page.locator("#toast")).toContainText("已刷新当前状态");
    await page.locator("#app .sp-hero a.btn-primary").click();

    const prepare = page.locator("#setup-prepare-panel");
    await expect(prepare).toBeVisible();
    await expect(page.locator("#setup-branch")).toHaveValue("main");
    await prepare.getByRole("button", { name: "预览将生成的配置", exact: true }).click();

    const dialog = page.locator("#app-dialog");
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText("确认接入配置");
    await expect(dialog).toContainText("change-harness.yaml");
    await dialog.getByRole("button", { name: "确认生成接入配置", exact: true }).click();
    await expect(dialog).not.toBeVisible();
    await expect(page.locator("#toast")).toContainText("接入配置已生成");

    await page.getByRole("button", { name: "运行保护检查", exact: true }).click();
    await expect(page.locator("#toast")).toContainText("保护检查已更新");
    await expect(page.locator("#app h1")).toBeVisible();

    await setViewport(page, 1280, 800);
    await expectNoHorizontalScroll(page, "v2 setup after scaffold");
    await expectNoSeriousAxeViolations(page, "v2 setup after scaffold");
  });
});

test.describe("UI reset Phase 1 v2 settings", () => {
  test("consolidates reviewer seats, trust materials and pending owner approvals", async ({
    page
  }) => {
    await page.route("**/api/v1/repos/*/root-approvals", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          state: "pending",
          available: true,
          pending: [
            {
              pr: 42,
              title: "Update deploy policy",
              c0_paths: ["ops/deploy.yaml"],
              approve_command: "ch root approve 42"
            }
          ]
        })
      })
    );
    const base = new URL(fixture.ready.url);
    const token = localSessionToken(fixture.ready.url);
    await page.goto(`${base.origin}/v2/settings#token=${token}`);
    await expect(page.locator("#app h1")).toHaveText("设置");
    await expect(page.locator("#area-nav a[aria-current='page']")).toHaveText("设置");

    const main = page.locator("#app");
    await expect(main).toContainText("三席评审：已列出 3 席");
    await expect(main).toContainText("主评审");
    await expect(main).toContainText("Root 与信任材料");
    await expect(main).not.toContainText("Reviewer");

    const approvalCard = page.locator("#root-approvals-card");
    await expect(approvalCard).toBeVisible();
    await expect(approvalCard).toContainText("#42 · Update deploy policy");
    await expect(approvalCard).toContainText("ch root approve 42");
    await approvalCard.getByRole("button", { name: "刷新状态", exact: true }).click();
    await expect(page.locator("#toast")).toContainText("已刷新待审批状态");
    await expect(page.locator("#root-approvals-card")).toBeVisible();

    await setViewport(page, 1280, 800);
    await expectNoHorizontalScroll(page, "v2 settings");
    await expectNoSeriousAxeViolations(page, "v2 settings");
  });
});

test.describe("UI reset Phase 1 v2 settings unavailable state", () => {
  test("shows a fixed unavailable approval state without raw errors", async ({ page }) => {
    const base = new URL(fixture.ready.url);
    const token = localSessionToken(fixture.ready.url);
    await page.goto(`${base.origin}/v2/settings#token=${token}`);
    await expect(page.locator("#app h1")).toHaveText("设置");
    const card = page.locator("#root-approvals-card");
    await expect(card).toBeVisible();
    await expect(card).toContainText("待审批列表暂不可用");
    await expect(card.getByRole("button", { name: "刷新状态", exact: true })).toBeVisible();
    await expect(card).not.toContainText("Traceback");
  });
});
