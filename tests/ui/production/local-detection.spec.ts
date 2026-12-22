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
  PPT_FORGE_PLACEHOLDER_DETECTION,
  ROOT_APPS_PLACEHOLDER_DETECTION,
  VERIFICATION_CLEAN_CONFIG,
  VERIFICATION_DETECTION,
  VERIFICATION_LOCAL_UNHOSTED,
  VERIFICATION_MISSING_SUGGESTIONS,
  VERIFICATION_MISSING_TEST,
  VERIFICATION_NOT_READY,
  VERIFICATION_RUNNER_INCOMPATIBLE
} from "../fixtures/verification";
import type { Locator, Page } from "@playwright/test";

const DETECTION_GLOB = "**/api/v1/repos/*/detection";

const DETECTED = {
  schema: "change-harness/repo-detection/v0.1",
  repo: { id: "ui-fixture", full_name: "acme/demo", path: "demo", source: "hosted" },
  host: "github.com",
  visibility: "public",
  default_branch: "main",
  current_branch: "feature/repo-detection-card",
  dirty: true,
  language: "Python",
  test_command: "python -m pytest",
  ci_checks: ["test", "lint"],
  change_harness: {
    configured: false,
    root: false,
    reviewer_count: 0,
    apps: [],
    protected_branch: "main"
  },
  next_action: "start_setup"
};

const UNKNOWN = {
  schema: "change-harness/repo-detection/v0.1",
  repo: { id: "ui-local", full_name: "local/empty-repo", path: "empty-repo", source: "local" },
  host: null,
  visibility: "unknown",
  default_branch: null,
  current_branch: null,
  dirty: null,
  language: null,
  test_command: null,
  ci_checks: [],
  change_harness: {
    configured: false,
    root: false,
    reviewer_count: 0,
    apps: [],
    protected_branch: null
  },
  next_action: "start_setup"
};

let fixture: StartedFixture;

test.beforeAll(async () => {
  fixture = await startPythonFixture("local_ui_fixture.py", ["--scenario", "configured"]);
});

test.afterAll(async () => {
  await fixture?.stop();
});

function detectionValue(page: Page, label: string): Locator {
  return page
    .locator(".detection-card .kv dt")
    .filter({ hasText: new RegExp(`^${label}$`) })
    .locator("xpath=following-sibling::dd[1]");
}

function verificationRow(page: Page, id: string): Locator {
  return page.locator(`.verification-config-card [data-verification-row="${id}"]`);
}

function verificationValue(page: Page, id: string): Locator {
  return verificationRow(page, id).locator("dd");
}

async function openDetectionArea(page: Page): Promise<void> {
  await gotoLocalConsole(page, fixture.ready.url);
  await openLocalArea(page, "detection");
}

