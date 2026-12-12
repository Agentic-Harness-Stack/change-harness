import {
  LOCAL_AREAS,
  expect,
  expectNoHorizontalScroll,
  expectNoSeriousAxeViolations,
  gotoLocalConsole,
  openLocalArea,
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
    await expect(overview.getByRole("button", { name: "继续接入", exact: true })).toBeVisible();

    await expectNoHorizontalScroll(page, "local overview");
  });

  test("drives the setup stepper", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    await openLocalArea(page, "setup");

    const steps = page.locator(".stepper .step");
    await expect(steps).toHaveCount(4);
    await expect(page.locator(".step-panel")).toHaveCount(1);

    await steps.nth(3).click();
    await expect(page.locator(".step-panel h2")).toHaveText("验证");
    await expect(page.locator(".step-panel")).toContainText("启用 required check");
    await expect(page.locator('input[type="password"], textarea')).toHaveCount(0);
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

    await expect(page.getByRole("heading", { name: "评审席位（Reviewer）" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Root 与信任锚" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "实例级策略" })).toBeVisible();
    await expect(page.getByRole("button", { name: "查看实例运维" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "凭据与轮换" })).toBeVisible();
    await expect(page.locator('input[type="password"], textarea')).toHaveCount(0);

    await page.getByRole("button", { name: "交接命令", exact: true }).click();
    await expect(page.locator("#drawer")).toBeVisible();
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

  test("has no horizontal overflow at 1440 and 1280", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);

    for (const width of [1440, 1280] as const) {
      await setViewport(page, width);
      for (const area of Object.keys(LOCAL_AREAS) as Array<keyof typeof LOCAL_AREAS>) {
        await openLocalArea(page, area);
        await expectNoHorizontalScroll(page, `local ${area} at ${width}`);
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

    await openLocalArea(page, "evidence");
    await page.locator(".evidence-row:not(.head)").first().click();
    await expect(page.locator("#drawer")).toBeVisible();
    await expectNoSeriousAxeViolations(page, "local evidence drawer");
  });
});
