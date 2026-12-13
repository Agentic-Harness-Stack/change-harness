import AxeBuilder from "@axe-core/playwright";
import { expect, test as base, type Page, type TestInfo } from "@playwright/test";

const PROTOTYPE_PATH = "/index.html";

type UiFixtures = {
  consoleErrors: string[];
};

export const test = base.extend<UiFixtures>({
  consoleErrors: [
    async ({ page }, use) => {
      const errors: string[] = [];

      page.on("console", (message) => {
        if (message.type() === "error") {
          errors.push(`console: ${message.text()}`);
        }
      });
      page.on("pageerror", (error) => {
        errors.push(`pageerror: ${error.message}`);
      });

      await use(errors);

      expect
        .soft(errors, "the prototype must not emit browser console errors")
        .toEqual([]);
    },
    { auto: true }
  ]
});

export { expect };

export async function gotoPrototype(page: Page): Promise<void> {
  await page.goto(PROTOTYPE_PATH);
  await expect(page.locator("#page-overview")).toHaveClass(/active/);
}

export async function openPage(
  page: Page,
  name: "overview" | "setup" | "evidence" | "trust" | "operations" | "help"
): Promise<void> {
  const navTarget =
    name === "help"
      ? page.locator('.side-link[data-page="help"]')
      : page.locator(`.tab[data-page="${name}"]`);
  await navTarget.click();
  await expect(page.locator(`#page-${name}`)).toHaveClass(/active/);
  await expect(page.locator(`#page-${name}`)).toBeVisible();
}

export async function expectDesktopViewport(page: Page): Promise<void> {
  expect(page.viewportSize()).toEqual({ width: 1440, height: 1024 });
}

export async function expectNoHorizontalScroll(page: Page): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  );
  expect(overflow, "the desktop layout must not scroll horizontally").toBeLessThanOrEqual(0);
}

export type AxeViolationSummary = {
  id: string;
  impact: string | null;
  help: string;
  targets: string[];
};

export async function seriousOrCriticalAxeViolations(
  page: Page
): Promise<AxeViolationSummary[]> {
  const results = await new AxeBuilder({ page }).analyze();

  return results.violations
    .filter((violation) => violation.impact === "serious" || violation.impact === "critical")
    .map((violation) => ({
      id: violation.id,
      impact: violation.impact,
      help: violation.help,
      targets: violation.nodes.flatMap((node) => node.target.map(String))
    }));
}

export function formatAxeViolations(
  violations: AxeViolationSummary[],
  testInfo: TestInfo
): string {
  if (violations.length === 0) return "no serious or critical axe violations";

  const lines = violations.map(
    (violation) =>
      `- [${violation.impact}] ${violation.id}: ${violation.help} (${violation.targets.join(", ")})`
  );

  return `${lines.join("\n")}\n\nURL: ${testInfo.project.use.baseURL}${PROTOTYPE_PATH}`;
}

export async function expectNoSeriousAxeViolations(
  page: Page,
  testInfo: TestInfo
): Promise<void> {
  const violations = await seriousOrCriticalAxeViolations(page);
  expect(violations, formatAxeViolations(violations, testInfo)).toEqual([]);
}
