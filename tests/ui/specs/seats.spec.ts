import { expect, gotoPrototype, openPage, test } from "../fixtures/ui";

test.describe("Reviewer seats", () => {
  test("adds a reviewer seat from the panel action and the dashed tile", async ({
    page
  }) => {
    await gotoPrototype(page);
    await openPage(page, "trust");

    const seats = page.locator(".seat-grid .seat:not(.add-seat)");
    const addTile = page.locator(".seat-grid .add-seat");
    const caption = page.locator("#seat-caption");

    await expect(seats).toHaveCount(3);
    await expect(page.locator(".seat-grid > :last-child")).toHaveClass(/add-seat/);

    await page.getByRole("button", { name: "添加席位", exact: true }).click();

    await expect(seats).toHaveCount(4);
    await expect(seats.nth(3).locator("strong")).toHaveText("custom_reviewer_4");
    await expect(seats.nth(3)).toContainText("未配置");
    await expect(caption).toContainText("当前 4 席");
    await expect(page.locator(".seat-grid > :last-child")).toHaveClass(/add-seat/);

    await addTile.click();

    await expect(seats).toHaveCount(5);
    await expect(seats.nth(4).locator("strong")).toHaveText("custom_reviewer_5");
    await expect(caption).toContainText("当前 5 席");
    await expect(page.locator(".seat-grid > :last-child")).toHaveClass(/add-seat/);
  });
});
