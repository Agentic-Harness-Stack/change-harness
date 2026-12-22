import { existsSync } from "node:fs";
import path from "node:path";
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
import {
  CI_GUIDANCE_EXISTING,
  CI_GUIDANCE_GERRIT_UNSUPPORTED,
  CI_GUIDANCE_GITLAB_PREREQUISITES,
  CI_GUIDANCE_MISSING_CANDIDATE,
  CI_GUIDANCE_MISSING_NO_TESTS,
  CI_GUIDANCE_MISSING_WRITABLE
} from "../fixtures/ci-guidance";
import {
  DETECTION_BASE,
  VERIFICATION_DETECTION,
  VERIFICATION_MISSING_TEST
} from "../fixtures/verification";
import type { Locator, Page, Route } from "@playwright/test";

const DETECTION_GLOB = "**/api/v1/repos/*/detection";
const CI_GUIDANCE_GLOB = "**/api/v1/repos/*/ci-guidance";

let fixture: StartedFixture;

test.beforeAll(async () => {
  fixture = await startPythonFixture("local_ui_fixture.py", ["--scenario", "configured"]);
});

test.afterAll(async () => {
  await fixture?.stop();
});

async function mockGuidance(
  page: Page,
  guidance: Record<string, unknown>,
  detection: Record<string, unknown> = VERIFICATION_DETECTION
): Promise<void> {
  await page.route(DETECTION_GLOB, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(detection)
    })
  );
  await page.route(CI_GUIDANCE_GLOB, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(guidance)
    })
  );
}

async function openDetection(page: Page): Promise<void> {
  await gotoLocalConsole(page, fixture.ready.url);
  await openLocalArea(page, "detection");
}

async function openPrepare(page: Page): Promise<void> {
  await gotoLocalConsole(page, fixture.ready.url);
  await openLocalArea(page, "setup");
  await page.locator(".stepper .step").first().click();
  await page.locator("#prepare-ci-advanced > summary").click();
  await expect(page.locator(".ci-guidance-card")).toBeVisible();
}

function guidanceCard(page: Page): Locator {
  return page.locator(".ci-guidance-card");
}

async function expectNoWorkflowWriteRequests(page: Page, action: () => Promise<void>): Promise<void> {
  const writes: string[] = [];
  const listener = (request: { method(): string; url(): string }) => {
    if (request.method() === "POST" || request.method() === "PUT" || request.method() === "PATCH") {
      writes.push(`${request.method()} ${request.url()}`);
    }
  };
  page.on("request", listener);
  await action();
  page.off("request", listener);
  expect(writes, "preview and copy must not issue write requests").toEqual([]);
}

