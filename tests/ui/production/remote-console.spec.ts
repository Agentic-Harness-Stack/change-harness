import {
  addRemoteSession,
  expect,
  expectNoHorizontalScroll,
  expectNoSeriousAxeViolations,
  gotoRemote,
  setViewport,
  startPythonFixture,
  test,
  type StartedFixture
} from "../fixtures/production";

let fixture: StartedFixture;
let emptyEvidenceFixture: StartedFixture;
let storeErrorFixture: StartedFixture;

test.beforeAll(async () => {
  [fixture, emptyEvidenceFixture, storeErrorFixture] = await Promise.all([
    startPythonFixture("remote_ui_fixture.py"),
    startPythonFixture("remote_ui_fixture.py", ["--scenario", "empty-evidence"]),
    startPythonFixture("remote_ui_fixture.py", ["--scenario", "store-error"])
  ]);
});

test.afterAll(async () => {
  await Promise.all([
    fixture?.stop(),
    emptyEvidenceFixture?.stop(),
    storeErrorFixture?.stop()
  ]);
});

const ROUTES = [
  { path: "/ui/", title: "仓库保护概览", nav: "概览" },
  { path: "/ui/config", title: "仓库配置", nav: "配置" },
  { path: "/ui/evidence", title: "证据与验证", nav: "证据" },
  { path: "/ui/audit", title: "租户审计", nav: "审计" },
  { path: "/ui/publication", title: "发布与证据", nav: "发布" },
  { path: "/ui/setup", title: "接入状态", nav: "接入" },
  { path: "/ui/trust", title: "仓库信任", nav: "信任" },
  { path: "/ui/help", title: "帮助与术语", nav: "帮助" }
] as const;

type Route = (typeof ROUTES)[number];

async function openRemoteRoute(
  page: import("@playwright/test").Page,
  route: Route,
  ready = fixture.ready
) {
  await gotoRemote(page, ready, route.path);
  await expect(page.locator("#main h1")).toHaveText(route.title);
  await expect(
    page.getByRole("navigation", { name: "页面导航" }).getByRole("link", { name: route.nav, exact: true })
  ).toHaveAttribute("aria-current", "page");
}

test.describe("remote login boundary", () => {
  test("renders the real login page and starts the real OAuth redirect", async ({ page }) => {
    await gotoRemote(page, fixture.ready, "/ui/login");
    await expect(page.locator("#main h1")).toHaveText("登录");
    await expect(page.getByRole("link", { name: "使用 GitHub 登录", exact: true })).toHaveAttribute(
      "href",
      "/ui/login/start"
    );
    await expectNoSeriousAxeViolations(page, "remote login");

    const start = await page.request.get(`${fixture.ready.url}/ui/login/start`, {
      maxRedirects: 0
    });
    expect([303, 307]).toContain(start.status());
    expect(start.headers()["location"] ?? "").toMatch(
      /^https:\/\/github\.com\/login\/oauth\/authorize\?/
    );
  });

  test("renders the login page in dark mode at 1280x800 without overflow", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await setViewport(page, 1280, 800);
    await gotoRemote(page, fixture.ready, "/ui/login");

    await expect(page.locator("#main h1")).toHaveText("登录");
    await expectNoHorizontalScroll(page, "remote login dark at 1280x800");
    await expectNoSeriousAxeViolations(page, "remote login dark");
  });
});

