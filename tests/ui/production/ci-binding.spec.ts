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
  "BROWSER-CHECK-OUTPUT-MARKER",
  "BROWSER-UPSTREAM-ERROR-MARKER",
  "ghs_ciSyncBrowserFixtureSecretInstallationToken"
];

function fixtureValue<T>(fixture: StartedFixture, key: string): T {
  return fixture.ready[key] as T;
}

async function apiGet(page: Page, fixture: StartedFixture, route: string) {
  return page.request.get(`${fixtureValue<string>(fixture, "origin")}${route}`, {
    headers: { Authorization: `Bearer ${fixtureValue<string>(fixture, "token")}` }
  });
}

function ciStateFiles(fixture: StartedFixture): string[] {
  const dir = fixtureValue<string>(fixture, "ci_state_dir");
  if (!existsSync(dir)) return [];
  return readdirSync(dir);
}

async function openDetection(page: Page, fixture: StartedFixture): Promise<void> {
  await gotoLocalConsole(page, fixtureValue<string>(fixture, "url"));
  await openLocalArea(page, "detection");
  await expect(page.locator("#ci-binding-card")).toBeVisible();
}

function expectNoMarkersInText(text: string, label: string): void {
  for (const marker of SECRET_MARKERS) {
    expect(text, `${label} must not leak ${marker}`).not.toContain(marker);
  }
}

