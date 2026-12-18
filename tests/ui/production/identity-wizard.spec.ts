import AxeBuilder from "@axe-core/playwright";
import {
  expect,
  expectNoHorizontalScroll,
  gotoLocalConsole,
  openLocalArea,
  startPythonFixture,
  test,
  type StartedFixture
} from "../fixtures/production";
import type { Page } from "@playwright/test";
import { readdirSync, readFileSync, rmSync } from "node:fs";
import path from "node:path";

async function openIdentityFromConsole(page: Page): Promise<void> {
  await openLocalArea(page, "setup");
  await page.locator(".stepper .step").nth(1).click();
  await expect(page.locator(".identity-wizard")).toBeVisible();
}

async function openIdentityStep(page: Page, url: string): Promise<void> {
  await gotoLocalConsole(page, url);
  await openIdentityFromConsole(page);
}

async function expectIdentityAxe(page: Page, label: string): Promise<void> {
  const results = await new AxeBuilder({ page }).include(".identity-wizard").analyze();
  const violations = results.violations.filter(
    (violation) => violation.impact === "serious" || violation.impact === "critical"
  );
  expect(
    violations.map((violation) => ({
      id: violation.id,
      impact: violation.impact,
      help: violation.help,
      targets: violation.nodes.flatMap((node) => node.target.map(String))
    })),
    `${label} at ${page.url()}`
  ).toEqual([]);
}

function fixtureValue<T>(fixture: StartedFixture, key: string): T {
  return fixture.ready[key] as T;
}

async function apiPost(
  page: Page,
  fixture: StartedFixture,
  route: string,
  data: Record<string, unknown>
) {
  return page.request.post(`${fixtureValue<string>(fixture, "origin")}${route}`, {
    headers: {
      Authorization: `Bearer ${fixtureValue<string>(fixture, "token")}`,
      Origin: fixtureValue<string>(fixture, "origin")
    },
    data
  });
}

async function callbackGet(
  page: Page,
  fixture: StartedFixture,
  params: Record<string, string>
) {
  const query = new URLSearchParams(params).toString();
  return page.request.get(
    `${fixtureValue<string>(fixture, "callback")}?${query}`,
    { maxRedirects: 0, failOnStatusCode: false }
  );
}

