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

test.beforeAll(async () => {
  fixture = await startPythonFixture("remote_ui_fixture.py");
});

test.afterAll(async () => {
  await fixture?.stop();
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

async function openRemoteRoute(page: import("@playwright/test").Page, route: Route) {
  await gotoRemote(page, fixture.ready, route.path);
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
});

test.describe("authenticated remote UI", () => {
  test.beforeEach(async ({ context }) => {
    await addRemoteSession(context, fixture.ready);
  });

  test("renders the dashboard with tenant, repository, operator, and read-only posture", async ({
    page
  }) => {
    await openRemoteRoute(page, ROUTES[0]);

    await expect(page.locator(".context-title")).toHaveText("acme/remote-ui");
    await expect(page.locator(".context-meta")).toContainText("租户 tenant-ui-browser");
    await expect(page.locator(".context-meta")).toContainText("操作员 operator-ui-browser");
    await expect(page.locator(".readonly-badge")).toHaveText("只读");
    await expect(page.locator("#main .status-hero h2")).toHaveText("保护已生效");
    await expect(page.locator("#main .status-hero")).toContainText("评审、授权与验证均通过");
    const statusPanel = page.locator("#main .panel").filter({ hasText: "状态判定" });
    await expect(statusPanel.locator(".badges")).toContainText("approved");
    await expect(statusPanel.locator(".badges")).toContainText("granted");
    await expect(statusPanel.locator(".badges")).toContainText("verified");
    await expect(page.locator("#main .evidence")).toContainText("Gate run");
    await expect(page.locator("#main .evidence")).toContainText("sha256:");
  });

  test("renders the read-only configuration page", async ({ page }) => {
    await openRemoteRoute(page, ROUTES[1]);

    await expect(page.locator("#main")).toContainText("只读视图");
    await expect(page.locator("#main table.config")).toContainText("change-harness/verdict");
    await expect(page.locator('#main textarea, #main input[type="text"]')).toHaveCount(0);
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
    await expect(page.locator("#main")).toContainText("login");
    await expect(page.locator("#main")).toContainText("publish_status");
    await expect(page.locator("#main")).toContainText("operator-ui-browser");
    await expect(page.locator("#main")).toContainText("success");
  });

  test("renders publication requests, publisher outcome, and decisions", async ({ page }) => {
    await openRemoteRoute(page, ROUTES[4]);

    await expect(page.locator("#main")).toContainText("只读发布与证据视图");
    await expect(page.locator("#main")).toContainText("发布请求");
    await expect(page.locator("#main")).toContainText("delivery-ui-browser");
    await expect(page.locator("#main")).toContainText("发布方结果");
    await expect(page.locator("#main")).toContainText("change-harness/verdict");
    await expect(page.locator("#main")).toContainText("最近裁决");
    await expect(page.locator("#main")).toContainText("publication verified");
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

  test("has no horizontal overflow at 1440 and 1280", async ({ page }) => {
    for (const width of [1440, 1280] as const) {
      await setViewport(page, width);
      for (const route of ROUTES) {
        await openRemoteRoute(page, route);
        await expectNoHorizontalScroll(page, `remote ${route.path} at ${width}`);
      }
    }
  });

  test("has no serious or critical axe violations on every page", async ({ page }) => {
    for (const route of ROUTES) {
      await openRemoteRoute(page, route);
      await expectNoSeriousAxeViolations(page, `remote ${route.path}`);
    }
  });
});