test.describe("CI binding card", () => {
  let fixture: StartedFixture;

  test.beforeAll(async () => {
    fixture = await startPythonFixture("ci_sync_ui_fixture.py");
  });

  test.afterAll(async () => {
    await fixture?.stop();
  });

  test("shows candidate checks separately from observed checks with exact repo, branch and head SHA, then binds and observes", async ({
    page
  }) => {
    const headSha = fixtureValue<string>(fixture, "head_sha");
    const repoId = fixtureValue<string>(fixture, "repo_id");
    const requests: Array<{ url: string; body: unknown }> = [];
    page.on("request", (request) => {
      if (request.url().includes("/actions/ci-binding") && request.method() === "POST") {
        requests.push({ url: request.url(), body: request.postDataJSON() });
      }
    });
    await openDetection(page, fixture);

    const card = page.locator("#ci-binding-card");
    await expect(card).toHaveAttribute("data-ci-binding-status", "unbound");
    await expect(card).toHaveAttribute("data-ci-binding-can-bind", "true");
    await expect(card.getByRole("heading", { name: "CI 绑定与观测", exact: true })).toBeVisible();
    await expect(card.getByText("未绑定", { exact: true })).toBeVisible();
    await expect(card).toContainText("候选检查（本地检测，非观测证据）");
    await expect(card.locator(".ci-binding-candidate")).toHaveCount(1);
    await expect(card.locator(".ci-binding-candidate")).toContainText("quality");
    await expect(card.locator(".ci-binding-candidate")).toContainText(".github/workflows/ci.yml");
    await expect(card.locator(".ci-binding-observed-list")).toHaveCount(0);
    await expect(card).toContainText("尚未观测到匹配的检查运行");
    await expect(card).toContainText("acme/demo");
    await expect(card).toContainText("main");
    await expect(card.locator(".ci-binding-sha").first()).toHaveText(headSha);
    await expect(card.locator(".ci-binding-sha").nth(1)).toHaveText("绑定后读取本地 HEAD");
    await expect(card).not.toContainText("保护已生效");
    await expect(card).not.toContainText("已受保护");
    expectNoMarkersInText(await card.innerText(), "unbound CI binding card");
    expect(ciStateFiles(fixture)).toHaveLength(0);

    await card.locator("#ci-binding-preview-0").click();
    const drawer = page.locator("#drawer");
    await expect(drawer).toBeVisible();
    await expect(page.locator("#drawer-title")).toHaveText("预览 CI 绑定");
    await expect(drawer).toContainText("acme/demo");
    await expect(drawer).toContainText("main");
    await expect(drawer).toContainText(".github/workflows/ci.yml");
    await expect(drawer).toContainText("quality");
    await expect(drawer).toContainText("本地 HEAD");
    await expect(drawer).toContainText(headSha);
    await expect(drawer).toContainText("只保存本地非 secret 绑定");
    await expect(drawer).toContainText("不会修改仓库、启用保护");
    await expect(drawer).not.toContainText("preview_token");
    expectNoMarkersInText(await drawer.innerText(), "CI binding preview drawer");
    expect(ciStateFiles(fixture)).toHaveLength(0);

    const previewRequest = requests[0]?.body as Record<string, unknown>;
    expect(previewRequest).toMatchObject({
      preview: true,
      workflow: ".github/workflows/ci.yml",
      job: "quality"
    });
    expect(previewRequest).not.toHaveProperty("expected_check_names");

    await drawer.locator("#ci-binding-confirm").click();
    await expect(drawer).toBeHidden();
    const cardAfter = page.locator("#ci-binding-card");
    await expect(cardAfter).toHaveAttribute("data-ci-binding-status", "observed");
    await expect(cardAfter.getByText("已观测到检查成功", { exact: true })).toBeVisible();
    const confirmRequest = requests.find((item) => {
      const body = item.body as Record<string, unknown>;
      return body && body.preview === false;
    })?.body as Record<string, unknown>;
    expect(confirmRequest).toMatchObject({
      preview: false,
      workflow: ".github/workflows/ci.yml",
      job: "quality"
    });
    expect(typeof confirmRequest.preview_token).toBe("string");
    expect(String(confirmRequest.preview_token).length).toBeGreaterThan(10);
    await expect(cardAfter.locator(".ci-binding-observed-list")).toContainText("quality");
    await expect(cardAfter.locator(".ci-binding-observed-list")).toContainText("结论：成功");
    await expect(cardAfter.locator(".ci-binding-observed-list")).toContainText("来源 App：github-actions");
    await expect(cardAfter.locator(".ci-binding-candidate")).toContainText("quality");
    await expect(cardAfter.getByText("已绑定，待观测", { exact: true })).toHaveCount(0);
    await expect(cardAfter).toContainText("不代表分支保护");
    await expect(cardAfter).not.toContainText("保护已生效");
    await expect(cardAfter).not.toContainText("已受保护");
    expectNoMarkersInText(await cardAfter.innerText(), "observed CI binding card");

    const stateFiles = ciStateFiles(fixture);
    expect(stateFiles.length).toBeGreaterThan(0);
    for (const name of stateFiles) {
      const body = readFileSync(path.join(fixtureValue<string>(fixture, "ci_state_dir"), name), "utf8");
      expectNoMarkersInText(body, `CI state file ${name}`);
    }

    const beforeObserve = requests.length;
    await cardAfter.locator("#ci-binding-observe").click();
    await expect(cardAfter).toHaveAttribute("data-ci-binding-status", "observed");
    await expect(cardAfter.locator(".ci-binding-observed-list")).toContainText("quality");
    expect(requests.length).toBe(beforeObserve);

    const response = await apiGet(page, fixture, `/api/v1/repos/${repoId}/ci-binding`);
    expect(response.ok()).toBeTruthy();
    const body = await response.text();
    expectNoMarkersInText(body, "CI binding API response");
    await expectNoHorizontalScroll(page, "CI binding card");
    await expectNoSeriousAxeViolations(page, "CI binding card");
  });
});

