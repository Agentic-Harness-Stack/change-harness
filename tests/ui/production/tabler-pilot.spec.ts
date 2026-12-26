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

    const primary = page.locator("#app .sp-hero a.btn-primary");
    await expect(primary).toHaveText("下一步：完成接入准备");
    await expect(primary).toHaveAttribute("href", /\/#\/r\/r-[^/]+\/setup$/);
    await expect(page.locator("#app .sp-hero a.btn-outline-secondary")).toHaveAttribute(
      "href",
      /\/#\/r\/r-[^/]+\/evidence$/
    );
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