test.describe("repository detection card", () => {
  test("renders the detected repository, branches, checks, and existing status", async ({ page }) => {
    await page.route(DETECTION_GLOB, (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(DETECTED) })
    );
    await openDetectionArea(page);

    await expect(page.locator("#detection-title")).toHaveText("仓库检测结果");
    await expect(page.locator(".detection-card")).toContainText("只读取当前检出");
    await expect(detectionValue(page, "仓库")).toHaveText("acme/demo");
    await expect(detectionValue(page, "路径")).toHaveText("demo");
    await expect(detectionValue(page, "来源")).toHaveText("托管仓库");
    await expect(detectionValue(page, "托管平台")).toHaveText("github.com");
    await expect(detectionValue(page, "可见性")).toHaveText("公开");
    await expect(detectionValue(page, "默认分支")).toHaveText("main");
    await expect(detectionValue(page, "当前分支")).toHaveText("feature/repo-detection-card");
    await expect(detectionValue(page, "工作区")).toHaveText("有未提交改动");
    await expect(detectionValue(page, "语言")).toHaveText("Python");
    await expect(detectionValue(page, "测试命令")).toHaveText("python -m pytest");
    await expect(detectionValue(page, "CI 检查")).toContainText("test");
    await expect(detectionValue(page, "CI 检查")).toContainText("lint");
    await expect(detectionValue(page, "Change Harness")).toHaveText("未配置");
    await expect(detectionValue(page, "Root")).toHaveText("未检测到");
    await expect(detectionValue(page, "评审席位")).toHaveText("0 个席位");
    await expect(detectionValue(page, "App")).toHaveText("未发现");
    await expect(detectionValue(page, "保护分支")).toContainText("main");
    await expect(detectionValue(page, "保护分支")).toContainText("只读");
    await expect(page.getByRole("button", { name: "开始接入", exact: true })).toBeVisible();
    await expect(
      page.locator(".detection-card input, .detection-card textarea, .detection-card select")
    ).toHaveCount(0);
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await expectNoHorizontalScroll(page, "detection card");
    await expectNoSeriousAxeViolations(page, "detection card");
  });

  test("shows a loading state before the detection response resolves", async ({ page }) => {
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route(DETECTION_GLOB, async (route) => {
      await gate;
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(DETECTED) });
    });
    await openDetectionArea(page);

    await expect(page.getByText("正在检测仓库", { exact: true })).toBeVisible();
    await expect(page.locator(".detection-card")).toHaveAttribute("aria-busy", "true");
    release();
    await expect(page.locator("#detection-title")).toHaveText("仓库检测结果");
    await expect(detectionValue(page, "仓库")).toHaveText("acme/demo");
  });

  test("renders empty and unknown detection fields without inventing protection", async ({ page }) => {
    await page.route(DETECTION_GLOB, (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(UNKNOWN) })
    );
    await openDetectionArea(page);

    await expect(detectionValue(page, "仓库")).toHaveText("local/empty-repo");
    await expect(detectionValue(page, "来源")).toHaveText("本地代码");
    await expect(detectionValue(page, "托管平台")).toHaveText("未检测到");
    await expect(detectionValue(page, "可见性")).toHaveText("未知");
    await expect(detectionValue(page, "默认分支")).toHaveText("未检测到");
    await expect(detectionValue(page, "当前分支")).toHaveText("未检测到");
    await expect(detectionValue(page, "工作区")).toHaveText("未知");
    await expect(detectionValue(page, "语言")).toHaveText("未检测到");
    await expect(detectionValue(page, "测试命令")).toHaveText("未检测到");
    await expect(detectionValue(page, "CI 检查")).toHaveText("未检测到 CI 检查");
    await expect(detectionValue(page, "Change Harness")).toHaveText("未配置");
    await expect(detectionValue(page, "评审席位")).toHaveText("0 个席位");
    await expect(detectionValue(page, "App")).toHaveText("未发现");
    await expect(detectionValue(page, "保护分支")).toContainText("main");
    await expect(detectionValue(page, "保护分支")).toContainText("默认；只读");
    await expect(page.getByRole("button", { name: "开始接入", exact: true })).toBeVisible();
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
  });

  test("shows detection unavailable on API failure and retries in place", async ({ page }) => {
    let calls = 0;
    await page.route(DETECTION_GLOB, async (route) => {
      calls += 1;
      if (calls === 1) {
        await route.fulfill({
          status: 404,
          contentType: "application/json",
          body: JSON.stringify({
            schema: "change-harness/ui-error/v0.1",
            error: { code: "ui.not_found", message: "not found" }
          })
        });
        return;
      }
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(DETECTED) });
    });
    await openDetectionArea(page);

    await expect(page.getByText("检测暂不可用", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "重试检测", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "开始接入", exact: true })).toHaveCount(0);
    await expect(detectionValue(page, "保护分支")).toContainText("main");
    await expect(detectionValue(page, "保护分支")).toContainText("未确认");

    await page.getByRole("button", { name: "重试检测", exact: true }).click();
    await expect(page.locator("#detection-title")).toHaveText("仓库检测结果");
    await expect(page.getByRole("button", { name: "开始接入", exact: true })).toBeVisible();
    expect(calls, "the retry must issue one new detection request").toBe(2);
  });

  test("adding a repository lands on its detection result", async ({ page }) => {
    const addedRepoId = "r-added-detection";
    let added = false;
    await page.route("**/api/v1/workspace", async (route) => {
      if (!added) return route.continue();
      const response = await route.fetch();
      const body = (await response.json()) as { repos: unknown[] };
      body.repos.push({
        repo: { repo_id: addedRepoId, full_name: "acme/added", display_name: "added" },
        protection_state: "unconfigured",
        protection_display: "unconfigured",
        last_checked: null
      });
      return route.fulfill({ response, json: body });
    });
    await page.route("**/api/v1/workspace/repos", (route) => {
      if (route.request().method() !== "POST") return route.continue();
      added = true;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          schema: "change-harness/ui-workspace/v0.1",
          repo: { repo_id: addedRepoId, full_name: "acme/added", display_name: "added" }
        })
      });
    });
    await page.route(`**/api/v1/repos/${addedRepoId}/detection`, (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(DETECTED) })
    );
    await gotoLocalConsole(page, fixture.ready.url);

    await page.locator("#add-repo").click();
    await expect(page.locator("#add-repo-dialog")).toBeVisible();
    await page.locator("#repo-path").fill("/tmp/added-repo");
    await page.locator("#add-repo-form button[type=submit]").click();

    await expect(page).toHaveURL(new RegExp(`#/r/${addedRepoId}/detection$`));
    await expect(page.locator("#detection-title")).toHaveText("仓库检测结果");
    await expect(detectionValue(page, "仓库")).toHaveText("acme/demo");
    await expect(page.getByRole("button", { name: "开始接入", exact: true })).toBeVisible();
  });

  test("starts setup from the detection card", async ({ page }) => {
    await page.route(DETECTION_GLOB, (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(DETECTED) })
    );
    await openDetectionArea(page);

    await page.getByRole("button", { name: "开始接入", exact: true }).click();
    await expect(page).toHaveURL(/#\/r\/[^/]+\/setup$/);
    await expect(page.locator("#view .page-title")).toHaveText("仓库接入");
  });
});