test.describe("GitHub identity wizard", () => {
  let fixture: StartedFixture;

  test.beforeAll(async () => {
    fixture = await startPythonFixture("identity_ui_fixture.py", ["--host", "github"]);
  });

  test.afterAll(async () => {
    await fixture?.stop();
  });

  test("renders ordered cards, template state, environment/reviewer guidance, and secondary recheck", async ({
    page
  }) => {
    await openIdentityStep(page, fixture.ready.url);

    const cards = page.locator(".identity-card");
    await expect(cards).toHaveCount(4);
    await expect(cards.nth(0).locator("h3")).toContainText("Adjudicator App");
    await expect(cards.nth(1).locator("h3")).toContainText("Merger App");
    await expect(cards.nth(2).locator("h3")).toHaveText("admission 环境");
    await expect(cards.nth(3).locator("h3")).toHaveText("Reviewer 部署与席位");

    const badges = cards.locator(".status-pill");
    await expect(badges.nth(0)).toHaveText("模板占位，未安装/未验证");
    await expect(badges.nth(1)).toHaveText("模板占位，未安装/未验证");
    await expect(cards.nth(2)).toContainText("Deployment branch 只允许 main");
    await expect(cards.nth(2)).toContainText("管理员不能绕过（no admin bypass）");
    await expect(cards.nth(2)).toContainText("10 个 CHANGE_HARNESS_* environment secrets");
    await expect(cards.nth(3)).toContainText("默认 triple（3 个独立评审席）");
    await expect(cards.nth(3)).toContainText("dual（2 个自动评审席");
    await expect(cards.nth(3)).toContainText("C0");
    await expect(cards.nth(3)).toContainText("R1/pilot");
    await expect(cards.nth(3)).toContainText("reviewer 密钥待自动生成");

    // Only two primary identity actions; environment and reviewer actions are secondary.
    const primary = page.locator(".identity-wizard .btn-primary");
    await expect(primary).toHaveCount(2);
    await expect(primary.nth(0)).toHaveText("创建准入身份");
    await expect(primary.nth(1)).toHaveText("创建合并身份");
    await expect(cards.nth(0)).toContainText("私钥只在 GitHub 创建/回调时写入本地 SecretStore 引用");
    await expect(cards.nth(0)).toContainText("浏览器不会要求你粘贴私钥");
    await expect(cards.nth(0)).toContainText("固定角色权限（只读）");

    // App cards never accept permission tables, App IDs, installation IDs, or private keys.
    for (const index of [0, 1, 2]) {
      await expect(cards.nth(index).locator("input, textarea, select")).toHaveCount(0);
    }
    // Reviewer deployment is a real UI flow: masked cloud API keys only, no manual public-key fields.
    await expect(cards.nth(3).locator("#reviewer-assurance")).toHaveValue("triple");
    await expect(cards.nth(3).locator(".reviewer-registration-seat")).toHaveCount(3);
    await expect(cards.nth(3).locator('input[type="password"]')).toHaveCount(2);
    await expect(cards.nth(3).locator("#reviewer-register-0-public_key")).toHaveCount(0);
    await expect(cards.nth(3).locator("#reviewer-register-0-public_key_file")).toHaveCount(0);
    await expect(cards.nth(3).locator("#reviewer-register-0-keygen-replace")).toHaveCount(0);
    await expect(cards.nth(3)).not.toContainText("ch reviewer setup");
    await expect(cards.nth(3)).not.toContainText("ch reviewer add");

    // Refresh is only a secondary recheck at the end, never the install action.
    const recheck = page.locator(".step-recheck");
    await expect(recheck.locator("h3")).toHaveText("重新检查保护状态");
    await expect(recheck.getByRole("button", { name: "重新检查状态", exact: true })).toHaveClass(
      /btn-ghost/
    );
    await expect(recheck).toContainText("ch protection refresh");
    await expect(recheck).toContainText("不会安装 App，也不会登记身份");
    await expect(page.locator(".identity-wizard")).not.toContainText("ch protection refresh");

    // Never claim protection on the identity step.
    await expect(page.locator(".step-panel").getByText("已受保护", { exact: true })).toHaveCount(0);
    await expect(page.locator(".step-panel").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await expect(cards.nth(0).locator(".status-pill")).not.toHaveText(/已验证|已安装/);

    const width = await page.locator(".identity-wizard").evaluate((node) => node.getBoundingClientRect().width);
    expect(width).toBeLessThanOrEqual(881);
    await expectNoHorizontalScroll(page, "identity wizard");
    await expectIdentityAxe(page, "identity wizard");
  });

  test("folds handoff until apps are installed and exposes an accessible toggle", async ({
    page
  }) => {
    await openIdentityStep(page, fixture.ready.url);
    const handoff = page.locator("#identity-handoff-group");
    const toggle = page.locator("#identity-handoff-toggle");
    await expect(handoff).toBeHidden();
    await expect(toggle).toHaveAttribute("aria-expanded", "false");

    await toggle.click();
    await expect(handoff).toBeVisible();
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expect(page.locator("#reviewer-assurance")).toBeVisible();

    await toggle.click();
    await expect(handoff).toBeHidden();
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
  });

  test("runs GitHub create, callback, install states without leaking secrets or claiming verification", async ({
    page,
    context
  }) => {
    await openIdentityStep(page, fixture.ready.url);

    let consentUrl = "";
    let installUrl = "";
    let manifest: { default_permissions?: Record<string, string> } | undefined;
    await context.route("https://github.com/**", async (route) => {
      const request = route.request();
      const url = request.url();
      if (url.includes("/installations/new")) installUrl = url;
      else consentUrl = url;
      if (request.method() === "POST") {
        const form = new URLSearchParams(request.postData() ?? "");
        const raw = form.get("manifest");
        if (raw) {
          manifest = JSON.parse(raw) as { default_permissions?: Record<string, string> };
        }
      }
      await route.fulfill({
        status: 200,
        contentType: "text/html",
        body: "<!doctype html><title>GitHub stub</title><body>GitHub stub</body>"
      });
    });

    const [authTab] = await Promise.all([
      page.waitForEvent("popup"),
      page.getByRole("button", { name: "创建准入身份", exact: true }).click()
    ]);
    await expect.poll(() => consentUrl).toContain("https://github.com/settings/apps/new");
    const consent = new URL(consentUrl);
    const state = consent.searchParams.get("state") ?? "";
    expect(state.length).toBeGreaterThan(20);
    await expect.poll(() => manifest?.default_permissions).toEqual({
      checks: "write",
      contents: "read",
      metadata: "read",
      pull_requests: "read"
    });
    await authTab.waitForLoadState("domcontentloaded");

    // CSR F: a wrong state must not create an identity or consume the real state.
    const wrongState = await callbackGet(page, fixture, {
      code: "browser-code",
      state: "wrong-state"
    });
    expect(wrongState.status()).toBe(400);
    expect((await wrongState.json()).error.code).toBe("ui.identity.state_invalid");

    const created = await callbackGet(page, fixture, {
      code: "browser-code",
      state
    });
    expect(created.status()).toBe(302);
    const createdLocation = created.headers()["location"] ?? "";
    expect(createdLocation).toContain("/#token=");
    expect(createdLocation).toContain(
      `&next=/r/${fixtureValue<string>(fixture, "repo_id")}/setup?step=identity`
    );
    expect(createdLocation).not.toContain("browser-code");

    await page.goto(fixture.ready.url);
    await expect(page.locator("#main")).toBeVisible();
    await page.evaluate((repoId) => {
      window.location.hash = `#/r/${repoId}/setup?step=identity`;
    }, fixtureValue<string>(fixture, "repo_id"));
    await expect(page.locator(".identity-wizard")).toBeVisible();
    const adjudicator = page.locator("#identity-app-adjudicator");
    await expect(adjudicator.locator(".status-pill")).toHaveText("已创建，等待安装点击");
    await expect(adjudicator).toContainText("已创建；私钥等凭据只写入本地 SecretStore 引用");
    const installLink = adjudicator.getByRole("link", { name: "打开 GitHub 完成安装", exact: true });
    await expect(installLink).toBeVisible();
    await expect(installLink).toHaveAttribute("href", /installations\/new\?state=/);

    const content = await page.locator("body").innerText();
    expect(content).not.toContain("BROWSER-PRIVATE-KEY-ADJUDICATOR");
    expect(content).not.toContain("BROWSER-CLIENT-SECRET");
    const appsFile = readFileSync(
      path.join(fixtureValue<string>(fixture, "root"), "root", "apps.yaml"),
      "utf8"
    );
    expect(appsFile).toContain("acme-change-harness-adjudicator");
    expect(appsFile).toContain("11111");
    expect(appsFile).toContain("installation_id: 0");
    expect(appsFile).not.toContain("BROWSER-PRIVATE-KEY");
    const setupResponse = await page.request.get(
      `${fixtureValue<string>(fixture, "origin")}/api/v1/repos/${fixtureValue<string>(fixture, "repo_id")}/setup`,
      { headers: { Authorization: `Bearer ${fixtureValue<string>(fixture, "token")}` } }
    );
    const setupText = await setupResponse.text();
    expect(setupText).not.toContain("BROWSER-PRIVATE-KEY");
    expect(setupText).not.toContain("BROWSER-CLIENT-SECRET");
    expect(setupText).not.toContain("BROWSER-WEBHOOK-SECRET");

    await expect(page.locator(".identity-wizard").getByText("已验证", { exact: true })).toHaveCount(0);
    await expect(page.locator(".step-panel").getByText("已受保护", { exact: true })).toHaveCount(0);

    await installLink.click();
    await expect.poll(() => installUrl).toContain("/installations/new?state=");
    const installState = new URL(installUrl).searchParams.get("state") ?? "";
    expect(installState).toBe(state);
    await page.waitForLoadState("domcontentloaded");

    const installed = await callbackGet(page, fixture, {
      installation_id: "99999",
      setup_action: "install",
      state
    });
    expect(installed.status()).toBe(302);

    await page.goto("about:blank");
    await gotoLocalConsole(page, fixture.ready.url);
    await openIdentityFromConsole(page);
    await expect(adjudicator.locator(".status-pill")).toHaveText("已安装，未验证权限");
    await expect(adjudicator).toContainText("尚未完成权限验证");
    await expect(adjudicator.locator(".status-pill")).not.toHaveText("已验证");
    await expect(page.locator(".step-panel").getByText("已受保护", { exact: true })).toHaveCount(0);
    await expect(page.locator(".step-panel").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "下一步：创建合并身份", exact: true })
    ).toBeVisible();
    const installedApps = readFileSync(
      path.join(fixtureValue<string>(fixture, "root"), "root", "apps.yaml"),
      "utf8"
    );
    expect(installedApps).toContain("installation_id: 99999");
    expect(installedApps).not.toContain("BROWSER-PRIVATE-KEY");
    const stateDir = fixtureValue<string>(fixture, "state_dir");
    const stateFiles = readdirSync(stateDir).filter((name) => name.endsWith(".json"));
    expect(stateFiles.length).toBeGreaterThan(0);
    for (const name of stateFiles) {
      const stateFile = readFileSync(path.join(stateDir, name), "utf8");
      expect(stateFile).not.toContain("BROWSER-PRIVATE-KEY");
      expect(stateFile).not.toContain("BROWSER-CLIENT-SECRET");
    }
  });
});

