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
      "先确认验证命令并生成接入配置；准备完成后才创建两个 App 身份。"
    );
    await expect(
      view.getByRole("button", { name: "下一步：完成接入准备", exact: true })
    ).toBeVisible();
    await expect(view.locator(".blocker-list > li")).toHaveCount(3);
    await expect(view.locator(".repo-meta")).toHaveText("本地检出：repo");

    await openLocalArea(page, "setup");
    await expect(page.locator(".step-panel")).toContainText("未检测到测试命令");
    await expect(page.locator(".step-panel")).not.toContainText("no test command found");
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