test.describe("verification configuration card", () => {
  test("renders the automatic summary with source badges and collapsed advanced details", async ({
    page
  }) => {
    await page.route(DETECTION_GLOB, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(VERIFICATION_DETECTION)
      })
    );
    await openDetectionArea(page);

    const block = page.locator(".verification-config-card");
    await expect(block.getByRole("heading", { name: "验证配置（自动）", exact: true })).toBeVisible();
    await expect(block.getByText("自动检测", { exact: true })).toBeVisible();
    await expect(block).toContainText("只读取检测结果");
    await expect(block).toContainText("不会在本机运行测试或执行验证命令");
    await expect(block.getByText("验证要求已就绪", { exact: true })).toBeVisible();
    await expect(verificationValue(page, "runtime")).toContainText("Python");
    await expect(verificationValue(page, "runtime")).toContainText("3.11");
    await expect(verificationValue(page, "runtime")).toContainText("3.12");
    await expect(verificationRow(page, "runtime").locator("dt")).toContainText("pyproject");
    await expect(verificationValue(page, "dependency")).toHaveText("uv");
    await expect(verificationValue(page, "lockfiles")).toContainText("uv.lock");
    await expect(verificationValue(page, "test")).toHaveText("uv run pytest");
    await expect(verificationValue(page, "build")).toHaveText("uv build");
    await expect(verificationValue(page, "static")).toHaveText("uv run ruff check .");
    await expect(verificationRow(page, "matrix").locator("dt")).toContainText("CI");
    await expect(verificationValue(page, "matrix")).toContainText("Python 3.11");
    await expect(verificationValue(page, "matrix")).toContainText("Python 3.12");
    await expect(verificationValue(page, "checks")).toContainText("test (3.11)");
    await expect(verificationValue(page, "checks")).toContainText("test (3.12)");
    await expect(verificationValue(page, "runner")).toContainText("尚未绑定 runner");
    await expect(verificationRow(page, "runner").locator("dt")).toContainText("默认");

    const advanced = block.locator("details.verification-advanced");
    await expect(advanced).not.toHaveAttribute("open");
    await advanced.locator("summary").click();
    await expect(advanced).toHaveAttribute("open");
    await expect(advanced).toContainText("sha256:0123456789abcdef");

    await expect(block.locator("input, textarea, select")).toHaveCount(0);
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await expectNoHorizontalScroll(page, "verification configuration card");
    await expectNoSeriousAxeViolations(page, "verification configuration card");
  });

  test("shows 配置检查 with concrete missing items when verification fields are absent", async ({ page }) => {
    await page.route(DETECTION_GLOB, (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(DETECTED) })
    );
    await openDetectionArea(page);

    const block = page.locator(".verification-config-card");
    await expect(block.getByRole("heading", { name: "验证配置（自动）", exact: true })).toBeVisible();
    await expect(block.getByText("配置未完成", { exact: true })).toBeVisible();
    await expect(block.getByRole("heading", { name: "配置检查", exact: true })).toBeVisible();
    await expect(block.getByText("需补充", { exact: true })).toHaveCount(0);
    await expect(block).toContainText("未读取到验证要求");
    await expect(block).toContainText("不会推测语言、依赖或测试命令");
    await expect(block).toContainText("可先 R0/shadow，R2 不启用");
    await expect(block.locator(".configuration-check-list")).toContainText("尚未绑定 runner");
    await expect(block).not.toContainText("Python");
    await expect(block).not.toContainText("pytest");
    await expect(block).not.toContainText("uv run pytest");
    await expect(verificationValue(page, "runner")).toContainText("尚未绑定 runner");
    await expect(block.locator("input, textarea, select")).toHaveCount(0);
    await expect(block.getByRole("button", { name: "使用检测到的 CI 命令", exact: true })).toBeDisabled();
    await expect(block.getByRole("button", { name: "配置 CI 绑定", exact: true })).toBeVisible();
    await expect(block.getByRole("button", { name: "重新检查", exact: true })).toBeVisible();
  });

  test("shows ready:false as 配置未完成 with concrete checks without claiming protection", async ({ page }) => {
    await page.route(DETECTION_GLOB, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(VERIFICATION_NOT_READY)
      })
    );
    await openDetectionArea(page);

    const block = page.locator(".verification-config-card");
    await expect(block.getByText("配置未完成", { exact: true })).toBeVisible();
    await expect(block.getByText("需补充", { exact: true })).toHaveCount(0);
    await expect(block.getByText("验证要求未就绪", { exact: true })).toBeVisible();
    await expect(block.locator(".configuration-check-list")).toContainText("未检测到运行时版本");
    await expect(verificationValue(page, "readiness")).toContainText("未检测到运行时版本");
    await expect(verificationValue(page, "readiness")).not.toContainText("Python version not found");
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
  });

  test("shows a missing test command with the R0/shadow guidance", async ({ page }) => {
    await page.route(DETECTION_GLOB, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(VERIFICATION_MISSING_TEST)
      })
    );
    await openDetectionArea(page);

    const block = page.locator(".verification-config-card");
    await expect(block.getByText("配置未完成", { exact: true })).toBeVisible();
    await expect(block.getByText("需补充", { exact: true })).toHaveCount(0);
    await expect(block).toContainText("未检测到测试命令。可先 R0/shadow，R2 不启用。");
    await expect(block.locator(".configuration-check-list")).toContainText("未检测到测试命令");
    await expect(verificationValue(page, "test")).toHaveText("未检测到");
    await expect(block).not.toContainText("python -m pytest");
  });

  test("shows an incompatible runner and reason without claiming tests ran", async ({ page }) => {
    await page.route(DETECTION_GLOB, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(VERIFICATION_RUNNER_INCOMPATIBLE)
      })
    );
    await openDetectionArea(page);

    const block = page.locator(".verification-config-card");
    await expect(block.getByText("不兼容", { exact: true })).toBeVisible();
    await expect(verificationValue(page, "runner")).toContainText("runner 不兼容");
    await expect(verificationValue(page, "runner")).toContainText(
      "runner 的 Python 版本不满足要求"
    );
    await expect(verificationValue(page, "runner")).toContainText("python-3.10");
    await expect(block).toContainText("不会在本机运行测试");
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
  });

  test("shows 本地未托管 for a local checkout with detected requirements", async ({ page }) => {
    await page.route(DETECTION_GLOB, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(VERIFICATION_LOCAL_UNHOSTED)
      })
    );
    await openDetectionArea(page);

    const block = page.locator(".verification-config-card");
    await expect(block.getByText("自动检测", { exact: true })).toBeVisible();
    await expect(block.getByText("本地未托管", { exact: true })).toBeVisible();
    await expect(verificationValue(page, "runner")).toContainText("尚未绑定 runner");
  });

  test("PPTForge placeholder screenshot scenario lists concrete checks, suggestions, and truthful actions", async ({
    page,
    browserName
  }) => {
    let detectionCalls = 0;
    await page.route(DETECTION_GLOB, (route) => {
      detectionCalls += 1;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(PPT_FORGE_PLACEHOLDER_DETECTION)
      });
    });
    await openDetectionArea(page);

    const card = page.locator(".detection-card");
    const block = page.locator(".verification-config-card");
    await expect(card).not.toContainText("需补充");
    await expect(block.getByText("配置未完成", { exact: true })).toBeVisible();
    await expect(block.getByRole("heading", { name: "配置检查", exact: true })).toBeVisible();

    const checks = block.locator(".configuration-check-list");
    await expect(checks).toContainText("REPLACE_WITH_TEST_COMMAND");
    await expect(checks).toContainText("REPLACE_WITH_STATIC_COMMAND");
    await expect(checks).toContainText("root/apps.yaml");
    await expect(checks).toContainText("模板占位，未验证/未安装");
    await expect(checks).toContainText("执行环境尚未绑定 runner");

    await expect(verificationValue(page, "test")).toHaveText("模板占位，未验证");
    await expect(verificationValue(page, "test")).not.toContainText("REPLACE_WITH");
    await expect(verificationValue(page, "static")).toHaveText("模板占位，未验证");
    await expect(verificationValue(page, "static")).not.toContainText("REPLACE_WITH");
    await expect(verificationValue(page, "build")).toHaveText("未检测到");
    await expect(detectionValue(page, "测试命令")).toHaveText("模板占位，未验证");

    await expect(detectionValue(page, "Change Harness")).toContainText("模板占位，未验证/未安装");
    await expect(detectionValue(page, "Root")).toHaveText("模板占位，未验证/未安装");
    await expect(detectionValue(page, "App")).toHaveText("模板占位，未验证/未安装");
    await expect(card).not.toContainText("2 个 App");
    await expect(card).not.toContainText("保护已生效");

    const suggestions = block.locator(".configuration-suggestions");
    await expect(suggestions).toContainText("ruff check src tests && mypy src");
    await expect(suggestions).toContainText("pytest");
    await expect(suggestions).toContainText("pptforge build examples/sample_spec.yaml -o build/sample.pptx");
    await expect(suggestions).not.toContainText("REPLACE_WITH");
    await expect(block).toContainText("来源：.github/workflows/ci.yml");

    const useCi = block.getByRole("button", { name: "使用检测到的 CI 命令", exact: true });
    await expect(useCi).toBeEnabled();
    await useCi.click();
    const drawer = page.locator("#drawer");
    await expect(drawer).toBeVisible();
    await expect(page.locator("#drawer-title")).toHaveText("使用检测到的 CI 命令");
    await expect(drawer).toContainText("本页不会直接写入仓库");
    await expect(drawer).toContainText("应用位置：profiles/change-harness.json → phases.static.command");
    await expect(drawer).toContainText("应用位置：profiles/change-harness.json → phases.tests.command");
    await expect(drawer).toContainText("ruff check src tests && mypy src");
    await expect(drawer).toContainText("pytest");
    await expect(drawer).toContainText("R2/真实保护");
    const copyAll = drawer.getByRole("button", { name: "复制全部建议命令", exact: true });
    await expect(copyAll).toBeVisible();
    if (browserName === "chromium") {
      await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
      await copyAll.click();
      await expect(page.locator("#toast")).toContainText("已复制");
      const copied = await page.evaluate(() => navigator.clipboard.readText());
      expect(copied).toContain("pytest");
      expect(copied).toContain("ruff check src tests && mypy src");
    }
    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();

    await block.getByRole("button", { name: "配置 CI 绑定", exact: true }).click();
    await expect(drawer).toBeHidden();
    const bindingCard = page.locator("#ci-binding-card");
    await expect(bindingCard).toBeVisible();
    await expect(bindingCard.getByRole("heading", { name: "CI 绑定与观测", exact: true })).toBeVisible();
    await expect(bindingCard).toContainText("候选检查（本地检测，非观测证据）");
    await expect(bindingCard).toContainText("不代表分支保护");

    const beforeRefresh = detectionCalls;
    await block.getByRole("button", { name: "重新检查", exact: true }).click();
    await expect.poll(() => detectionCalls).toBeGreaterThan(beforeRefresh);
    await expect(block.getByRole("heading", { name: "配置检查", exact: true })).toBeVisible();

    await expect(
      page.locator(".detection-card input, .detection-card textarea, .detection-card select")
    ).toHaveCount(0);
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await page.setViewportSize({ width: 880, height: 900 });
    await expectNoHorizontalScroll(page, "PPTForge placeholder detection card at 880px");
    await expectNoSeriousAxeViolations(page, "PPTForge placeholder detection card at 880px");
  });

  test("real clean configuration has no placeholder issues or false template labels", async ({ page }) => {
    await page.route(DETECTION_GLOB, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(VERIFICATION_CLEAN_CONFIG)
      })
    );
    await openDetectionArea(page);

    const card = page.locator(".detection-card");
    const block = page.locator(".verification-config-card");
    await expect(block.getByText("自动检测", { exact: true })).toBeVisible();
    await expect(block.locator(".configuration-check")).toHaveAttribute("data-configuration-check", "clean");
    await expect(block).toContainText("未发现模板占位或缺失项");
    await expect(block).not.toContainText("需补充");
    await expect(block).not.toContainText("REPLACE_WITH");
    await expect(verificationValue(page, "test")).toHaveText("pytest");
    await expect(verificationValue(page, "build")).toHaveText("python -m build");
    await expect(verificationValue(page, "static")).toHaveText("ruff check src tests && mypy src");
    await expect(detectionValue(page, "Root")).toHaveText("已存在（未验证）");
    await expect(detectionValue(page, "App")).toHaveText("2 个 App");
    await expect(detectionValue(page, "Change Harness")).toContainText("已配置");
    await expect(card).not.toContainText("模板占位，未验证/未安装");
    await expect(block.getByRole("button", { name: "使用检测到的 CI 命令", exact: true })).toBeDisabled();
    await expect(card).not.toContainText("保护已生效");
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
  });

  test("missing suggestions keeps concrete gaps and never invents commands", async ({ page }) => {
    await page.route(DETECTION_GLOB, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(VERIFICATION_MISSING_SUGGESTIONS)
      })
    );
    await openDetectionArea(page);

    const block = page.locator(".verification-config-card");
    const checks = block.locator(".configuration-check-list");
    await expect(block.getByText("配置未完成", { exact: true })).toBeVisible();
    await expect(checks).toContainText("未检测到测试命令");
    await expect(checks).toContainText("未检测到静态检查命令");
    await expect(checks).toContainText("执行环境尚未绑定 runner");
    await expect(block.locator(".configuration-suggestions")).toHaveCount(0);
    await expect(block).toContainText("未检测到可用的 CI 建议命令；不会自动编造命令");
    await expect(block.getByRole("button", { name: "使用检测到的 CI 命令", exact: true })).toBeDisabled();
    await expect(block).not.toContainText("python -m pytest");
    await expect(block).not.toContainText("pytest");
    await expect(block).not.toContainText("ruff check");
    await expect(block).not.toContainText("REPLACE_WITH");
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
  });

  test("PPTForge placeholder fixture scenario starts from a real placeholder checkout", async ({
    page
  }) => {
    const placeholderFixture = await startPythonFixture("local_ui_fixture.py", [
      "--scenario",
      "pptforge-placeholder"
    ]);
    try {
      await page.route(DETECTION_GLOB, (route) =>
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(PPT_FORGE_PLACEHOLDER_DETECTION)
        })
      );
      await gotoLocalConsole(page, placeholderFixture.ready.url);
      await openLocalArea(page, "detection");
      await expect(detectionValue(page, "仓库")).toHaveText("ralf003/PPTForge");
      const card = page.locator(".detection-card");
      await expect(card).toContainText("模板占位，未验证/未安装");
      await expect(card).toContainText("配置检查");
      await expect(card).not.toContainText("保护已生效");
    } finally {
      await placeholderFixture.stop();
    }
  });

  test("root and apps template placeholder entries are labeled not installed and not valid root", async ({
    page
  }) => {
    await page.route(DETECTION_GLOB, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(ROOT_APPS_PLACEHOLDER_DETECTION)
      })
    );
    await openDetectionArea(page);

    const card = page.locator(".detection-card");
    await expect(detectionValue(page, "Root")).toHaveText("模板占位，未验证/未安装");
    await expect(detectionValue(page, "App")).toHaveText("模板占位，未验证/未安装");
    await expect(detectionValue(page, "Change Harness")).toContainText("模板占位，未验证/未安装");
    await expect(card).not.toContainText("2 个 App");
    await expect(card).not.toContainText("已配置");
    const checks = page.locator(".verification-config-card .configuration-check-list");
    await expect(checks).toContainText("root/apps.yaml");
    await expect(checks).toContainText("root 策略模板 root/lightweight-policy.json");
    await expect(checks).toContainText("模板占位，未验证/未安装");
    await expect(card).not.toContainText("保护已生效");
    await expect(page.locator("#view").getByText("保护已生效", { exact: true })).toHaveCount(0);
  });
});