test.describe("identity missing and locally registered states", () => {
  let fixture: StartedFixture;

  test.beforeAll(async () => {
    fixture = await startPythonFixture("identity_ui_fixture.py", ["--host", "github"]);
  });

  test.afterAll(async () => {
    await fixture?.stop();
  });

  test("shows missing, template, and registered states truthfully without installed claims", async ({
    page
  }) => {
    rmSync(path.join(fixtureValue<string>(fixture, "root"), "root", "apps.yaml"));
    await openIdentityStep(page, fixture.ready.url);
    const cards = page.locator(".identity-card");
    await expect(cards.nth(0).locator(".status-pill")).toHaveText("未创建，未安装/未验证");
    await expect(cards.nth(1).locator(".status-pill")).toHaveText("未创建，未安装/未验证");
    await expect(cards.nth(0)).toContainText("尚未创建该身份");

    const preview = await apiPost(
      page,
      fixture,
      `/api/v1/repos/${fixtureValue<string>(fixture, "repo_id")}/actions/apps`,
      {
        preview: true,
        role: "adjudicator",
        slug: "acme-adjudicator",
        app_id: "12345",
        installation_id: "67890"
      }
    );
    expect(preview.status()).toBe(200);
    const previewDoc = await preview.json();
    const write = await apiPost(
      page,
      fixture,
      `/api/v1/repos/${fixtureValue<string>(fixture, "repo_id")}/actions/apps`,
      {
        preview: false,
        role: "adjudicator",
        slug: "acme-adjudicator",
        app_id: "12345",
        installation_id: "67890",
        preview_token: previewDoc.preview_token
      }
    );
    expect(write.status()).toBe(200);

    await page.reload();
    await openIdentityFromConsole(page);
    await expect(cards.nth(0).locator(".status-pill")).toHaveText("已登记，未验证");
    await expect(cards.nth(0)).toContainText("不会声称已安装或已验证");
    await expect(cards.nth(0).locator(".status-pill")).not.toHaveText("已安装，未验证权限");
    await expect(cards.nth(1).locator(".status-pill")).toHaveText("模板占位，未安装/未验证");
    await expect(page.locator(".step-panel").getByText("已受保护", { exact: true })).toHaveCount(0);
  });
});

