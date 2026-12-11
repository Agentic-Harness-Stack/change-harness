import { expect, gotoPrototype, openPage, test } from "../fixtures/ui";

test.describe("Setup step navigation", () => {
  test("switches the visible step panel when a stepper item is chosen", async ({ page }) => {
    await gotoPrototype(page);
    await openPage(page, "setup");

    const stepPanels = page.locator(".step-panel");
    await expect(stepPanels).toHaveCount(4);
    await expect(page.locator('.step-panel[data-step-panel="2"]')).toBeVisible();
    await expect(page.locator('.step[data-step="2"]')).toHaveClass(/active/);
    await expect(page.locator('.step-panel[data-step-panel="2"]')).toContainText(
      "配置身份与凭据"
    );

    await page.locator('.step[data-step="1"]').click();
    await expect(page.locator('.step-panel[data-step-panel="1"]')).toBeVisible();
    await expect(page.locator('.step-panel[data-step-panel="2"]')).toBeHidden();
    await expect(page.locator('.step[data-step="1"]')).toHaveClass(/active/);
    await expect(page.locator(".step-panel.active")).toHaveCount(1);

    await page.locator('.step[data-step="3"]').click();
    await expect(page.locator('.step-panel[data-step-panel="3"]')).toBeVisible();
    await expect(page.locator('.step-panel[data-step-panel="3"]')).toContainText(
      "Root 与评审"
    );

    await page.locator('.step[data-step="4"]').click();
    await expect(page.locator('.step-panel[data-step-panel="4"]')).toBeVisible();
    await expect(page.locator('.step-panel[data-step-panel="4"]')).toContainText(
      "验证保护"
    );
    await expect(page.locator(".step-panel.active")).toHaveCount(1);
  });
});
