import {
  expect,
  openLocalArea,
  startPythonFixture,
  test,
  type StartedFixture
} from "../fixtures/production";

test.describe("self-hosted instance UI", () => {
  let fixture: StartedFixture;

  test.beforeAll(async () => {
    fixture = await startPythonFixture("local_ui_fixture.py", [
      "--scenario",
      "self-hosted"
    ]);
  });

  test.afterAll(async () => {
    await fixture?.stop();
  });

  test("hides consumer setup, CI, identity and repair panels behind the read-only notice", async ({
    page
  }) => {
    await page.goto(fixture.ready.url);
    await expect(page.locator("#main")).toBeVisible();
    await openLocalArea(page, "setup");
    await expect(page.locator(".page-title")).toHaveText("仓库接入");
    await expect(page.locator("#view")).toContainText("维护者实例只读");
    await expect(page.locator(".identity-wizard")).toHaveCount(0);
    await expect(page.locator(".ci-guidance-card")).toHaveCount(0);
    await expect(page.locator("#ci-binding-card")).toHaveCount(0);
    await expect(page.locator("#setup-plan-form")).toHaveCount(0);
    await expect(page.locator("#repair-config-preview")).toHaveCount(0);

    await page.locator(".stepper .step").nth(1).click();
    await expect(page.locator("#view")).toContainText("维护者实例：评审配置");
    await expect(page.locator("#view")).toContainText("评审席位");
    await expect(page.locator("#view")).not.toContainText("root registry");
    await expect(page.locator("#view")).not.toContainText("owner root key");
    await expect(page.locator("#view")).not.toContainText("secrets/variables");
  });
});
