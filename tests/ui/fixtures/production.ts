import AxeBuilder from "@axe-core/playwright";
import { expect, test as base, type BrowserContext, type Page } from "@playwright/test";
import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const FIXTURE_DIR = fileURLToPath(new URL(".", import.meta.url));
const REPO_ROOT = path.resolve(FIXTURE_DIR, "../../..");

export type ReadyPayload = {
  url: string;
  [key: string]: unknown;
};

export type StartedFixture = {
  ready: ReadyPayload;
  stop: () => Promise<void>;
};

type UiFixtures = {
  consoleErrors: string[];
};

export const test = base.extend<UiFixtures>({
  consoleErrors: [
    async ({ page }, use) => {
      const errors: string[] = [];
      await page.route("**/favicon.ico", (route) =>
        route.fulfill({ status: 204, body: "" })
      );
      page.on("console", (message) => {
        if (message.type() !== "error") return;
        const text = message.text();
        // AxeBuilder injects a diagnostic stylesheet into the page; WebKit
        // reports its CSP refusal as a console error even though the application
        // itself made no style change. Keep real app CSP errors, ignore only
        // this diagnostics-injection message.
        if (
          text.includes("Refused to apply a stylesheet") &&
          text.includes("style-src directive")
        ) {
          return;
        }
        // Fixture teardown can leave a poller in flight after the local server
        // has stopped; those network transport errors are test shutdown noise,
        // not UI console errors. Explicit transport-error tests still assert
        // their own state in the page.
        if (
          text.includes("Failed to load resource") &&
          /net::ERR_(CONNECTION_REFUSED|CONNECTION_RESET|SOCKET_NOT_CONNECTED)/.test(text)
        ) {
          return;
        }
        if (
          text.includes("status of 404") &&
          /\/api\/v1\/repos\/[^/]+\/(detection|ci-guidance|ci-binding|repair-plan)$/.test(
            message.location().url ?? ""
          )
        ) {
          return;
        }
        if (
          text.includes("status of 400") &&
          /\/api\/v1\/repos\/[^/]+\/(identity\/environment\/sync|actions\/ci-binding|actions\/repair-config|repair-plan)$/.test(
            message.location().url ?? ""
          )
        ) {
          return;
        }
        errors.push(`console: ${text}`);
      });
      page.on("pageerror", (error) => {
        errors.push(`pageerror: ${error.message}`);
      });
      await use(errors);
      expect.soft(errors, "the production UI must not emit browser console errors").toEqual([]);
    },
    { auto: true }
  ]
});

export { expect };

function pythonPath(): string {
  return [
    path.join(REPO_ROOT, "src"),
    path.join(REPO_ROOT, "services/control-plane/src"),
    process.env.PYTHONPATH ?? ""
  ]
    .filter(Boolean)
    .join(path.delimiter);
}

export async function startPythonFixture(
  script: string,
  args: string[] = [],
  timeoutMs = 30_000
): Promise<StartedFixture> {
  const command = process.env.UI_PYTHON ?? "python3";
  const child: ChildProcessWithoutNullStreams = spawn(
    command,
    ["-u", path.join(FIXTURE_DIR, script), ...args],
    {
      cwd: REPO_ROOT,
      env: { ...process.env, PYTHONPATH: pythonPath() },
      stdio: ["ignore", "pipe", "pipe"]
    }
  );
  child.stdout.setEncoding("utf8");
  child.stderr.setEncoding("utf8");

  let stderr = "";
  child.stderr.on("data", (chunk: string) => {
    stderr += chunk;
  });

  const ready = await new Promise<ReadyPayload>((resolve, reject) => {
    let buffer = "";
    let settled = false;
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      reject(new Error(`${script} did not report READY within ${timeoutMs}ms\n${stderr}`));
    }, timeoutMs);

    child.stdout.on("data", (chunk: string) => {
      buffer += chunk;
      let newline = buffer.indexOf("\n");
      while (newline >= 0) {
        const line = buffer.slice(0, newline).trim();
        buffer = buffer.slice(newline + 1);
        newline = buffer.indexOf("\n");
        if (!line.startsWith("READY ")) continue;
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        try {
          resolve(JSON.parse(line.slice("READY ".length)) as ReadyPayload);
        } catch (error) {
          reject(new Error(`invalid READY payload from ${script}: ${String(error)}\n${line}`));
        }
      }
    });

    child.once("exit", (code, signal) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      reject(
        new Error(
          `${script} exited before READY (code=${code ?? "null"}, signal=${signal ?? "null"})\n${stderr}`
        )
      );
    });
  });

  const stop = async (): Promise<void> => {
    if (child.exitCode !== null || child.signalCode !== null) return;
    await new Promise<void>((resolve) => {
      const timer = setTimeout(() => {
        child.kill("SIGKILL");
      }, 5_000);
      child.once("exit", () => {
        clearTimeout(timer);
        resolve();
      });
      child.kill("SIGTERM");
    });
  };

  return { ready, stop };
}

