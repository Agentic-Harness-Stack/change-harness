import {
  expect,
  gotoLocalConsole,
  startPythonFixture,
  test,
  type StartedFixture
} from "../fixtures/production";

test.describe("overview next actions", () => {
  let fixture: StartedFixture;

  test.beforeAll(async () => {
    fixture = await startPythonFixture("local_ui_fixture.py", [
      "--scenario",
      "configured"
    ]);
  });

  test.afterAll(async () => {
    await fixture?.stop();
  });

  for (const [label, detail] of [
    ["下一步：完成 Root 与密钥", "在终端完成 root 签名与验证。"],
    ["下一步：完成验证与保护检查", "启用 required check 并运行 canary。"]
  ]) {
    test(`renders ${label}`, async ({ page }) => {
      await page.route("**/api/v1/repos/*/overview", async (route) => {
        const response = await route.fetch();
        const body = (await response.json()) as Record<string, unknown>;
        body.primary_action = {
          label,
          target: "setup",
          kind: "navigate"
        };
        body.next_action_detail = detail;
        await route.fulfill({ response, json: body });
      });

      await gotoLocalConsole(page, fixture.ready.url);
      const action = page
        .locator("#view .hero")
        .getByRole("button", { name: label, exact: true });
      await expect(action).toBeVisible();
      await expect(page.locator("#view")).toContainText(detail);
    });
  }
});