test("shows a Chinese auth blocker when no read-only provider is injected and never claims observed evidence", async ({
  page
}) => {
  const noAuth = await startPythonFixture("ci_sync_ui_fixture.py", ["--ci-auth", "missing"]);
  try {
    await openDetection(page, noAuth);
    const card = page.locator("#ci-binding-card");
    await expect(card).toHaveAttribute("data-ci-binding-status", "unbound");
    await card.locator("#ci-binding-preview-0").click();
    await page.locator("#ci-binding-confirm").click();
    await expect(page.locator("#drawer")).toBeHidden();
    await expect(card).toHaveAttribute("data-ci-binding-status", "awaiting_auth");
    await expect(card.getByText("等待 GitHub 认证", { exact: true }).first()).toBeVisible();
    await expect(card).toContainText("缺少只读凭据");
    await expect(card).toContainText("需要后端注入只读 GitHub 凭据才能观测 check-run");
    await expect(card).toContainText("尚未观测到匹配的检查运行");
    await expect(card.locator(".ci-binding-observed-list")).toHaveCount(0);
    await expect(card).not.toContainText("已观测到检查成功");
    await expect(card).not.toContainText("保护已生效");
    await expect(card.getByRole("button", { name: "重试观测检查运行", exact: true })).toBeVisible();
    await card.getByRole("button", { name: "重试观测检查运行", exact: true }).click();
    await expect(card).toHaveAttribute("data-ci-binding-status", "awaiting_auth");
    await expect(card).toContainText("尚未观测到匹配的检查运行");
  } finally {
    await noAuth.stop();
  }
});

test("shows Chinese transport errors without raw backend codes or markers", async ({ page }) => {
  const errorFixture = await startPythonFixture("ci_sync_ui_fixture.py", ["--ci-mode", "error"]);
  try {
    await openDetection(page, errorFixture);
    const card = page.locator("#ci-binding-card");
    await card.locator("#ci-binding-preview-0").click();
    await page.locator("#ci-binding-confirm").click();
    await expect(page.locator("#drawer")).toBeHidden();
    await expect(card).toHaveAttribute("data-ci-binding-status", "error");
    await expect(card.getByText("观测失败", { exact: true })).toBeVisible();
    await expect(card).toContainText("GitHub check-run API 返回错误");
    await expect(card).toContainText("尚未观测到匹配的检查运行");
    await expect(card).not.toContainText("api_http_error");
    await expect(card).not.toContainText("observer_failed");
    await expect(card).not.toContainText("已观测到检查成功");
    await expect(card).not.toContainText("保护已生效");
    expectNoMarkersInText(await page.locator("#view").innerText(), "CI error view");
  } finally {
    await errorFixture.stop();
  }
});

test("explains concrete blockers and hides bind actions when the host is unsupported", async ({
  page
}) => {
  const gitlab = await startPythonFixture("ci_sync_ui_fixture.py", ["--host", "gitlab"]);
  try {
    await openDetection(page, gitlab);
    const card = page.locator("#ci-binding-card");
    await expect(card).toHaveAttribute("data-ci-binding-supported", "false");
    await expect(card).toHaveAttribute("data-ci-binding-can-bind", "false");
    await expect(card).toContainText("不支持");
    await expect(card).toContainText("GitLab 只提供流水线或 commit status");
    await expect(card.locator("#ci-binding-preview-0")).toHaveCount(0);
    await expect(card).not.toContainText("保护已生效");
  } finally {
    await gitlab.stop();
  }
});

test("shows a concrete no-candidate blocker and hides bind actions", async ({ page }) => {
  const fixture = await startPythonFixture("ci_sync_ui_fixture.py");
  try {
    await page.route("**/api/v1/repos/*/ci-binding", async (route) => {
      if (route.request().method() !== "GET") {
        await route.continue();
        return;
      }
      const response = await route.fetch();
      const document = await response.json();
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...document,
          status: "unbound",
          evidence_obs: "unobserved",
          candidates: [],
          candidate_check_names: [],
          binding: null,
          reason_code: "unbound"
        })
      });
    });
    await openDetection(page, fixture);
    const card = page.locator("#ci-binding-card");
    await expect(card).toHaveAttribute("data-ci-binding-can-bind", "false");
    await expect(card).toContainText("未检测到可绑定的 GitHub workflow job");
    await expect(card.locator("#ci-binding-preview-0")).toHaveCount(0);
    await expect(card).not.toContainText("保护已生效");
  } finally {
    await fixture.stop();
  }
});
