import {
  expect,
  expectNoHorizontalScroll,
  expectNoSeriousAxeViolations,
  gotoLocalConsole,
  openLocalArea,
  startPythonFixture,
  test,
  type StartedFixture
} from "../fixtures/production";
import type { Page } from "@playwright/test";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";

const SECRET_MARKERS = [
  "BROWSER-APP-PRIVATE-KEY-MARKER",
  "BROWSER-MERGER-PRIVATE-KEY-MARKER",
  "BROWSER-EVIDENCE-KEY-MARKER",
  "BROWSER-EVIDENCE-PASSWORD-MARKER",
  "BROWSER-PERMIT-KEY-MARKER",
  "BROWSER-PERMIT-PASSWORD-MARKER",
  "ghs_ciSyncBrowserFixtureSecretInstallationToken"
];

const APP_SECRET_NAMES = [
  "CHANGE_HARNESS_APP_ID",
  "CHANGE_HARNESS_INSTALLATION_ID",
  "CHANGE_HARNESS_APP_PRIVATE_KEY",
  "CHANGE_HARNESS_MERGER_APP_ID",
  "CHANGE_HARNESS_MERGER_INSTALLATION_ID",
  "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY"
];

const SIGNING_SECRET_NAMES = [
  "CHANGE_HARNESS_EVIDENCE_KEY",
  "CHANGE_HARNESS_EVIDENCE_PASSWORD",
  "CHANGE_HARNESS_PERMIT_KEY",
  "CHANGE_HARNESS_PERMIT_PASSWORD"
];

function fixtureValue<T>(fixture: StartedFixture, key: string): T {
  return fixture.ready[key] as T;
}

function expectNoMarkers(text: string, label: string): void {
  for (const marker of SECRET_MARKERS) {
    expect(text, `${label} must not leak ${marker}`).not.toContain(marker);
  }
}

async function apiGet(page: Page, fixture: StartedFixture, route: string) {
  return page.request.get(`${fixtureValue<string>(fixture, "origin")}${route}`, {
    headers: { Authorization: `Bearer ${fixtureValue<string>(fixture, "token")}` }
  });
}

function syncAuditFiles(fixture: StartedFixture): string[] {
  const dir = fixtureValue<string>(fixture, "state_dir");
  if (!existsSync(dir)) return [];
  return readdirSync(dir).filter((name) => name.startsWith("environment-sync-"));
}

async function openIdentityStep(page: Page, fixture: StartedFixture): Promise<void> {
  await gotoLocalConsole(page, fixtureValue<string>(fixture, "url"));
  await openLocalArea(page, "setup");
  await page.locator(".stepper .step").nth(1).click();
  await expect(page.locator(".identity-wizard")).toBeVisible();
  if (await page.locator("#identity-handoff-group").isHidden()) {
    await page.locator("#identity-handoff-toggle").click();
  }
  await expect(page.locator("#identity-handoff-group")).toBeVisible();
  await expect(page.locator("#identity-environment")).toBeVisible();
}

function isSyncPost(request: { url(): string; method(): string; postDataJSON(): unknown }, preview: boolean): boolean {
  if (!request.url().includes("/identity/environment/sync") || request.method() !== "POST") {
    return false;
  }
  const body = request.postDataJSON() as Record<string, unknown> | null;
  return Boolean(body && body.preview === preview);
}