export async function gotoLocalConsole(page: Page, url: string): Promise<void> {
  await page.goto(url);
  await expect(page.locator("#view .hero"), "the real local console must render the overview").toBeVisible();
  await expect(page.locator("#view .hero .status-pill")).toBeVisible();
}

export const LOCAL_AREAS = {
  overview: { button: "概览", title: "仓库保护状态" },
  detection: { button: "检测", title: "仓库检测" },
  setup: { button: "接入", title: "仓库接入" },
  evidence: { button: "证据", title: "证据与验证" },
  trust: { button: "信任与权限", title: "仓库信任配置" },
  operations: { button: "实例运维", title: "Change Harness 实例" }
} as const;

export type LocalArea = keyof typeof LOCAL_AREAS;

export async function openLocalArea(page: Page, area: LocalArea): Promise<void> {
  const target = LOCAL_AREAS[area];
  const nav = page.getByRole("navigation", { name: "仓库区域" });
  await nav.getByRole("button", { name: target.button, exact: true }).click();
  if (area === "overview") {
    await expect(page.locator("#view .hero")).toBeVisible();
    await expect(page.locator("#view .hero .status-pill")).toBeVisible();
    return;
  }
  await expect(page.locator("#view .page-title")).toHaveText(target.title);
}

export const LOCAL_VIEWS = {
  repos: { button: "全部仓库", title: "全部仓库" },
  help: { button: "帮助与术语", title: "帮助与术语" }
} as const;

export type LocalView = keyof typeof LOCAL_VIEWS;

export async function openLocalView(page: Page, view: LocalView): Promise<void> {
  const target = LOCAL_VIEWS[view];
  const sidebar = page.locator(".sidebar");
  await sidebar.getByRole("button", { name: target.button, exact: true }).click();
  await expect(page.locator("#view .page-title")).toHaveText(target.title);
}

export async function openLocalOverview(page: Page): Promise<void> {
  await page.locator(".repo-row[data-repo-id]").first().click();
  await expect(page.locator("#view .hero")).toBeVisible();
  await expect(page.locator("#view .hero .status-pill")).toBeVisible();
}

export function localSessionToken(url: string): string {
  const fragment = new URL(url).hash.replace(/^#/, "");
  return new URLSearchParams(fragment).get("token") ?? "";
}


export async function addRemoteSession(
  context: BrowserContext,
  ready: ReadyPayload
): Promise<void> {
  const session = ready.session as {
    name: string;
    value: string;
    domain: string;
    path: string;
    secure: boolean;
    httpOnly: boolean;
    sameSite: "Lax" | "Strict" | "None";
  };
  await context.addCookies([session]);
}

export async function gotoRemote(page: Page, ready: ReadyPayload, route = "/ui/"): Promise<void> {
  await page.goto(`${ready.url}${route}`);
  await expect(page.locator("#main")).toBeVisible();
}

export async function expectNoHorizontalScroll(page: Page, label: string): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  );
  expect(
    overflow,
    `${label} must not scroll horizontally at ${String(page.viewportSize()?.width)}px`
  ).toBeLessThanOrEqual(0);
}

export async function setViewport(
  page: Page,
  width: number,
  height = 1024
): Promise<void> {
  await page.setViewportSize({ width, height });
  expect(page.viewportSize()).toEqual({ width, height });
}

export type AxeViolation = {
  id: string;
  impact: string | null;
  help: string;
  targets: string[];
};

export async function seriousOrCriticalAxeViolations(page: Page): Promise<AxeViolation[]> {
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

export async function expectNoSeriousAxeViolations(page: Page, label: string): Promise<void> {
  const violations = await seriousOrCriticalAxeViolations(page);
  const detail = violations
    .map((violation) => `- [${violation.impact}] ${violation.id}: ${violation.help} (${violation.targets.join(", ")})`)
    .join("\n");
  expect(violations, `${label} at ${page.url()}\n${detail}`).toEqual([]);
}
