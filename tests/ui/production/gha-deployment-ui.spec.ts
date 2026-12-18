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

async function openIdentityStep(page: Page, url: string): Promise<void> {
  await gotoLocalConsole(page, url);
  await openLocalArea(page, "setup");
  await page.locator(".stepper .step").nth(1).click();
  await expect(page.locator(".identity-wizard")).toBeVisible();
}

test.describe("minimal GitHub Actions deployment UI", () => {
  let fixture: StartedFixture;

  test.beforeEach(async () => {
    fixture = await startPythonFixture("identity_ui_fixture.py", ["--host", "github"]);
  });

  test.afterEach(async () => {
    await fixture?.stop();
  });

  test("offers provider presets and defaults cloud providers to GitHub Actions", async ({
    page
  }) => {
    await openIdentityStep(page, fixture.ready.url);
    const seats = page.locator(".reviewer-registration-seat");
    await expect(seats).toHaveCount(3);

    await expect(page.locator("#reviewer-register-0-provider")).toHaveValue(
      "vendor-managed-kilo-cloud"
    );
    await expect(page.locator("#reviewer-register-1-provider")).toHaveValue(
      "workbuddy-personal"
    );
    await expect(page.locator("#reviewer-register-2-provider")).toHaveValue("local-agent");

    const providerOptions = page.locator("#reviewer-register-0-provider option");
    await expect(providerOptions).toContainText([
      "Kilo Cloud",
      "WorkBuddy Personal (Code CLI)",
      "WorkBuddy Managed Agent",
      "本地 / 自托管 Agent 框架",
      "Kilo CLI（本机 Agent 模板）",
      "OpenClaw（本机 Agent 模板）",
      "Hermes（本机 Agent 模板）",
      "供应商托管 Agent API（Managed Agent）",
      "Raw-model API（低保障 / 可选）",
      "自定义适配器（高级）"
    ]);

    await expect(page.locator("#reviewer-register-0-runner_location")).toHaveValue(
      "github-actions"
    );
    await expect(page.locator("#reviewer-register-1-runner_location")).toHaveValue(
      "github-actions"
    );
    await expect(page.locator("#reviewer-register-2-runner_location")).toHaveValue("local");

    const cloudRunnerOptions = page.locator(
      "#reviewer-register-0-runner_location option"
    );
    await expect(cloudRunnerOptions).toHaveText([
      "GitHub Actions（推荐，cloud API）",
      "本机 / 自托管",
      "远端"
    ]);

    // Local agents only expose local/self-hosted runners; incompatible choices are hidden.
    await page.locator("#reviewer-register-0-provider").selectOption("local-agent-kilo-cli");
    await expect(page.locator("#reviewer-register-0-runner_location")).toHaveValue("local");
    await expect(
      page.locator("#reviewer-register-0-runner_location option")
    ).toHaveText(["本机 / 自托管"]);

    // Returning to a cloud provider restores the recommended GitHub Actions default.
    await page.locator("#reviewer-register-0-provider").selectOption(
      "vendor-managed-kilo-cloud"
    );
    await expect(page.locator("#reviewer-register-0-runner_location")).toHaveValue(
      "github-actions"
    );
    await expect(
      page.locator("#reviewer-register-0-runner_location option")
    ).toHaveCount(3);

    await page.locator("#reviewer-register-2-provider").selectOption("workbuddy-personal");
    await expect(page.locator("#reviewer-register-2-runner_location")).toHaveValue(
      "github-actions"
    );
  });

  test("WorkBuddy Personal needs only an API key and hides internal metadata fields", async ({
    page
  }) => {
    await openIdentityStep(page, fixture.ready.url);
    const seats = page.locator(".reviewer-registration-seat");
    await seats.nth(2).locator('select[id$="-provider"]').selectOption("workbuddy-personal");

    const card = page.locator(".reviewer-registration-seat").nth(2);
    await expect(card.locator('select[id$="-provider"]')).toHaveValue("workbuddy-personal");
    await expect(card.locator('select[id$="-runner_location"]')).toHaveValue(
      "github-actions"
    );
    await expect(card.locator('input[type="password"]')).toHaveCount(1);
    const apiKey = card.locator('input[type="password"]');
    await expect(apiKey).toHaveAttribute("id", "reviewer-register-2-api_key");
    await expect(apiKey).toHaveAttribute("required", "required");
    await expect(apiKey).toHaveAttribute("autocomplete", "new-password");
    await expect(card.locator('input[type="text"], input[type="file"], textarea')).toHaveCount(0);
    await expect(card).toContainText("WorkBuddy API key");

    await expect(page.locator(".identity-wizard")).not.toContainText(
      /Enterprise ID|Agent ID|Session ID|enterprise_id|agent_id|session_id/i
    );
    for (const id of [
      "enterprise",
      "enterprise_id",
      "agent_id",
      "session_id",
      "public_key",
      "public_key_file",
      "keygen",
      "keygen-replace",
      "toggle-public-key",
      "remote-invite",
      "vendor",
      "model_family",
      "framework",
      "context",
      "signing"
    ]) {
      await expect(page.locator(`#reviewer-register-2-${id}`)).toHaveCount(0);
    }
    await expect(card.locator("textarea")).toHaveCount(0);
    await expect(card.locator('input[type="file"]')).toHaveCount(0);
    await expect(card).not.toContainText(/替换|replace/i);

    // Kilo Cloud keeps organization/model settings optional and collapsed.
    const kiloCard = page.locator(".reviewer-registration-seat").nth(0);
    await expect(kiloCard.locator('input[type="password"]')).toHaveCount(1);
    const kiloAdvanced = kiloCard.locator("details.reviewer-cloud-advanced");
    await expect(kiloAdvanced).toHaveCount(1);
    expect(
      await kiloAdvanced.evaluate((node) => (node as HTMLDetailsElement).open)
    ).toBe(false);
    await expect(kiloCard.locator("#reviewer-register-0-kilo_org")).toBeHidden();
    await expect(kiloCard.locator("#reviewer-register-0-kilo_model")).toBeHidden();
    await kiloAdvanced.locator("summary").click();
    await expect(kiloCard.locator("#reviewer-register-0-kilo_org")).toBeVisible();
    await expect(kiloCard.locator("#reviewer-register-0-kilo_org")).toHaveAttribute(
      "aria-required",
      "false"
    );
    await expect(kiloCard.locator("#reviewer-register-0-kilo_model")).toHaveAttribute(
      "aria-required",
      "false"
    );
    for (const id of [
      "public_key",
      "public_key_file",
      "keygen",
      "keygen-replace",
      "toggle-public-key",
      "remote-invite",
      "vendor",
      "model_family",
      "framework",
      "context",
      "signing"
    ]) {
      await expect(page.locator(`#reviewer-register-0-${id}`)).toHaveCount(0);
    }
  });

  test("deployment summary, masked credentials, and truthful copy stay inside 880px", async ({
    page
  }) => {
    await page.setViewportSize({ width: 880, height: 1000 });
    await openIdentityStep(page, fixture.ready.url);

    const summary = page.locator("#deployment-summary");
    await expect(summary).toBeVisible();
    await expect(summary).toContainText("部署摘要");
    await expect(summary).toContainText("GitHub Actions (ubuntu-latest)");
    await expect(summary).toContainText("主评审 · Kilo Cloud");
    await expect(summary).toContainText("对抗评审 · WorkBuddy Personal (Code CLI)");
    await expect(summary).toContainText("契约评审 · 本地 / 自托管 Agent 框架");
    await expect(summary).toContainText("Kilo API key、WorkBuddy API key");
    await expect(summary).toContainText("自动生成并同步 reviewer 密钥");
    await expect(summary.getByRole("button", { name: "预览并继续", exact: true })).toBeVisible();

    await expect(summary).not.toContainText(
      /保护已生效|已受保护|R2 已启用|已启用 R2/
    );
    await expect(page.locator("#identity-reviewers")).not.toContainText(
      /保护已生效|已受保护|R2 已启用|已启用 R2/
    );
    await expect(page.locator("#identity-reviewers")).toContainText("不代表仓库受保护");
    await expect(page.locator("#identity-reviewers input:visible")).not.toHaveCount(0);

    const width = await page
      .locator(".identity-wizard")
      .evaluate((node) => node.getBoundingClientRect().width);
    expect(width).toBeLessThanOrEqual(880);
    await expectNoHorizontalScroll(page, "GitHub Actions deployment UI at 880px");
    await expect(page.locator(".identity-wizard")).toContainText("Reviewer 部署与席位");

    // Credentials are masked password inputs and never appear in page text or content.
    const secret = "wb-super-secret-value-123";
    const wbInput = page.locator("#reviewer-register-1-api_key");
    await expect(wbInput).toHaveAttribute("type", "password");
    await wbInput.fill(secret);
    await expect(wbInput).toHaveValue(secret);
    await expect(summary).not.toContainText(secret);
    await expect(page.locator("body")).not.toContainText(secret);
    expect(await page.content()).not.toContain(secret);
    await expect(page.locator("#reviewer-register-1-api_key-status")).toContainText(
      "已填写"
    );
    await expect(page.locator("#reviewer-register-1-api_key-status")).not.toContainText(
      secret
    );

    // Missing required cloud API keys block preview client-side.
    const requests: string[] = [];
    page.on("request", (request) => {
      if (request.url().includes("/actions/reviewers")) {
        requests.push(request.postData() ?? "");
      }
    });
    await page.getByRole("button", { name: "预览并继续", exact: true }).click();
    await expect(page.locator("#reviewer-form-error")).toBeVisible();
    await expect(page.locator("#reviewer-form-error")).toContainText("Kilo API key");
    expect(requests).toEqual([]);
  });

  test("preview auto-generates keys and never includes API keys in plan or requests", async ({
    page
  }) => {
    await openIdentityStep(page, fixture.ready.url);
    const kiloSecret = "kilo-api-secret-abc";
    const workbuddySecret = "workbuddy-api-secret-xyz";
    await page.locator("#reviewer-register-0-api_key").fill(kiloSecret);
    await page.locator("#reviewer-register-1-api_key").fill(workbuddySecret);

    const keygenRequests: Array<Record<string, unknown>> = [];
    const reviewerRequests: Array<Record<string, unknown>> = [];
    const reviewerBodies: string[] = [];
    page.on("request", (request) => {
      if (request.method() !== "POST" || !request.url().includes("/actions/")) return;
      const body = request.postData() ?? "";
      const parsed = JSON.parse(body || "{}") as Record<string, unknown>;
      if (request.url().includes("/actions/reviewer-keygen")) keygenRequests.push(parsed);
      if (request.url().includes("/actions/reviewers")) {
        reviewerRequests.push(parsed);
        reviewerBodies.push(body);
      }
    });

    await page.getByRole("button", { name: "预览并继续", exact: true }).click();
    await expect(page.locator("#drawer")).toBeVisible();
    await expect.poll(() => reviewerRequests.length).toBe(1);
    expect(keygenRequests).toHaveLength(3);
    expect(keygenRequests).toEqual([
      { seat: "primary_reviewer", replace: false },
      { seat: "adversarial_reviewer", replace: false },
      { seat: "contracts_reviewer", replace: false }
    ]);
    expect(reviewerRequests[0].preview).toBe(true);
    const previewBody = reviewerBodies[0];
    expect(previewBody).not.toContain(kiloSecret);
    expect(previewBody).not.toContain(workbuddySecret);
    expect(previewBody).not.toContain("api_key");
    const plan = reviewerRequests[0].plan as {
      seats: Array<Record<string, unknown>>;
    };
    for (const seat of plan.seats) {
      expect(seat).not.toHaveProperty("api_key");
      expect(seat).not.toHaveProperty("kilo_secret");
    }
    expect(await page.locator("#drawer").innerText()).not.toContain(kiloSecret);
    expect(await page.locator("#drawer").innerText()).not.toContain(workbuddySecret);
    await expect(page.locator("#drawer")).toContainText("Provider");
    await expect(page.locator("#drawer")).toContainText("Runner");
    await expect(page.locator("#drawer")).toContainText("Reviewer 密钥");
    await expect(page.locator("#drawer")).not.toContainText("模型族");
    await expect(page.locator("#drawer")).not.toContainText("上下文");
    await expect(page.locator("#drawer")).not.toContainText("签名方式");

    // Generated keys are reused on a second preview without extra keygen calls.
    await page.keyboard.press("Escape");
    await expect(page.locator("#drawer")).toBeHidden();
    await page.getByRole("button", { name: "预览并继续", exact: true }).click();
    await expect(page.locator("#drawer")).toBeVisible();
    await expect.poll(() => reviewerRequests.length).toBe(2);
    expect(keygenRequests).toHaveLength(3);
    await expect(page.locator("#reviewer-register-0-key-status")).toContainText(
      "reviewer 密钥已生成"
    );
    await page.keyboard.press("Escape");
  });

  test("Prepare keeps hash and internal reviewer fields out of the normal flow", async ({
    page
  }) => {
    await gotoLocalConsole(page, fixture.ready.url);
    await openLocalArea(page, "setup");
    await page.locator(".stepper .step").first().click();

    await expect(page.locator("#setup-plan-form")).toBeHidden();
    await expect(page.locator("#setup-harness-sha")).toBeHidden();
    await expect(page.locator("#setup-reviewer-0-vendor")).toBeHidden();
    await expect(page.locator("#setup-candidate-advanced")).toBeVisible();
    await page.locator("#setup-candidate-advanced > summary").click();
    await expect(page.locator("#setup-plan-form")).toBeVisible();
    await expect(page.locator("#setup-harness-sha")).toBeVisible();
  });
});