test.describe("authenticated remote UI", () => {
  test.beforeEach(async ({ context }) => {
    await addRemoteSession(context, fixture.ready);
  });

  test("keyboard walkthrough reaches skip link, main landmarks, and evidence link", async ({
    page
  }) => {
    await gotoRemote(page, fixture.ready, "/ui/");
    await expect(page.locator("h1")).toHaveCount(1);

    await page.keyboard.press("Tab");
    await expect
      .poll(() => page.evaluate(() => document.activeElement?.textContent?.trim() || ""))
      .toBe("跳到主要内容");
    await page.keyboard.press("Enter");
    await expect(page.locator("#main h1")).toHaveText("仓库保护概览");

    await page.getByRole("link", { name: "查看证据", exact: true }).first().focus();
    await page.keyboard.press("Enter");
    await expect(page.locator("#main h1")).toHaveText("证据与验证");
  });

  test("renders the dashboard with tenant, repository, operator, and read-only posture", async ({
    page
  }) => {
    await openRemoteRoute(page, ROUTES[0]);

    await expect(page.locator(".context-title")).toHaveText("acme/remote-ui");
    await expect(page.locator(".context-meta")).toContainText("租户 tenant-ui-browser");
    await expect(page.locator(".context-meta")).toContainText("操作员 operator-ui-browser");
    await expect(page.locator(".readonly-badge")).toHaveText("只读");
    await expect(page.locator("#main .status-hero h2")).toHaveText("这个仓库受 Change Harness 保护");
    await expect(page.locator("#main .status-hero .status-pill")).toHaveText("保护已生效");
    await expect(page.locator("#main .status-hero")).toContainText("评审、授权与验证均通过");
    const statusPanel = page.locator("#main .panel").filter({ hasText: "状态判定" });
    await expect(statusPanel.locator(".badges")).toContainText("已批准");
    await expect(statusPanel.locator(".badges")).toContainText("已授权");
    await expect(statusPanel.locator(".badges")).toContainText("已验证");
    await expect(page.locator("#main .evidence")).toContainText("Gate run");
    await expect(page.locator("#main .evidence")).toContainText("sha256:");
  });

  test("renders the read-only configuration page", async ({ page }) => {
    await openRemoteRoute(page, ROUTES[1]);

    await expect(page.locator("#main")).toContainText("只读视图");
    await expect(page.locator("#main table.config")).toContainText("change-harness/verdict");
    await expect(page.locator("#main table.config")).toContainText("影子模式");
    await expect(page.locator('#main textarea, #main input[type="text"]')).toHaveCount(0);
  });

  test("redacts secret-looking config keys, values, paths, and tokens", async ({ page }) => {
    await openRemoteRoute(page, ROUTES[1]);

    const redaction = fixture.ready.redaction as {
      token: string;
      path: string;
      private_key_marker: string;
    };
    const html = await page.content();
    const text = await page.locator("body").innerText();

    for (const secret of [redaction.token, redaction.path, redaction.private_key_marker]) {
      expect(secret).toBeTruthy();
      expect(html, "remote HTML must not contain injected secrets").not.toContain(secret);
      expect(text, "remote text must not contain injected secrets").not.toContain(secret);
    }

    await expect(page.locator("#main table.config")).toContainText("[redacted]");
    await expect(page.locator("#main table.config")).not.toContainText("token");
    await expect(page.locator("#main table.config")).not.toContainText("private_key");
  });

  test("does not claim protection from good statuses when the evidence set is empty", async ({
    context,
    page
  }) => {
    await addRemoteSession(context, emptyEvidenceFixture.ready);
    await gotoRemote(page, emptyEvidenceFixture.ready, "/ui/");

    await expect(page.locator("#main .status-hero h2")).toHaveText("保护状态尚未确认");
    await expect(page.locator("#main .status-hero .status-pill")).toHaveText("待验证");
    await expect(page.locator("#main .status-hero h2")).not.toHaveText("保护已生效");
    const statusPanel = page.locator("#main .panel").filter({ hasText: "状态判定" });
    await expect(statusPanel.locator(".badges")).toContainText("已批准");
    await expect(statusPanel.locator(".badges")).toContainText("已授权");
    await expect(statusPanel.locator(".badges")).toContainText("已验证");

    await expect(page.locator("#main .empty")).toContainText("暂无证据记录。");
    await openRemoteRoute(page, ROUTES[2], emptyEvidenceFixture.ready);
    await expect(page.locator("#main .empty")).toContainText("暂无证据记录。");
  });

  test("renders evidence records and digests", async ({ page }) => {
    await openRemoteRoute(page, ROUTES[2]);

    await expect(page.locator("#main .summary-card")).toHaveCount(3);
    await expect(page.locator("#main .evidence")).toContainText("Gate run");
    await expect(page.locator("#main .evidence")).toContainText("Root pin");
    await expect(
      page.locator("#main .evidence").getByRole("link", { name: "Gate run", exact: true })
    ).toHaveAttribute("href", "https://evidence.example.test/run/ui-browser");
    await expect(page.locator("#main .evidence code.digest").first()).toContainText("sha256:");
  });

  test("renders tenant audit events", async ({ page }) => {
    await openRemoteRoute(page, ROUTES[3]);

    await expect(page.locator("#main .section-title")).toHaveText("审计事件");
    await expect(page.locator("#main")).toContainText("登录");
    await expect(page.locator("#main")).toContainText("发布状态");
    await expect(page.locator("#main")).toContainText("operator-ui-browser");
    await expect(page.locator("#main")).toContainText("成功");
  });

  test("renders publication requests, publisher outcome, and decisions", async ({ page }) => {
    await openRemoteRoute(page, ROUTES[4]);

    await expect(page.locator("#main")).toContainText("只读发布与证据视图");
    await expect(page.locator("#main")).toContainText("发布请求");
    await expect(page.locator("#main")).toContainText("delivery-ui-browser");
    await expect(page.locator("#main")).toContainText("发布方结果");
    await expect(page.locator("#main")).toContainText("change-harness/verdict");
    await expect(page.locator("#main")).toContainText("最近裁决");
    await expect(page.locator("#main")).toContainText("发布结果已验证");
    await expect(page.locator("#main")).toContainText("门禁证据已验证");
    await expect(page.locator("#main")).not.toContainText("publication verified");
  });

  test("keeps tenant, repository, operator, read-only context, and no write form on every page", async ({
    page
  }) => {
    for (const route of ROUTES) {
      await openRemoteRoute(page, route);
      await expect(page.locator(".context-title")).toHaveText("acme/remote-ui");
      await expect(page.locator(".context-meta")).toContainText("租户 tenant-ui-browser");
      await expect(page.locator(".context-meta")).toContainText("操作员 operator-ui-browser");
      await expect(page.locator(".readonly-badge")).toHaveText("只读");
      await expect(page.locator('.side-context')).toContainText("tenant-ui-browser");
      await expect(page.locator('.side-context')).toContainText("acme/remote-ui");
      await expect(page.locator('.side-context')).toContainText("operator-ui-browser");
      await expect(page.locator('#main textarea, #main input[type="text"]')).toHaveCount(0);
      await expect(page.locator('#main form[action="/ui/config"]')).toHaveCount(0);
      await expect(page.locator('#main form[action="/ui/evidence"]')).toHaveCount(0);
    }
  });

  test("has no horizontal overflow at 1440x1024 and true 1280x800", async ({ page }) => {
    for (const viewport of [
      { width: 1440, height: 1024 },
      { width: 1280, height: 800 }
    ] as const) {
      await setViewport(page, viewport.width, viewport.height);
      expect(page.viewportSize()).toEqual(viewport);
      for (const route of ROUTES) {
        await openRemoteRoute(page, route);
        await expectNoHorizontalScroll(
          page,
          `remote ${route.path} at ${viewport.width}x${viewport.height}`
        );
      }
    }
  });

  test("has no serious or critical axe violations on every page", async ({ page }) => {
    for (const route of ROUTES) {
      await openRemoteRoute(page, route);
      await expectNoSeriousAxeViolations(page, `remote ${route.path}`);
    }
  });

  test("has dark-mode overflow and axe coverage across every page", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await setViewport(page, 1280, 800);
    expect(
      await page.evaluate(() => matchMedia("(prefers-color-scheme: dark)").matches)
    ).toBe(true);

    for (const route of ROUTES) {
      await openRemoteRoute(page, route);
      await expectNoSeriousAxeViolations(page, `dark remote ${route.path}`);
      await expectNoHorizontalScroll(page, `dark remote ${route.path} at 1280x800`);
    }
  });
});