test.describe("admission environment secret sync", () => {
  let fixture: StartedFixture;

  test.beforeAll(async () => {
    fixture = await startPythonFixture("ci_sync_ui_fixture.py");
  });

  test.afterAll(async () => {
    await fixture?.stop();
  });

  test("shows secret name availability, previews, confirms, reruns idempotently, and never leaks values or protection claims", async ({
    page
  }) => {
    const repoId = fixtureValue<string>(fixture, "repo_id");
    const requests: Array<Record<string, unknown>> = [];
    page.on("request", (request) => {
      if (request.url().includes("/identity/environment/sync") && request.method() === "POST") {
        requests.push(request.postDataJSON() as Record<string, unknown>);
      }
    });
    await openIdentityStep(page, fixture);

    const panel = page.locator(".identity-sync-panel");
    await expect(panel).toHaveAttribute("data-environment-sync-state", "ready");
    await expect(panel).toContainText("App 凭据 6/6 已准备；签名密钥已准备");
    await expect(panel.getByText("本地可用，待同步", { exact: true })).toBeVisible();
    await expect(panel).toContainText("本机 GitHub CLI 认证");
    await expect(panel.getByText("预览时检查", { exact: true })).toBeVisible();
    await expect(panel).toContainText("需要本机 GitHub CLI 已登录且可访问该仓库");
    await expect(panel.locator(".identity-sync-secret")).toHaveCount(10);
    for (const name of [...APP_SECRET_NAMES, ...SIGNING_SECRET_NAMES]) {
      const row = panel.locator(`.identity-sync-secret[data-secret-name="${name}"]`);
      await expect(row).toHaveAttribute("data-secret-status", "available");
      await expect(row).toContainText("可用");
    }
    await expect(panel).toContainText("不接收或显示 secret 值");
    await expect(panel).toContainText("不会声称分支保护、verified 或 R2 已启用");
    await expect(panel.locator("input, textarea, select")).toHaveCount(0);
    const setupText = await apiGet(page, fixture, `/api/v1/repos/${repoId}/setup`).then((r) => r.text());
    expectNoMarkers(setupText, "setup API response");
    expectNoMarkers(await page.locator("body").innerText(), "identity page");
    expect(syncAuditFiles(fixture)).toHaveLength(0);
    await expect(page.locator(".identity-wizard").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await expect(page.locator(".identity-wizard").getByText("已受保护", { exact: true })).toHaveCount(0);
    await expect(page.locator(".identity-sync-panel .btn-primary")).toHaveCount(0);

    const previewButton = panel.locator("#environment-sync-preview");
    await expect(previewButton).toBeEnabled();
    const [previewResponse] = await Promise.all([
      page.waitForResponse((response) => {
        const request = response.request();
        return isSyncPost(request, true);
      }),
      previewButton.click()
    ]);
    const previewDocument = (await previewResponse.json()) as Record<string, unknown>;
    const previewToken = String(previewDocument.preview_token ?? "");
    expect(previewToken.length).toBeGreaterThan(10);
    expect(previewDocument.can_confirm).toBe(true);
    expect(previewDocument.protected).toBe(false);
    expect(previewDocument.verified).toBe(false);
    expect(previewDocument.protection_claimed).toBe(false);
    expectNoMarkers(JSON.stringify(previewDocument), "environment preview response");

    const drawer = page.locator("#drawer");
    await expect(drawer).toBeVisible();
    await expect(page.locator("#drawer-title")).toHaveText("预览 admission 环境与 App 凭据同步");
    await expect(drawer).toContainText("预览只读，确认后才会写入");
    await expect(drawer).toContainText("acme/demo");
    await expect(drawer).toContainText("admission");
    await expect(drawer).toContainText("main");
    await expect(drawer).toContainText("创建 admission 环境");
    await expect(drawer).toContainText("新增 1 条");
    await expect(drawer).toContainText("将写入的 App 凭据");
    await expect(drawer).toContainText("不会声称 verified、protected 或 R2 已启用");
    for (const name of [...APP_SECRET_NAMES, ...SIGNING_SECRET_NAMES]) {
      await expect(drawer).toContainText(name);
    }
    expectNoMarkers(await drawer.innerText(), "environment preview drawer");
    expect(await page.locator("body").innerText()).not.toContain(previewToken);
    await expect(page.locator("#environment-sync-auth").getByText("可用", { exact: true })).toBeVisible();
    await expect(drawer.locator("#environment-sync-confirm")).toBeEnabled();
    expect(syncAuditFiles(fixture)).toHaveLength(0);
    expect(requests[0]).toEqual({ preview: true });

    const [confirmResponse] = await Promise.all([
      page.waitForResponse((response) => {
        const request = response.request();
        return isSyncPost(request, false);
      }),
      drawer.locator("#environment-sync-confirm").click()
    ]);
    const confirmDocument = (await confirmResponse.json()) as Record<string, unknown>;
    expect(confirmDocument.status).toBe("synced");
    expect(confirmDocument.complete).toBe(true);
    expect(confirmDocument.protected).toBe(false);
    expect(confirmDocument.verified).toBe(false);
    expect(confirmDocument.protection_claimed).toBe(false);
    expectNoMarkers(JSON.stringify(confirmDocument), "environment confirm response");
    expect(requests[1]).toMatchObject({ preview: false, preview_token: previewToken });
    await expect(drawer).toBeHidden();

    const syncedPanel = page.locator(".identity-sync-panel");
    await expect(syncedPanel).toHaveAttribute("data-environment-sync-state", "synced");
    await expect(syncedPanel.getByText("已同步", { exact: true }).first()).toBeVisible();
    await expect(syncedPanel).toContainText("最近同步");
    await expect(syncedPanel).toContainText("不声称受保护或已验证");
    await expect(syncedPanel.locator(".identity-sync-secret")).toHaveCount(10);
    for (const name of [...APP_SECRET_NAMES, ...SIGNING_SECRET_NAMES]) {
      await expect(
        syncedPanel.locator(`.identity-sync-secret[data-secret-name="${name}"]`)
      ).toHaveAttribute("data-secret-status", "synced");
    }
    await expect(page.locator("#environment-sync-auth").getByText("可用", { exact: true })).toBeVisible();
    await expect(syncedPanel.getByText("已同步", { exact: true }).first()).toBeVisible();
    await expect(syncedPanel).toContainText("不会声称分支保护、verified 或 R2 已启用");
    await expect(page.locator(".identity-wizard").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await expect(page.locator(".identity-wizard").getByText("已受保护", { exact: true })).toHaveCount(0);
    await expect(page.locator(".identity-wizard").getByText("已验证", { exact: true })).toHaveCount(0);
    await expect(page.locator(".identity-wizard").getByText("已通过", { exact: true })).toHaveCount(0);
    expectNoMarkers(await page.locator("body").innerText(), "synced identity page");

    const auditFiles = syncAuditFiles(fixture);
    expect(auditFiles).toHaveLength(1);
    const auditBody = readFileSync(
      path.join(fixtureValue<string>(fixture, "state_dir"), auditFiles[0]),
      "utf8"
    );
    expectNoMarkers(auditBody, `environment audit file ${auditFiles[0]}`);
    const audit = JSON.parse(auditBody) as Record<string, unknown>;
    expect(audit.protected).toBe(false);
    expect(audit.verified).toBe(false);
    expect(audit.protection_claimed).toBe(false);

    const statusResponse = await apiGet(page, fixture, `/api/v1/repos/${repoId}/identity/environment`);
    expect(statusResponse.ok()).toBeTruthy();
    const statusBody = await statusResponse.text();
    expectNoMarkers(statusBody, "environment status API response");
    const status = JSON.parse(statusBody) as Record<string, unknown>;
    expect(status.state).toBe("synced");
    expect(status.protected).toBe(false);
    expect(status.verified).toBe(false);

    await syncedPanel.locator("#environment-sync-preview").click();
    await expect(drawer).toBeVisible();
    await expect(drawer).toContainText("环境设置保持不变");
    await expect(drawer).toContainText("部署分支策略保持不变");
    await expect(drawer).toContainText("当前 1 条 · 新增 0 条 · 移除 0 条");
    const [secondConfirmResponse] = await Promise.all([
      page.waitForResponse((response) => {
        const request = response.request();
        return isSyncPost(request, false);
      }),
      drawer.locator("#environment-sync-confirm").click()
    ]);
    const secondConfirm = (await secondConfirmResponse.json()) as Record<string, unknown>;
    expect(secondConfirm.status).toBe("synced");
    expect(secondConfirm.environment_written).toBe(false);
    expect(secondConfirm.branch_policies_changed).toBe(false);
    expect(secondConfirm.protected).toBe(false);
    await expect(drawer).toBeHidden();
    await expect(page.locator(".identity-sync-panel")).toHaveAttribute(
      "data-environment-sync-state",
      "synced"
    );
    await expect(page.locator(".identity-sync-panel")).toContainText("最近同步");
    await expectNoHorizontalScroll(page, "environment sync panel");
    await expectNoSeriousAxeViolations(page, "environment sync panel");
  });
});

test("reports missing signing secrets honestly and completes a partial sync without inventing values", async ({
  page
}) => {
  const partialFixture = await startPythonFixture("ci_sync_ui_fixture.py", [
    "--secrets",
    "missing-signing"
  ]);
  try {
    await openIdentityStep(page, partialFixture);
    const panel = page.locator(".identity-sync-panel");
    await expect(panel).toHaveAttribute("data-environment-sync-state", "ready");
    await expect(panel).toContainText("App 凭据 6/6 已准备；签名密钥 4 项待 Root / 签名阶段生成");
    for (const name of SIGNING_SECRET_NAMES) {
      const row = panel.locator(`.identity-sync-secret[data-secret-name="${name}"]`);
      await expect(row).toHaveAttribute("data-secret-status", "deferred");
      await expect(row).toContainText("待后续签名步骤");
    }
    await expect(panel.locator("#environment-sync-preview")).toBeEnabled();
    await panel.locator("#environment-sync-preview").click();
    const drawer = page.locator("#drawer");
    await expect(drawer).toBeVisible();
    await expect(drawer).toContainText("签名密钥");
    await expect(drawer).toContainText("4 个签名密钥将在后续 Root / 签名阶段生成");
    await expect(drawer.locator("#environment-sync-confirm")).toBeEnabled();
    await drawer.locator("#environment-sync-confirm").click();
    await expect(drawer).toBeHidden();
    await expect(page.locator(".identity-sync-panel")).toHaveAttribute(
      "data-environment-sync-state",
      "partial"
    );
    await expect(page.locator(".identity-sync-panel")).toContainText("待 Root / 签名阶段生成");
    for (const name of SIGNING_SECRET_NAMES) {
      const row = page.locator(`.identity-sync-secret[data-secret-name="${name}"]`);
      await expect(row).toHaveAttribute("data-secret-status", "deferred");
    }
    const auditFiles = syncAuditFiles(partialFixture);
    expect(auditFiles).toHaveLength(1);
    const audit = JSON.parse(
      readFileSync(
        path.join(fixtureValue<string>(partialFixture, "state_dir"), auditFiles[0]),
        "utf8"
      )
    ) as Record<string, unknown>;
    expect(audit.status).toBe("partial");
    expect(audit.protected).toBe(false);
    expect(audit.verified).toBe(false);
    expectNoMarkers(JSON.stringify(audit), "partial audit record");
    expectNoMarkers(await page.locator("body").innerText(), "partial sync page");
  } finally {
    await partialFixture.stop();
  }
});

test("blocks confirmation when a required App secret is missing and explains the Chinese blocker", async ({
  page
}) => {
  const missingFixture = await startPythonFixture("ci_sync_ui_fixture.py", [
    "--secrets",
    "missing-app"
  ]);
  try {
    await openIdentityStep(page, missingFixture);
    const panel = page.locator(".identity-sync-panel");
    await expect(panel).toHaveAttribute("data-environment-sync-state", "missing_secrets");
    await expect(panel).toContainText("缺少必需 App 密钥");
    await expect(panel).toContainText("缺少必需的 App 环境密钥：CHANGE_HARNESS_APP_PRIVATE_KEY");
    const row = panel.locator(
      '.identity-sync-secret[data-secret-name="CHANGE_HARNESS_APP_PRIVATE_KEY"]'
    );
    await expect(row).toHaveAttribute("data-secret-status", "missing");
    await expect(panel).not.toContainText("required App environment secrets are missing");
    await expect(panel.locator("#environment-sync-preview")).toBeEnabled();
    await panel.locator("#environment-sync-preview").click();
    const drawer = page.locator("#drawer");
    await expect(drawer).toBeVisible();
    await expect(drawer).toContainText("确认前仍有阻塞");
    await expect(drawer).toContainText("CHANGE_HARNESS_APP_PRIVATE_KEY");
    await expect(drawer).not.toContainText("required App environment secrets are missing");
    await expect(drawer.locator("#environment-sync-confirm")).toBeDisabled();
    expect(syncAuditFiles(missingFixture)).toHaveLength(0);
    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();
    await expect(panel).toHaveAttribute("data-environment-sync-state", "missing_secrets");
    await expectNoMarkers(await page.locator("body").innerText(), "missing secret page");
  } finally {
    await missingFixture.stop();
  }
});

test("shows local GitHub CLI auth unavailable with Chinese guidance and no writes", async ({
  page
}) => {
  const noAuth = await startPythonFixture("ci_sync_ui_fixture.py", ["--env-auth", "missing"]);
  try {
    await openIdentityStep(page, noAuth);
    const panel = page.locator(".identity-sync-panel");
    await expect(panel).toHaveAttribute("data-environment-sync-state", "ready");
    await expect(panel.getByText("预览时检查", { exact: true })).toBeVisible();
    await panel.locator("#environment-sync-preview").click();
    await expect(page.locator("#drawer")).toBeHidden();
    await expect(page.locator(".identity-sync-panel")).toContainText(
      "未检测到已登录的本机 GitHub CLI"
    );
    await expect(page.locator(".identity-sync-panel")).toContainText("运行 gh auth login");
    await expect(page.locator(".identity-sync-panel").getByText("不可用", { exact: true })).toBeVisible();
    await expect(page.locator(".identity-sync-panel")).not.toContainText("not_authenticated");
    await expect(page.locator(".identity-sync-panel")).not.toContainText("environment.");
    expect(syncAuditFiles(noAuth)).toHaveLength(0);
    expectNoMarkers(await page.locator("body").innerText(), "no-auth environment sync page");
    await expect(page.locator(".identity-wizard").getByText("保护已生效", { exact: true })).toHaveCount(0);
  } finally {
    await noAuth.stop();
  }
});

test("shows environment sync unavailable on non-GitHub hosts with disabled preview", async ({
  page
}) => {
  const gitlab = await startPythonFixture("ci_sync_ui_fixture.py", ["--host", "gitlab"]);
  try {
    await openIdentityStep(page, gitlab);
    const panel = page.locator(".identity-sync-panel");
    await expect(panel).toHaveAttribute("data-environment-sync-state", "unavailable");
    await expect(panel).toContainText("不可同步");
    await expect(panel).toContainText("仅 GitHub 仓库支持 admission 环境 secret 同步");
    await expect(panel.locator("#environment-sync-preview")).toBeDisabled();
    await expect(panel).not.toContainText("保护已生效");
  } finally {
    await gitlab.stop();
  }
});