test.describe("CI verification guidance", () => {
  test("existing CI lists detected checks and marks binding without protection claims", async ({
    page
  }) => {
    await mockGuidance(page, CI_GUIDANCE_EXISTING);
    await openDetection(page);

    const card = guidanceCard(page);
    await expect(card.getByRole("heading", { name: "CI 验证", exact: true })).toBeVisible();
    await expect(card.getByText("已有 CI", { exact: true })).toBeVisible();
    await expect(card.getByText("待绑定", { exact: true })).toBeVisible();
    await expect(card).toContainText("test (3.12)");
    await expect(card).toContainText("lint");
    await expect(card).toContainText("不代表");
    await expect(card.getByRole("button", { name: /生成推荐验证工作流/ })).toHaveCount(0);
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await expect(page.locator("#view").getByText("已通过", { exact: true })).toHaveCount(0);
    await expect(page.locator("#view").getByText("全部通过", { exact: true })).toHaveCount(0);
    await expect(card.locator("input, textarea, select")).toHaveCount(0);
    await expectNoHorizontalScroll(page, "existing CI guidance");
    await expectNoSeriousAxeViolations(page, "existing CI guidance");
  });

  test("existing CI with a candidate marks 已有候选 and previews without writing", async ({
    page
  }) => {
    const withCandidate = {
      ...CI_GUIDANCE_EXISTING,
      candidate: CI_GUIDANCE_MISSING_CANDIDATE.candidate,
      actions: CI_GUIDANCE_MISSING_CANDIDATE.actions
    };
    await mockGuidance(page, withCandidate);
    await openDetection(page);

    const card = guidanceCard(page);
    await expect(card.getByText("已有候选", { exact: true })).toBeVisible();
    await expect(card.getByText("待绑定", { exact: true })).toBeVisible();
    await card.getByRole("button", { name: "预览推荐验证工作流", exact: true }).click();
    await expect(page.locator("#drawer")).toBeVisible();
    await expect(page.locator("#drawer")).toContainText("预览不会写入任何文件");
    await expect(page.locator("#drawer")).toContainText(".github/workflows/change-harness-verify.yml");
    await page.keyboard.press("Escape");
    await expect(page.locator("#drawer")).toBeHidden();
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
  });

  test("missing CI offers generation, external CI, and later actions; preview writes nothing", async ({
    page,
    browserName
  }) => {
    await mockGuidance(page, CI_GUIDANCE_MISSING_CANDIDATE);
    await openDetection(page);

    const card = guidanceCard(page);
    await expect(card.getByRole("heading", { name: "CI 验证", exact: true })).toBeVisible();
    await expect(card.getByText("未发现 CI", { exact: true })).toBeVisible();
    await expect(card).toContainText("GitHub");
    await expect(card.getByRole("button", { name: "生成推荐验证工作流", exact: true })).toBeVisible();
    await expect(card.getByRole("button", { name: "使用外部 CI", exact: true })).toBeVisible();
    await expect(card.getByRole("button", { name: "稍后配置", exact: true })).toBeVisible();
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);

    const candidatePath = path.join(
      String(fixture.ready.root ?? ""),
      ".github/workflows/change-harness-verify.yml"
    );
    const existedBefore = existsSync(candidatePath);
    if (browserName === "chromium") {
      await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
    }

    await expectNoWorkflowWriteRequests(page, async () => {
      await card.getByRole("button", { name: "生成推荐验证工作流", exact: true }).click();
      const drawer = page.locator("#drawer");
      await expect(drawer).toBeVisible();
      await expect(page.locator("#drawer-title")).toHaveText("预览推荐验证工作流");
      await expect(drawer).toContainText("预览不会写入任何文件");
      await expect(drawer).toContainText(".github/workflows/change-harness-verify.yml");
      await expect(drawer).toContainText("完整 YAML 内容");
      await expect(drawer).toContainText("name: Verify");
      await expect(drawer).toContainText("uses: actions/checkout@v4");
      await expect(drawer).toContainText("uv run pytest");
      await expect(drawer).toContainText("前置条件");
      await expect(drawer).toContainText("仓库已启用 GitHub Actions");
      await expect(drawer).toContainText("要求");
      await expect(drawer).toContainText("测试命令：uv run pytest");
      await expect(drawer.getByRole("button", { name: "复制 YAML", exact: true })).toBeVisible();
      await expect(drawer.getByRole("button", { name: /写入/ })).toHaveCount(0);
      await expect(drawer.locator("input, textarea, select")).toHaveCount(0);
      if (browserName === "chromium") {
        await drawer.getByRole("button", { name: "复制 YAML", exact: true }).click();
        await expect(drawer.getByRole("button", { name: "已复制", exact: true })).toBeVisible();
      }
      await expectNoSeriousAxeViolations(page, "CI candidate preview drawer");
    });
    expect(existsSync(candidatePath), "preview must not create the candidate file").toBe(existedBefore);

    await page.keyboard.press("Escape");
    await expect(page.locator("#drawer")).toBeHidden();
    await expectNoHorizontalScroll(page, "missing CI guidance with candidate");
  });

  test("GitLab candidate preview shows prerequisites and requires without a write action", async ({
    page
  }) => {
    await mockGuidance(page, CI_GUIDANCE_GITLAB_PREREQUISITES);
    await openDetection(page);

    const card = guidanceCard(page);
    await expect(card).toContainText("GitLab");
    await expect(card.getByText("未发现 CI", { exact: true })).toBeVisible();
    await card.getByRole("button", { name: "生成推荐验证工作流", exact: true }).click();

    const drawer = page.locator("#drawer");
    await expect(drawer).toBeVisible();
    await expect(drawer).toContainText("预览不会写入任何文件");
    await expect(drawer).toContainText(".gitlab-ci.yml");
    await expect(drawer).toContainText("stages:");
    await expect(drawer).toContainText("npm test");
    await expect(drawer).toContainText("GitLab Runner");
    await expect(drawer).toContainText("合并请求流水线");
    await expect(drawer).toContainText("测试命令：npm test");
    await expect(drawer).toContainText("GitLab 分支保护");
    await expect(drawer.getByRole("button", { name: /写入/ })).toHaveCount(0);
    await expect(drawer.locator("input, textarea, select")).toHaveCount(0);
    await expect(page.locator("#drawer-title")).toHaveText("预览推荐验证工作流");
    await expect(drawer.getByRole("button", { name: "复制 YAML", exact: true })).toBeVisible();
    await expectNoHorizontalScroll(page, "GitLab CI candidate preview");
    await expectNoSeriousAxeViolations(page, "GitLab CI candidate preview");
  });

  test("missing CI without tests shows R0/shadow guidance and no workflow generation", async ({
    page
  }) => {
    await mockGuidance(page, CI_GUIDANCE_MISSING_NO_TESTS, VERIFICATION_MISSING_TEST);
    await openDetection(page);

    const card = guidanceCard(page);
    await expect(card.getByText("未发现 CI", { exact: true })).toBeVisible();
    await expect(card).toContainText("可先 R0/shadow，R2 不启用");
    await expect(card.getByRole("button", { name: "生成推荐验证工作流", exact: true })).toHaveCount(0);
    await expect(card.getByRole("button", { name: /预览/ })).toHaveCount(0);
    await expect(card.getByRole("button", { name: "使用外部 CI", exact: true })).toBeVisible();
    await expect(card.getByRole("button", { name: "稍后配置", exact: true })).toBeVisible();
    await expect(card).not.toContainText("uv run pytest");
    await expect(card).not.toContainText(".github/workflows");

    await card.getByRole("button", { name: "使用外部 CI", exact: true }).click();
    const drawer = page.locator("#drawer");
    await expect(drawer).toBeVisible();
    await expect(page.locator("#drawer-title")).toHaveText("使用外部 CI");
    await expect(drawer).toContainText("不会生成或写入工作流");
    await page.keyboard.press("Escape");
    await expect(page.locator("#drawer")).toBeHidden();
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
  });

  test("Gerrit unsupported shows external CI guidance and never a fake generate button", async ({
    page
  }) => {
    await mockGuidance(page, CI_GUIDANCE_GERRIT_UNSUPPORTED);
    await openDetection(page);

    const card = guidanceCard(page);
    await expect(card.getByText("Gerrit", { exact: true }).first()).toBeVisible();
    await expect(card.getByText("不支持自动生成", { exact: true })).toBeVisible();
    await expect(card).toContainText("外部 CI");
    await expect(card).toContainText("绑定外部 CI");
    await expect(card.getByRole("button", { name: /生成推荐验证工作流/ })).toHaveCount(0);
    await expect(card.getByRole("button", { name: /预览/ })).toHaveCount(0);
    await expect(card.getByRole("button", { name: "使用外部 CI", exact: true })).toBeVisible();
    await expect(card.locator("input, textarea, select")).toHaveCount(0);
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await expectNoHorizontalScroll(page, "Gerrit unsupported CI guidance");
    await expectNoSeriousAxeViolations(page, "Gerrit unsupported CI guidance");
  });

  test("Prepare reuses the CI guidance summary without a duplicate protected branch control", async ({
    page
  }) => {
    await mockGuidance(page, CI_GUIDANCE_EXISTING, DETECTION_BASE);
    await openPrepare(page);

    const card = guidanceCard(page);
    await expect(card.getByRole("heading", { name: "CI 验证", exact: true })).toBeVisible();
    await expect(card).toContainText("test (3.12)");
    await expect(card).toContainText("lint");
    await expect(card.getByText("待绑定", { exact: true })).toBeVisible();
    await expect(card.locator("input, textarea, select, [id*=branch]")).toHaveCount(0);
    await expect(page.locator("#setup-branch")).toHaveCount(1);
    await expect(page.locator('input[id*="branch"], select[id*="branch"]')).toHaveCount(1);
    await expectNoHorizontalScroll(page, "Prepare CI guidance");
    await expectNoSeriousAxeViolations(page, "Prepare CI guidance");
  });

  test("write action appears when write_supported is true and the backend advertises it", async ({
    page
  }) => {
    await mockGuidance(page, CI_GUIDANCE_MISSING_WRITABLE);
    await openDetection(page);

    const card = guidanceCard(page);
    await card.getByRole("button", { name: "生成推荐验证工作流", exact: true }).click();
    const drawer = page.locator("#drawer");
    await expect(drawer).toContainText("预览不会写入任何文件");
    await expect(drawer.getByRole("button", { name: "写入推荐工作流", exact: true })).toBeVisible();
    await expect(drawer.getByRole("button", { name: "复制 YAML", exact: true })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();
  });

  test("write_supported without a backend write action stays preview and copy only", async ({
    page
  }) => {
    const noBackendWrite = {
      ...CI_GUIDANCE_MISSING_WRITABLE,
      actions: CI_GUIDANCE_MISSING_WRITABLE.actions.filter((action) => action.id !== "write_candidate")
    };
    await mockGuidance(page, noBackendWrite);
    await openDetection(page);

    await guidanceCard(page)
      .getByRole("button", { name: "生成推荐验证工作流", exact: true })
      .click();
    await expect(page.locator("#drawer")).toContainText("后端未提供写入动作");
    await expect(page.locator("#drawer").getByRole("button", { name: /写入/ })).toHaveCount(0);
    await expect(page.locator("#drawer").getByRole("button", { name: "复制 YAML", exact: true })).toBeVisible();
  });
});
