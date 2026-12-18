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
import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";

function fixtureValue<T>(fixture: StartedFixture, key: string): T {
  return fixture.ready[key] as T;
}

function profilePath(fixture: StartedFixture): string {
  return path.join(
    fixtureValue<string>(fixture, "root"),
    fixtureValue<string>(fixture, "profile_path")
  );
}

function rootFiles(fixture: StartedFixture): Record<string, string> {
  const root = path.join(fixtureValue<string>(fixture, "root"), "root");
  const result: Record<string, string> = {};
  const visit = (directory: string): void => {
    for (const entry of readdirSync(directory, { withFileTypes: true })) {
      const full = path.join(directory, entry.name);
      if (entry.isDirectory()) visit(full);
      else result[path.relative(root, full)] = readFileSync(full, "utf8");
    }
  };
  visit(root);
  return result;
}

async function openDetection(page: Page, fixture: StartedFixture): Promise<void> {
  await gotoLocalConsole(page, fixtureValue<string>(fixture, "url"));
  await openLocalArea(page, "detection");
  await expect(page.locator(".verification-config-card")).toBeVisible();
}

function isRepairPost(
  request: { url(): string; method(): string; postDataJSON(): unknown },
  preview: boolean
): boolean {
  if (request.url().includes("/actions/repair-config") === false || request.method() !== "POST") {
    return false;
  }
  const body = request.postDataJSON() as Record<string, unknown> | null;
  return Boolean(body && body.preview === preview);
}

