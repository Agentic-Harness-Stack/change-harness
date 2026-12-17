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
  fixture = await startPythonFixture("local_ui_fixture.py", ["--scenario", "empty"]);
});

test.afterAll(async () => {
  await fixture?.stop();
});

test.describe("real local console with an empty repository", () => {
  test("renders the real unconfigured state", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);

    await expect(page.locator("#context-status")).toHaveText("未配置");
    const view = page.locator("#view");
    await expect(view.locator(".hero h2")).toHaveText("这个仓库尚未受保护");
    await expect(view.locator(".hero")).toContainText(
      "先创建并安装 adjudicator 和 merger 两个独立身份；缺一个都不能进入环境同步。"
    );
    await expect(
      view.getByRole("button", { name: "下一步：完成 App 身份创建与安装", exact: true })
    ).toBeVisible();
    await expect(view.locator(".blocker-list > li")).toHaveCount(3);
  });

  test("renders every area and stays accessible without configuration", async ({ page }) => {
    await gotoLocalConsole(page, fixture.ready.url);

    for (const area of Object.keys(LOCAL_AREAS) as Array<keyof typeof LOCAL_AREAS>) {
      if (area !== "overview") await openLocalArea(page, area);
      await expectNoSeriousAxeViolations(page, `empty local ${area}`);
    }

    await setViewport(page, 1280, 800);
    expect(page.viewportSize()).toEqual({ width: 1280, height: 800 });
    await openLocalArea(page, "overview");
    await expectNoHorizontalScroll(page, "empty local overview at 1280x800");
  });

  test("keeps the empty state accessible and unclipped in dark mode", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await gotoLocalConsole(page, fixture.ready.url);
    await setViewport(page, 1280, 800);

    for (const area of Object.keys(LOCAL_AREAS) as Array<keyof typeof LOCAL_AREAS>) {
      if (area !== "overview") await openLocalArea(page, area);
      await expectNoSeriousAxeViolations(page, `dark empty local ${area}`);
      await expectNoHorizontalScroll(page, `dark empty local ${area} at 1280x800`);
    }
  });
});
