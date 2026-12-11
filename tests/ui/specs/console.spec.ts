import { expect, gotoPrototype, openPage, test } from "../fixtures/ui";

test.describe("Console health", () => {
  test("navigates every page and interaction without console errors", async ({ page }) => {
    await gotoPrototype(page);

    for (const name of ["setup", "evidence", "trust", "help"] as const) {
      await openPage(page, name);
    }

    await openPage(page, "evidence");
    await page.locator(".evidence-row:not(.head)").first().click();
    await expect(page.getByRole("dialog", { name: "证据详情" })).toBeVisible();
    await page.getByRole("button", { name: "关闭" }).click();

    await openPage(page, "trust");
    await page.getByRole("button", { name: "添加席位", exact: true }).click();

    await page.locator("#repo-picker").click();
    await expect(page.locator("#page-repos")).toHaveClass(/active/);
    await page
      .locator("#page-repos")
      .getByRole("button", { name: "添加仓库", exact: true })
      .click();
    await expect(page.getByRole("dialog", { name: "添加仓库" })).toBeVisible();
    await page.getByRole("button", { name: "取消" }).click();

    await page.locator('.mode-toggle [data-mode="remote"]').click();
    await openPage(page, "operations");
    await expect(page.locator("#page-operations")).toBeVisible();
  });
});
