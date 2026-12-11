import {
  expectNoSeriousAxeViolations,
  gotoPrototype,
  openPage,
  test
} from "../fixtures/ui";

test.describe("axe serious and critical violations", () => {
  test("Overview has none", async ({ page }, testInfo) => {
    await gotoPrototype(page);
    await expectNoSeriousAxeViolations(page, testInfo);
  });

  test("Setup has none", async ({ page }, testInfo) => {
    await gotoPrototype(page);
    await openPage(page, "setup");
    await expectNoSeriousAxeViolations(page, testInfo);
  });

  test("Evidence has none", async ({ page }, testInfo) => {
    await gotoPrototype(page);
    await openPage(page, "evidence");
    await expectNoSeriousAxeViolations(page, testInfo);
  });

  test("Evidence drawer has none", async ({ page }, testInfo) => {
    await gotoPrototype(page);
    await openPage(page, "evidence");
    await page.locator(".evidence-row:not(.head)").first().click();
    await expectNoSeriousAxeViolations(page, testInfo);
  });

  test("Trust has none", async ({ page }, testInfo) => {
    await gotoPrototype(page);
    await openPage(page, "trust");
    await expectNoSeriousAxeViolations(page, testInfo);
  });

  test("Instance Operations in remote mode has none", async ({ page }, testInfo) => {
    await gotoPrototype(page);
    await page.locator('.mode-toggle [data-mode="remote"]').click();
    await openPage(page, "operations");
    await expectNoSeriousAxeViolations(page, testInfo);
  });

  test("Help has none", async ({ page }, testInfo) => {
    await gotoPrototype(page);
    await openPage(page, "help");
    await expectNoSeriousAxeViolations(page, testInfo);
  });
});
