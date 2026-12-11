import { expect, gotoPrototype, test } from "../fixtures/ui";

test.describe("Local / remote mode", () => {
  test("switches context, status, and operator navigation", async ({ page }) => {
    await gotoPrototype(page);

    const localButton = page.locator('.mode-toggle [data-mode="local"]');
    const remoteButton = page.locator('.mode-toggle [data-mode="remote"]');
    const operationsTab = page.locator('.tab[data-page="operations"]');

    await expect(page.locator("body")).not.toHaveClass(/remote-mode/);
    await expect(localButton).toHaveClass(/active/);
    await expect(page.locator("#context-kicker")).toHaveText("仓库");
    await expect(page.locator("#context-meta")).toHaveText("本地检出 · 2 分钟前检查");
    await expect(page.locator("#context-status")).toHaveText("需要处理");
    await expect(operationsTab).toBeHidden();

    await remoteButton.click();

    await expect(page.locator("body")).toHaveClass(/remote-mode/);
    await expect(remoteButton).toHaveClass(/active/);
    await expect(localButton).not.toHaveClass(/active/);
    await expect(page.locator("#context-kicker")).toHaveText("Tenant · Acme");
    await expect(page.locator("#context-meta")).toHaveText(
      "operator: security@acme · 只读"
    );
    await expect(page.locator("#context-status")).toHaveText("只读模式");
    await expect(page.locator("#context-status")).toHaveClass(/info/);
    await expect(operationsTab).toBeVisible();

    await localButton.click();

    await expect(page.locator("body")).not.toHaveClass(/remote-mode/);
    await expect(localButton).toHaveClass(/active/);
    await expect(page.locator("#context-kicker")).toHaveText("仓库");
    await expect(page.locator("#context-status")).toHaveText("需要处理");
    await expect(page.locator("#page-overview")).toHaveClass(/active/);
    await expect(operationsTab).toBeHidden();
  });
});