test.describe("GitLab identity guidance", () => {
  let fixture: StartedFixture;

  test.beforeAll(async () => {
    fixture = await startPythonFixture("identity_ui_fixture.py", ["--host", "gitlab"]);
  });

  test.afterAll(async () => {
    await fixture?.stop();
  });

  test("shows adapter guidance and no fake GitHub App or install button", async ({ page }) => {
    await openIdentityStep(page, fixture.ready.url);
    await expect(page.locator(".identity-wizard")).toContainText("GitLab");
    const cards = page.locator(".identity-card");
    await expect(cards).toHaveCount(4);
    await expect(cards.nth(0)).toContainText("GitLab 使用独立 bot / service account 与受保护变量");
    await expect(cards.nth(0)).toContainText("access token");
    await expect(cards.nth(0)).toContainText("webhook");
    await expect(cards.nth(0)).toContainText("protected variable");
    await expect(cards.nth(1)).toContainText("adjudicator 只发布 commit status");
    await expect(page.getByRole("button", { name: "创建准入身份", exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "创建合并身份", exact: true })).toHaveCount(0);
    await expect(page.locator('a[href*="github.com/settings/apps/new"]')).toHaveCount(0);
    await expect(page.getByRole("link", { name: "打开 GitLab 身份指南", exact: true })).toHaveCount(2);
    await expect(page.locator(".identity-wizard").getByText("已受保护", { exact: true })).toHaveCount(0);
    await expectIdentityAxe(page, "GitLab identity guidance");
  });
});

test.describe("Gerrit identity guidance", () => {
  let fixture: StartedFixture;

  test.beforeAll(async () => {
    fixture = await startPythonFixture("identity_ui_fixture.py", ["--host", "gerrit"]);
  });

  test.afterAll(async () => {
    await fixture?.stop();
  });

  test("shows unsupported guidance and no fake flow", async ({ page }) => {
    await openIdentityStep(page, fixture.ready.url);
    await expect(page.locator(".identity-wizard")).toContainText("Gerrit");
    const cards = page.locator(".identity-card");
    await expect(cards.nth(0)).toContainText("Gerrit 尚不支持自动创建身份");
    await expect(cards.nth(0)).toContainText("不会伪造这些流程");
    await expect(page.getByRole("button", { name: "创建准入身份", exact: true })).toHaveCount(0);
    await expect(page.locator('a[href*="github.com/settings/apps/new"]')).toHaveCount(0);
    await expect(page.getByRole("link", { name: "查看 Gerrit 身份限制", exact: true })).toHaveCount(2);
    await expect(page.locator(".identity-wizard").getByText("已受保护", { exact: true })).toHaveCount(0);
    await expectIdentityAxe(page, "Gerrit identity guidance");
  });
});
