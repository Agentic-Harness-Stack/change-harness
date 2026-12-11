import { expect, gotoPrototype, openPage, test } from "../fixtures/ui";

test.describe("Evidence", () => {
  test("renders the evidence table and filter controls", async ({ page }) => {
    await gotoPrototype(page);
    await openPage(page, "evidence");

    const chips = page.locator(".filters .chip");
    await expect(chips).toHaveCount(4);
    await expect(chips).toHaveText(["全部", "就绪", "验证", "信任"]);
    await expect(page.locator(".filters .chip.active")).toHaveText("全部");

    const rows = page.locator(".evidence-row:not(.head)");
    await expect(rows).toHaveCount(4);
    await expect(rows.nth(0)).toContainText("Required check 尚未生效");
    await expect(rows.nth(2)).toContainText("Root 公钥指纹");
  });

  test("filters evidence rows by type", async ({ page }) => {
    await gotoPrototype(page);
    await openPage(page, "evidence");

    const chips = page.locator(".filters .chip");
    const rows = page.locator(".evidence-row[data-evidence-type]:visible");

    await chips.filter({ hasText: "就绪" }).click();
    await expect(rows).toHaveCount(1);
    await expect(rows.first()).toContainText("Required check 尚未生效");
    await expect(chips.filter({ hasText: "就绪" })).toHaveAttribute("aria-pressed", "true");

    await chips.filter({ hasText: "信任" }).click();
    await expect(rows).toHaveCount(2);
    await expect(rows.nth(0)).toContainText("Root 公钥指纹");
    await expect(rows.nth(1)).toContainText("Reviewer 席位测试");

    await chips.filter({ hasText: "全部" }).click();
    await expect(rows).toHaveCount(4);
  });

  test("opens an evidence drawer and closes it with the close button", async ({ page }) => {
    await gotoPrototype(page);
    await openPage(page, "evidence");

    await page.locator(".evidence-row:not(.head)").first().click();

    const drawer = page.getByRole("dialog", { name: "证据详情" });
    await expect(drawer).toBeVisible();
    await expect(drawer).toHaveAttribute("aria-modal", "true");
    await expect(drawer).toContainText("Required check 尚未生效");
    await expect(drawer).toContainText("ruleset 检查 · 本地只读");
    await expect(drawer).toContainText("2 分钟前 · 新鲜");
    await expect(drawer).toContainText("修复方式");
    await expect(page.locator("#drawer-backdrop")).toBeVisible();

    await page.getByRole("button", { name: "关闭" }).click();
    await expect(drawer).toBeHidden();
    await expect(page.locator("#drawer-backdrop")).toBeHidden();
  });

  test("closes the evidence drawer with Escape", async ({ page }) => {
    await gotoPrototype(page);
    await openPage(page, "evidence");

    await page.locator(".evidence-row:not(.head)").nth(1).click();
    await expect(page.getByRole("dialog", { name: "证据详情" })).toBeVisible();

    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog", { name: "证据详情" })).toBeHidden();
  });
});