test("previews exact replacements without writing, confirms with the preview token, preserves root files, and never claims protection", async ({
  page
}) => {
  const fixture = await startPythonFixture("config_repair_ui_fixture.py", [
    "--scenario",
    "ready"
  ]);
  try {
    const repoId = fixtureValue<string>(fixture, "repo_id");
    const profile = profilePath(fixture);
    const profileBefore = readFileSync(profile, "utf8");
    const profileBeforeDoc = JSON.parse(profileBefore) as Record<string, any>;
    const rootBefore = rootFiles(fixture);
    const requests: Array<Record<string, unknown>> = [];
    page.on("request", (request) => {
      if (request.url().includes("/actions/repair-config") && request.method() === "POST") {
        requests.push(request.postDataJSON() as Record<string, unknown>);
      }
    });

    await openDetection(page, fixture);
    const check = page.locator(".verification-config-card .configuration-check");
    await expect(check.locator(".configuration-repair")).toHaveAttribute("data-repair-state", "ready");
    await expect(check.locator(".configuration-repair")).toHaveAttribute(
      "data-repair-confirmable",
      "true"
    );
    const previewButton = check.locator("#repair-config-preview");
    await expect(previewButton).toHaveText("应用检测到的 CI 命令");
    await expect(previewButton).toBeEnabled();
    await expect(check).toContainText("修复验证命令");
    await expect(check).toContainText("root/apps.yaml");
    await expect(page.locator("#view")).not.toContainText("保护已生效");
    await expect(page.locator("#view").getByText("已受保护", { exact: true })).toHaveCount(0);

    const [previewResponse] = await Promise.all([
      page.waitForResponse((response) => isRepairPost(response.request(), true)),
      previewButton.click()
    ]);
    expect(previewResponse.ok()).toBeTruthy();
    const previewDocument = (await previewResponse.json()) as Record<string, unknown>;
    expect(previewDocument.preview).toBe(true);
    expect(previewDocument.writes_repository).toBe(false);
    expect(previewDocument.changed).toBe(false);
    const previewToken = String(previewDocument.preview_token ?? "");
    expect(previewToken.length).toBeGreaterThan(10);
    expect(requests).toEqual([{ preview: true }]);
    expect(readFileSync(profile, "utf8")).toBe(profileBefore);
    expect(rootFiles(fixture)).toEqual(rootBefore);

    const drawer = page.locator("#drawer");
    await expect(drawer).toBeVisible();
    await expect(page.locator("#drawer-title")).toHaveText("预览修复验证命令");
    await expect(drawer).toContainText("预览不会写入任何文件");
    await expect(drawer).toContainText("不会修改 root/、App、环境密钥");
    await expect(drawer).toContainText("profiles/change-harness.json");
    await expect(drawer.locator(".repair-change")).toHaveCount(2);
    const staticChange = drawer.locator(
      '.repair-change[data-repair-field="phases.static.command"]'
    );
    await expect(staticChange.locator(".repair-before")).toHaveText(
      "REPLACE_WITH_STATIC_COMMAND"
    );
    await expect(staticChange.locator(".repair-after")).toHaveText(
      "python -m ruff check src tests"
    );
    const testChange = drawer.locator(
      '.repair-change[data-repair-field="phases.tests.command"]'
    );
    await expect(testChange.locator(".repair-before")).toHaveText(
      "REPLACE_WITH_TEST_COMMAND"
    );
    await expect(testChange.locator(".repair-after")).toHaveText("python -m pytest");
    await expect(drawer).toContainText("剩余人工阻塞项（不会自动修改）");
    await expect(drawer).toContainText("仍有 4 项人工阻塞项");
    const blockersText = await drawer.locator(".repair-blockers").innerText();
    expect(blockersText).toContain("root/apps.yaml");
    expect(blockersText).toContain("REPLACE_WITH_YOUR_ADJUDICATOR_SLUG");
    expect(blockersText).toContain("root/lightweight-policy.json");
    expect(blockersText).toContain("root/authority.yaml");
    expect(blockersText).toContain("root/trustees.yaml");
    expect(blockersText).toContain("不会修改");
    await expect(drawer).not.toContainText("已受保护");
    await expect(drawer).not.toContainText("保护已生效");
    await expect(drawer.locator("input, textarea, select")).toHaveCount(0);
    expect(await page.locator("body").innerText()).not.toContain(previewToken);
    expect(readFileSync(profile, "utf8")).toBe(profileBefore);

    await page.setViewportSize({ width: 880, height: 900 });
    await expectNoHorizontalScroll(page, "config repair preview drawer at 880px");
    await expectNoSeriousAxeViolations(page, "config repair preview drawer at 880px");

    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();
    await expect(page.locator("#repair-config-preview")).toBeFocused();
    expect(readFileSync(profile, "utf8")).toBe(profileBefore);
    expect(rootFiles(fixture)).toEqual(rootBefore);

    requests.length = 0;
    const [secondPreviewResponse] = await Promise.all([
      page.waitForResponse((response) => isRepairPost(response.request(), true)),
      previewButton.click()
    ]);
    const secondPreview = (await secondPreviewResponse.json()) as Record<string, unknown>;
    const secondToken = String(secondPreview.preview_token ?? "");
    expect(secondToken.length).toBeGreaterThan(10);
    await expect(drawer).toBeVisible();
    await expect(drawer.locator("#repair-config-confirm")).toBeEnabled();

    const [confirmResponse] = await Promise.all([
      page.waitForResponse((response) => isRepairPost(response.request(), false)),
      drawer.locator("#repair-config-confirm").click()
    ]);
    expect(confirmResponse.ok()).toBeTruthy();
    const confirmDocument = (await confirmResponse.json()) as Record<string, unknown>;
    expect(confirmDocument.preview).toBe(false);
    expect(confirmDocument.changes).toHaveLength(2);
    expect(confirmDocument.writes_repository).toBe(true);
    expect(confirmDocument.changed).toBe(true);
    expect(confirmDocument.written).toEqual(["profiles/change-harness.json"]);
    expect(JSON.stringify(confirmDocument)).not.toContain(secondToken);
    expect(requests).toEqual([
      { preview: true },
      { preview: false, preview_token: secondToken }
    ]);
    await expect(drawer).toBeHidden();
    await expect(page.locator("#repair-config-success")).toBeVisible();
    await expect(page.locator("#repair-config-success")).toContainText("保护尚未生效");
    await expect(page.locator("#repair-config-success")).toContainText(
      "仍需处理 4 项人工阻塞项"
    );
    await expect(page.locator("#repair-config-preview")).toBeDisabled();
    await expect(page.locator("#repair-config-disabled-reason")).toContainText(
      "没有需要自动替换的模板占位验证命令"
    );
    await expect(
      page.locator('.verification-config-card [data-verification-row="test"] dd')
    ).toHaveText("python -m pytest");
    await expect(
      page.locator('.verification-config-card [data-verification-row="static"] dd')
    ).toHaveText("python -m ruff check src tests");
    await expect(page.locator(".configuration-check-list")).toContainText("root/apps.yaml");
    await expect(page.locator("#view")).not.toContainText("保护已生效");
    await expect(page.locator("#view").getByText("已受保护", { exact: true })).toHaveCount(0);
    expect(await page.locator("body").innerText()).not.toContain(secondToken);

    const updated = JSON.parse(readFileSync(profile, "utf8")) as Record<string, any>;
    const expected = JSON.parse(JSON.stringify(profileBeforeDoc)) as Record<string, any>;
    expected.phases.static.command = "python -m ruff check src tests";
    expected.phases.tests.command = "python -m pytest";
    expect(updated).toEqual(expected);
    expect(updated.phases.static.timeout).toBe(300);
    expect(updated.phases.tests.timeout).toBe(900);
    expect(updated.custom_keep).toEqual({ nested: ["value", 7], flag: true });
    expect(rootFiles(fixture)).toEqual(rootBefore);

    const planResponse = await page.request.get(
      `${fixtureValue<string>(fixture, "origin")}/api/v1/repos/${repoId}/repair-plan`,
      { headers: { Authorization: `Bearer ${fixtureValue<string>(fixture, "token")}` } }
    );
    expect(planResponse.ok()).toBeTruthy();
    const plan = (await planResponse.json()) as Record<string, any>;
    expect(plan.changes).toEqual([]);
    expect(plan.already_repaired).toBe(true);
    expect(plan.status).toBe("no_changes");
    expect(plan.manual_blockers.map((item: { path: string }) => item.path)).toContain(
      "root/apps.yaml"
    );

    await expectNoHorizontalScroll(page, "config repair detection at 880px");
    await expectNoSeriousAxeViolations(page, "config repair detection at 880px");
  } finally {
    await fixture.stop();
  }
});

