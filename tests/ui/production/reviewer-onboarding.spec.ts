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
import { existsSync, readFileSync, readdirSync } from "node:fs";
import path from "node:path";

async function openIdentityStep(page: Page, url: string): Promise<void> {
  await gotoLocalConsole(page, url);
  await openLocalArea(page, "setup");
  await page.locator(".stepper .step").nth(1).click();
  await expect(page.locator(".identity-wizard")).toBeVisible();
  await openIdentityHandoff(page);
}

async function openIdentityHandoff(page: Page): Promise<void> {
  if (await page.locator("#identity-handoff-group").isHidden()) {
    await page.locator("#identity-handoff-toggle").click();
  }
  await expect(page.locator("#identity-handoff-group")).toBeVisible();
}

test.describe("reviewer deployment onboarding UI", () => {
  let fixture: StartedFixture;

  test.beforeEach(async () => {
    fixture = await startPythonFixture("identity_ui_fixture.py", ["--host", "github"]);
  });

  test.afterEach(async () => {
    await fixture?.stop();
  });

  test("defaults to triple and switches to dual with the same minimal cards", async ({
    page
  }) => {
    await openIdentityStep(page, fixture.ready.url);

    const assurance = page.locator("#reviewer-assurance");
    await expect(assurance).toHaveValue("triple");
    await expect(assurance.locator("option")).toHaveText([
      "triple · 3 个评审席（默认）",
      "dual · 2 个自动评审席（provider 可选）"
    ]);
    await expect(page.locator("#reviewer-registration-form")).toContainText("R1/pilot");
    await expect(page.locator("#reviewer-registration-form")).toContainText("不能用于 R2");
    await expect(page.locator("#identity-reviewers")).toContainText(
      "C0 仍需要 3 个独立评审席与 root（3-of-3）"
    );
    const seats = page.locator(".reviewer-registration-seat");
    await expect(seats).toHaveCount(3);
    await expect(seats.locator("legend")).toHaveText([
      "主评审 · primary_reviewer",
      "对抗评审 · adversarial_reviewer",
      "契约评审 · contracts_reviewer"
    ]);
    await expect(page.locator("#reviewer-register-0-provider")).toHaveValue(
      "kilo-cloud"
    );
    await expect(page.locator("#reviewer-register-1-provider")).toHaveValue(
      "workbuddy-code-cli"
    );
    await expect(page.locator("#reviewer-register-2-provider")).toHaveValue("local-agent");
    await expect(page.locator(".identity-wizard")).not.toContainText("ch reviewer setup");
    await expect(page.locator(".identity-wizard")).not.toContainText("ch reviewer add");
    await expect(page.locator(".step-panel").getByText("已受保护", { exact: true })).toHaveCount(0);
    await expect(page.locator(".step-panel").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await expectNoHorizontalScroll(page, "reviewer deployment triple");

    await assurance.selectOption("dual");
    await expect(page.locator(".reviewer-registration-seat")).toHaveCount(2);
    const dualSeats = page.locator(".reviewer-registration-seat");
    await expect(dualSeats.nth(0).locator("legend")).toHaveText(
      "主评审 · primary_reviewer"
    );
    await expect(dualSeats.nth(1).locator("legend")).toHaveText(
      "对抗评审 · adversarial_reviewer"
    );
    await expect(page.locator("#reviewer-register-0-provider")).toHaveValue(
      "kilo-cloud"
    );
    await expect(page.locator("#reviewer-register-1-provider")).toHaveValue(
      "workbuddy-code-cli"
    );
    await expect(page.locator("#reviewer-register-0-runner_location")).toHaveValue(
      "github-actions"
    );
    await expect(page.locator("#reviewer-register-1-runner_location")).toHaveValue(
      "github-actions"
    );
    await expect(page.locator(".reviewer-registration-form .reviewer-c0-blocked")).toContainText(
      "C0 在 dual 模式下受阻"
    );
    await expect(page.locator("#reviewer-register-0-api_key")).toHaveAttribute(
      "type",
      "password"
    );
    await expect(page.locator("#reviewer-register-1-api_key")).toHaveAttribute(
      "type",
      "password"
    );
    await expect(page.locator("#reviewer-register-0-public_key")).toHaveCount(0);
    await expect(page.locator("#reviewer-register-0-keygen-replace")).toHaveCount(0);
    await expect(page.locator("#deployment-summary")).toContainText(
      "GitHub Actions (ubuntu-latest)"
    );
    await expect(page.locator("#deployment-summary")).toHaveCount(1);
    await expectNoHorizontalScroll(page, "reviewer deployment dual");
  });

  test("previews, auto-generates keys, writes dual plan/roster, and never sends API keys", async ({
    page
  }) => {
    await openIdentityStep(page, fixture.ready.url);
    await page.locator("#reviewer-assurance").selectOption("dual");
    await expect(page.locator(".reviewer-registration-seat")).toHaveCount(2);

    const kiloKey = "kilo-cloud-secret-value";
    const workbuddyKey = "workbuddy-secret-value";
    await page.locator("#reviewer-register-0-api_key").fill(kiloKey);
    await page.locator("#reviewer-register-1-api_key").fill(workbuddyKey);

    const keygenRequests: Array<Record<string, unknown>> = [];
    const keygenResponses: Array<Record<string, unknown>> = [];
    const reviewerRequests: Array<Record<string, unknown>> = [];
    const reviewerBodies: string[] = [];
    const credentialRequests: Array<Record<string, unknown>> = [];
    page.on("request", (request) => {
      if (request.method() !== "POST" || !request.url().includes("/actions/")) return;
      const raw = request.postData() ?? "";
      if (request.url().includes("/actions/providers/credentials")) {
        credentialRequests.push(JSON.parse(raw) as Record<string, unknown>);
      }
      if (request.url().includes("/actions/reviewer-keygen")) {
        keygenRequests.push(JSON.parse(raw) as Record<string, unknown>);
      }
      if (request.url().includes("/actions/reviewers")) {
        reviewerRequests.push(JSON.parse(raw) as Record<string, unknown>);
        reviewerBodies.push(raw);
      }
    });
    page.on("response", async (response) => {
      if (
        response.url().includes("/actions/reviewer-keygen") &&
        response.request().method() === "POST"
      ) {
        keygenResponses.push((await response.json()) as Record<string, unknown>);
      }
    });

    await page.getByRole("button", { name: "下一步：预览并继续", exact: true }).click();
    await expect(page.locator("#drawer")).toBeVisible();
    await expect.poll(() => reviewerRequests.length).toBe(1);
    expect(credentialRequests).toEqual([
      { provider: "kilo-cloud", api_key: kiloKey },
      { provider: "workbuddy-code-cli", api_key: workbuddyKey }
    ]);
    expect(keygenRequests).toEqual([
      { seat: "primary_reviewer", replace: false },
      { seat: "adversarial_reviewer", replace: false }
    ]);
    expect(keygenResponses).toHaveLength(2);
    const keyBySeat = new Map(
      keygenResponses.map((item, index) => [
        index === 0 ? "primary_reviewer" : "adversarial_reviewer",
        item
      ])
    );
    for (const result of keygenResponses) {
      expect(Object.keys(result).sort()).toEqual(["key_id", "public_key", "status"]);
      expect(result.status).toBe("generated");
      expect(JSON.stringify(result)).not.toContain("PRIVATE KEY");
    }

    expect(reviewerRequests[0].preview).toBe(true);
    const previewPlan = reviewerRequests[0].plan as {
      assurance: string;
      reviewer_count: number;
      seats: Array<{
        seat: string;
        agent: string;
        execution: string;
        provider: string;
        runner_location: string;
      }>;
    };
    expect(previewPlan.assurance).toBe("dual");
    expect(previewPlan.reviewer_count).toBe(2);
    expect(previewPlan.seats.map((item) => item.seat)).toEqual([
      "primary_reviewer",
      "adversarial_reviewer"
    ]);
    expect(previewPlan.seats.map((item) => item.agent)).toEqual([
      "kilo-cloud-primary",
      "workbuddy-personal-adversarial"
    ]);
    expect(previewPlan.seats.map((item) => item.execution)).toEqual([
      "http-json",
      "command"
    ]);
    expect(previewPlan.seats.map((item) => item.provider)).toEqual([
      "kilo-cloud",
      "workbuddy-code-cli"
    ]);
    expect(previewPlan.seats.map((item) => item.runner_location)).toEqual([
      "github-actions",
      "github-actions"
    ]);
    const publicKeys = reviewerRequests[0].public_keys as Array<{
      seat: string;
      public_key: string;
    }>;
    expect(publicKeys).toHaveLength(2);
    expect(publicKeys.find((item) => item.seat === "primary_reviewer")?.public_key).toBe(
      String(keyBySeat.get("primary_reviewer")?.public_key)
    );
    expect(publicKeys.find((item) => item.seat === "adversarial_reviewer")?.public_key).toBe(
      String(keyBySeat.get("adversarial_reviewer")?.public_key)
    );
    expect(JSON.stringify(reviewerRequests[0])).not.toContain(kiloKey);
    expect(JSON.stringify(reviewerRequests[0])).not.toContain(workbuddyKey);
    expect(reviewerBodies[0]).not.toContain("PRIVATE KEY");
    expect(reviewerBodies[0]).not.toContain(kiloKey);
    expect(reviewerBodies[0]).not.toContain(workbuddyKey);

    const root = fixture.ready.root as string;
    expect(existsSync(path.join(root, ".change-harness", "reviewer-plan.json"))).toBe(false);
    const drawer = page.locator("#drawer");
    await expect(drawer).toContainText("2 个自动评审席（Provider 可选）");
    await expect(drawer).toContainText("主评审 · primary_reviewer");
    await expect(drawer).toContainText("对抗评审 · adversarial_reviewer");
    await expect(drawer).toContainText("C0 在 dual 模式下受阻");
    await expect(drawer).toContainText("Provider");
    await expect(drawer).toContainText("Runner");
    await expect(drawer).toContainText("Reviewer 密钥");
    await expect(drawer).not.toContainText("模型族");
    await expect(drawer).not.toContainText("上下文");
    await expect(drawer).not.toContainText("签名方式");
    await expect(drawer).not.toContainText(kiloKey);
    await expect(drawer).not.toContainText(workbuddyKey);
    await expect(drawer).not.toContainText("ch reviewer setup");
    await expect(drawer).not.toContainText("ch reviewer add");
    await expect(drawer).not.toContainText("保护已生效");
    await expect(drawer).not.toContainText("R2 已启用");

    await page.getByRole("button", { name: "确认写入 Reviewer 计划与公钥", exact: true }).click();
    await expect(page.locator("#drawer")).toBeHidden();
    await expect.poll(() => reviewerRequests.length).toBe(2);
    expect(reviewerRequests[1].preview).toBe(false);
    expect(typeof reviewerRequests[1].preview_token).toBe("string");
    expect(reviewerBodies[1]).not.toContain("PRIVATE KEY");
    expect(reviewerBodies[1]).not.toContain(kiloKey);
    expect(reviewerBodies[1]).not.toContain(workbuddyKey);

    expect(credentialRequests).toHaveLength(2);
    await expect(page.locator(".reviewer-write-feedback")).toContainText(
      "评审计划与 Reviewer 密钥已写入，保护尚未生效"
    );
    await expect(page.locator(".reviewer-write-feedback")).toContainText(
      "仍需每个席位测试与 root 离线签名"
    );
    await expect(page.locator(".step-panel").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await expect(page.locator(".step-panel").getByText("已受保护", { exact: true })).toHaveCount(0);

    const plan = JSON.parse(
      readFileSync(path.join(root, ".change-harness", "reviewer-plan.json"), "utf8")
    ) as {
      assurance: string;
      reviewer_count: number;
      seats: Array<{
        seat: string;
        agent: string;
        provider: string;
        runner_location: string;
      }>;
    };
    expect(plan.assurance).toBe("dual");
    expect(plan.reviewer_count).toBe(2);
    expect(plan.seats.map((item) => item.seat)).toEqual([
      "primary_reviewer",
      "adversarial_reviewer"
    ]);
    expect(plan.seats.map((item) => item.agent)).toEqual([
      "kilo-cloud-primary",
      "workbuddy-personal-adversarial"
    ]);
    expect(plan.seats.map((item) => item.provider)).toEqual([
      "kilo-cloud",
      "workbuddy-code-cli"
    ]);
    expect(plan.seats.map((item) => item.runner_location)).toEqual([
      "github-actions",
      "github-actions"
    ]);
    for (const seat of plan.seats) {
      const expected = String(keyBySeat.get(seat.seat)?.public_key ?? "");
      expect(
        readFileSync(path.join(root, "root", "reviewer-pubkeys", `${seat.agent}.pub`), "utf8")
      ).toBe(expected);
      expect(readFileSync(path.join(root, ".change-harness", "reviewer-plan.json"), "utf8")).not.toContain(
        "PRIVATE KEY"
      );
      expect(readFileSync(path.join(root, ".change-harness", "reviewer-plan.json"), "utf8")).not.toContain(
        seat.seat === "primary_reviewer" ? kiloKey : workbuddyKey
      );
    }
    const roster = JSON.parse(
      readFileSync(path.join(root, "root", "seat-roster.json"), "utf8")
    ) as Record<string, { seat: string }>;
    expect(Object.values(roster).map((item) => item.seat).sort()).toEqual([
      "adversarial_reviewer",
      "primary_reviewer"
    ]);
    expect(readFileSync(path.join(root, "root", "seat-roster.json"), "utf8")).not.toContain(
      "PRIVATE KEY"
    );
    const repoStack = [root];
    while (repoStack.length) {
      const current = repoStack.pop() as string;
      if (!existsSync(current)) continue;
      for (const entry of readdirSync(current, { withFileTypes: true })) {
        if (entry.name === ".git") continue;
        const full = path.join(current, entry.name);
        if (entry.isDirectory()) repoStack.push(full);
        else if (entry.isFile()) {
          const content = readFileSync(full, "utf8");
          expect(content).not.toContain("PRIVATE KEY");
          expect(content).not.toContain(kiloKey);
          expect(content).not.toContain(workbuddyKey);
        }
      }
    }
  });

  test("reuses existing reviewer keys automatically on repeat preview", async ({
    page
  }) => {
    await openIdentityStep(page, fixture.ready.url);
    await page.locator("#reviewer-assurance").selectOption("dual");
    await page.locator("#reviewer-register-0-api_key").fill("kilo-once");
    await page.locator("#reviewer-register-1-api_key").fill("workbuddy-once");

    const keygenRequests: Array<Record<string, unknown>> = [];
    const reviewerRequests: Array<Record<string, unknown>> = [];
    page.on("request", (request) => {
      if (request.method() !== "POST" || !request.url().includes("/actions/")) return;
      const raw = request.postData() ?? "";
      if (request.url().includes("/actions/reviewer-keygen")) {
        keygenRequests.push(JSON.parse(raw) as Record<string, unknown>);
      }
      if (request.url().includes("/actions/reviewers")) {
        reviewerRequests.push(JSON.parse(raw) as Record<string, unknown>);
      }
    });

    await page.getByRole("button", { name: "下一步：预览并继续", exact: true }).click();
    await expect(page.locator("#drawer")).toBeVisible();
    await expect.poll(() => reviewerRequests.length).toBe(1);
    expect(keygenRequests).toHaveLength(2);
    const firstKeys = reviewerRequests[0].public_keys as Array<{
      seat: string;
      public_key: string;
    }>;
    expect(firstKeys).toHaveLength(2);
    await page.keyboard.press("Escape");
    await expect(page.locator("#drawer")).toBeHidden();

    await page.getByRole("button", { name: "下一步：预览并继续", exact: true }).click();
    await expect(page.locator("#drawer")).toBeVisible();
    await expect.poll(() => reviewerRequests.length).toBe(2);
    expect(keygenRequests).toHaveLength(2);
    expect(reviewerRequests[1].public_keys).toEqual(firstKeys);
    await expect(page.locator("#reviewer-register-0-key-status")).toContainText(
      "reviewer 密钥已生成"
    );
    await expect(page.locator("#reviewer-register-1-keygen-status")).toHaveText(
      "自动生成并同步 reviewer 密钥"
    );
  });
});
