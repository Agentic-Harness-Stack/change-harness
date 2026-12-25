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
    // The prepare step remains read-only in the self-hosted deployment instance.
    await page.locator(".stepper .step").nth(0).click();
    await expect(page.locator("#view")).toContainText("维护者实例只读");
    await expect(page.locator("#view")).toContainText("身份创建、环境同步、CI 绑定和配置修复在维护者实例上不可用");
    await expect(page.locator(".ci-guidance-card")).toHaveCount(0);
    await expect(page.locator("#ci-binding-card")).toHaveCount(0);
    await expect(page.locator("#setup-plan-form")).toHaveCount(0);
    await expect(page.locator("#repair-config-preview")).toHaveCount(0);

    // The identity step exposes the safe reviewer configuration slice only.
    await page.locator(".stepper .step").nth(1).click();
    await expect(page.locator("#view")).toContainText("维护者实例：评审配置");
    await expect(page.locator("#view")).toContainText("评审席位");
    await expect(page.locator("#view")).toContainText("root registry/quorum policy");
    await expect(page.locator("#view")).toContainText("owner root key");
    await expect(page.locator("#view")).toContainText("secrets/variables");
    await expect(page.locator("#setup-plan-form")).toHaveCount(0);
  });
});