test("repairing from setup prepare refreshes setup and keeps remaining blockers gated", async ({
  page
}) => {
  const fixture = await startPythonFixture("config_repair_ui_fixture.py", [
    "--scenario",
    "ready"
  ]);
  try {
    await gotoLocalConsole(page, fixtureValue<string>(fixture, "url"));
    await openLocalArea(page, "setup");
    await page.locator(".stepper .step").first().click();
    await expect(page.locator(".verification-config-card")).toBeVisible();
    const button = page.locator(".verification-config-card #repair-config-preview");
    await expect(button).toBeEnabled();
    await button.click();
    const drawer = page.locator("#drawer");
    await expect(drawer).toBeVisible();
    await expect(drawer.locator("#repair-config-confirm")).toBeEnabled();
    await drawer.locator("#repair-config-confirm").click();
    await expect(drawer).toBeHidden();
    await expect(page.locator("#view .page-title")).toHaveText("仓库接入");
    await expect(page.locator(".stepper .step").first()).toContainText("已完成");
    await page.locator(".stepper .step").first().click();
    await expect(page.locator(".verification-config-card")).toBeVisible();
    await expect(page.locator("#repair-config-success")).toBeVisible();
    await expect(page.locator("#repair-config-success")).toContainText("保护尚未生效");
    await expect(
      page.locator('.verification-config-card [data-verification-row="test"] dd')
    ).toHaveText("python -m pytest");
    await expect(page.locator(".configuration-check-list")).toContainText("root/apps.yaml");
    await expect(page.locator("#view").getByText("已受保护", { exact: true })).toHaveCount(0);
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await expectNoHorizontalScroll(page, "config repair setup at 880px");
  } finally {
    await fixture.stop();
  }
});

