import {
  expect,
  expectDesktopViewport,
  expectNoHorizontalScroll,
  gotoPrototype,
  test
} from "../fixtures/ui";

test.describe("Overview", () => {
  test("shows protection status, blockers, and the one next action", async ({ page }) => {
    await gotoPrototype(page);
    await expectDesktopViewport(page);

    const overview = page.locator("#page-overview");

    await expect(
      overview.getByRole("heading", {
        level: 2,
        name: "Required check 尚未生成最新证据"
      })
    ).toBeVisible();
    await expect(overview.locator(".status-hero .status-pill")).toHaveText("需要处理");

    const blockers = overview.locator(".blocker-list > li");
    await expect(blockers).toHaveCount(3);
    await expect(blockers.first()).toContainText("Required check 未生效");

    await expect(overview.locator(".summary-card")).toHaveCount(3);

    const nextAction = overview.locator(".rail-card.accent");
    await expect(nextAction.getByRole("heading", { name: "完成接入验证" })).toBeVisible();
    await expect(nextAction.getByRole("button", { name: "继续接入" })).toBeVisible();

    await expectNoHorizontalScroll(page);
  });
});