test.describe("remote error boundaries", () => {
  async function consumeExpectedStatusError(consoleErrors: string[], status: number) {
    // Engines differ on whether an HTTP status is surfaced as a console
    // error. Never allow an unexpected extra error, but do not require one.
    await expect
      .poll(
        () =>
          consoleErrors.filter((entry) => entry.includes(`status of ${status}`))
            .length
      )
      .toBeLessThanOrEqual(1);
    consoleErrors.length = 0;
  }

  test("renders the unauthenticated error page in dark mode without overflow", async ({
    page,
    consoleErrors
  }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await setViewport(page, 1280, 800);
    await gotoRemote(page, fixture.ready, "/ui/");
    await consumeExpectedStatusError(consoleErrors, 401);

    await expect(page.locator("#main")).toContainText("需要登录");
    await expect(page.locator("#main")).toContainText("unauthenticated");
    await expectNoHorizontalScroll(page, "remote 401 dark at 1280x800");
    await expectNoSeriousAxeViolations(page, "remote 401 dark");
  });

  test("renders the tenant-denied 403 page in dark mode without overflow", async ({
    context,
    page,
    consoleErrors
  }) => {
    await addRemoteSession(context, fixture.ready);
    await page.emulateMedia({ colorScheme: "dark" });
    await setViewport(page, 1280, 800);
    await gotoRemote(page, fixture.ready, "/ui/?tenant=not-the-bound-tenant");
    await consumeExpectedStatusError(consoleErrors, 403);

    await expect(page.locator("#main")).toContainText("未获授权");
    await expect(page.locator("#main")).toContainText("tenant_denied");
    await expectNoHorizontalScroll(page, "remote 403 dark at 1280x800");
    await expectNoSeriousAxeViolations(page, "remote 403 dark");
  });

  test("renders the store-unavailable 503 page in dark mode without overflow", async ({
    context,
    page,
    consoleErrors
  }) => {
    await addRemoteSession(context, storeErrorFixture.ready);
    await page.emulateMedia({ colorScheme: "dark" });
    await setViewport(page, 1280, 800);
    await gotoRemote(page, storeErrorFixture.ready, "/ui/");
    await consumeExpectedStatusError(consoleErrors, 503);

    await expect(page.locator("#main")).toContainText("服务暂不可用");
    await expect(page.locator("#main")).toContainText("store_unavailable");
    await expectNoHorizontalScroll(page, "remote 503 dark at 1280x800");
    await expectNoSeriousAxeViolations(page, "remote 503 dark");
  });
});