test("disables config repair with a clear reason when no verified suggestion exists and never writes", async ({
  page
}) => {
  const fixture = await startPythonFixture("config_repair_ui_fixture.py", [
    "--scenario",
    "no-suggestion"
  ]);
  try {
    const profile = profilePath(fixture);
    const profileBefore = readFileSync(profile, "utf8");
    const rootBefore = rootFiles(fixture);
    const requests: string[] = [];
    page.on("request", (request) => {
      if (request.url().includes("/actions/repair-config") && request.method() === "POST") {
        requests.push(request.url());
      }
    });

    await openDetection(page, fixture);
    const check = page.locator(".verification-config-card .configuration-check");
    await expect(check.locator(".configuration-repair")).toHaveAttribute(
      "data-repair-state",
      "blocked"
    );
    await expect(check.locator(".configuration-repair")).toHaveAttribute(
      "data-repair-confirmable",
      "false"
    );
    const previewButton = check.locator("#repair-config-preview");
    await expect(previewButton).toBeDisabled();
    await expect(check.locator("#repair-config-disabled-reason")).toContainText(
      "未检测到已校验的 CI 建议命令"
    );
    await expect(check.locator("#repair-config-disabled-reason")).toContainText(
      "不会自动编造命令"
    );
    await expect(check).not.toContainText("python -m pytest");
    await expect(check).not.toContainText("ruff check");
    expect(requests).toEqual([]);
    expect(readFileSync(profile, "utf8")).toBe(profileBefore);
    expect(rootFiles(fixture)).toEqual(rootBefore);
    await expect(page.locator("#view")).not.toContainText("保护已生效");
    await expect(page.locator("#view").getByText("已受保护", { exact: true })).toHaveCount(0);
  } finally {
    await fixture.stop();
  }
});

test("rejects a tampered preview token without writing and shows a Chinese error", async ({
  page
}) => {
  const fixture = await startPythonFixture("config_repair_ui_fixture.py", [
    "--scenario",
    "ready"
  ]);
  try {
    const profile = profilePath(fixture);
    const profileBefore = readFileSync(profile, "utf8");
    const rootBefore = rootFiles(fixture);
    await openDetection(page, fixture);

    const drawer = page.locator("#drawer");
    await page.locator("#repair-config-preview").click();
    await expect(drawer).toBeVisible();
    await expect(drawer.locator("#repair-config-confirm")).toBeEnabled();

    await page.route("**/api/v1/repos/*/actions/repair-config", async (route) => {
      const request = route.request();
      if (request.method() !== "POST") {
        await route.continue();
        return;
      }
      const body = request.postDataJSON() as Record<string, unknown> | null;
      if (!body || body.preview !== false) {
        await route.continue();
        return;
      }
      const token = String(body.preview_token ?? "");
      const replacement = token.endsWith("x") ? "y" : "x";
      const tampered = {
        ...body,
        preview_token: `${token.slice(0, -1)}${replacement}`
      };
      const response = await route.fetch({
        postData: JSON.stringify(tampered),
        headers: { ...request.headers(), "content-type": "application/json" }
      });
      const responseBody = await response.text();
      await route.fulfill({ response, body: responseBody });
    });

    await drawer.locator("#repair-config-confirm").click();
    await expect(drawer).toBeHidden();
    const errorNotice = page.locator("#repair-config-error");
    await expect(errorNotice).toBeVisible();
    await expect(errorNotice).toContainText("预览令牌无效、已过期或修复计划已变化");
    await expect(errorNotice).toContainText("未写入任何文件");
    await expect(errorNotice).toContainText("请重新预览");
    await expect(errorNotice).not.toContainText("ui.action.preview_invalid");
    await expect(errorNotice).not.toContainText("preview token signature rejected");
    expect(readFileSync(profile, "utf8")).toBe(profileBefore);
    expect(rootFiles(fixture)).toEqual(rootBefore);
    await expect(page.locator("#view")).not.toContainText("保护已生效");
    await expect(page.locator("#view").getByText("已受保护", { exact: true })).toHaveCount(0);
  } finally {
    await fixture.stop();
  }
});
