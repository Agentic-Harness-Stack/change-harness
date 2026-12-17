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
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

const HARNESS_SHA = "470e1acde88d98d232dc057356bd5a8f6381e967";
const PUBLIC_KEY_A = `-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAESldSi/08p2KiXOvKL98SrXU2Qrwf
/Y99bXveujJVfKlHfwxehFQaKu3gZXKcT2YqK0T/2PVM4EklvepYP6vBmQ==
-----END PUBLIC KEY-----
`;
const PUBLIC_KEY_B = `-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAETAlcSthvpPfnzUWvDN7GGisUqQLy
7/hbbwFPaftqgcIUk5iGS4KmV2x9zDiuqrbDfpNLCajjIZ5kCW2KJlYPVQ==
-----END PUBLIC KEY-----
`;
const PRIVATE_KEY = `-----BEGIN PRIVATE KEY-----
MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgsecretmaterial
-----END PRIVATE KEY-----
`;

function keyId(value: string): string {
  return createHash("sha256").update(value, "utf8").digest("hex");
}

async function openPrepareStep(page: Page, url: string): Promise<void> {
  await gotoLocalConsole(page, url);
  await openLocalArea(page, "setup");
  await page.locator(".stepper .step").first().click();
  await expect(page.locator("#setup-plan-form")).toBeVisible();
}

async function openIdentityStep(page: Page, url: string): Promise<void> {
  await gotoLocalConsole(page, url);
  await openLocalArea(page, "setup");
  await page.locator(".stepper .step").nth(1).click();
  await expect(page.locator(".identity-wizard")).toBeVisible();
}

async function fillSeatRow(
  page: Page,
  prefix: "setup-reviewer" | "reviewer-register",
  index: number,
  agent: string,
  tag: string
): Promise<void> {
  if (prefix === "reviewer-register") {
    await page
      .locator(".reviewer-registration-seat details.reviewer-seat-advanced")
      .evaluateAll((nodes) => nodes.forEach((node) => { (node as HTMLDetailsElement).open = true; }));
  }
  await page.locator(`#${prefix}-${index}-owner`).fill("acme");
  await page.locator(`#${prefix}-${index}-agent`).fill(agent);
  await page.locator(`#${prefix}-${index}-principal`).fill(`agent:${agent}`);
  await page.locator(`#${prefix}-${index}-vendor`).fill(`vendor-${tag}`);
  await page.locator(`#${prefix}-${index}-model_family`).fill(`model-${tag}`);
  await page.locator(`#${prefix}-${index}-framework`).fill(`framework-${tag}`);
  await page.locator(`#${prefix}-${index}-context`).fill(`context-${tag}`);
}

async function fillDualSetupSeats(page: Page): Promise<void> {
  await fillSeatRow(page, "setup-reviewer", 0, "kilo", "kilo");
  await fillSeatRow(page, "setup-reviewer", 1, "workbuddy", "workbuddy");
}

async function fillDualReviewerSeats(page: Page): Promise<void> {
  await fillSeatRow(page, "reviewer-register", 0, "kilo", "kilo");
  await fillSeatRow(page, "reviewer-register", 1, "workbuddy", "workbuddy");
}

test.describe("dual-seat reviewer onboarding UI", () => {
  let fixture: StartedFixture;

  test.beforeEach(async () => {
    fixture = await startPythonFixture("identity_ui_fixture.py", ["--host", "github"]);
  });

  test.afterEach(async () => {
    await fixture?.stop();
  });

  test("default triple compatibility and explicit dual selector with two automated Kilo/WorkBuddy seats", async ({
    page
  }) => {
    await openPrepareStep(page, fixture.ready.url);

    const setupAssurance = page.locator("#setup-assurance");
    await expect(setupAssurance).toHaveValue("triple");
    await expect(setupAssurance.locator("option")).toHaveCount(2);
    await expect(setupAssurance.locator("option").nth(0)).toHaveText(
      "triple · 3 个评审席（默认）"
    );
    await expect(setupAssurance.locator("option").nth(1)).toHaveText(
      "dual · 2 个自动评审席（Kilo / WorkBuddy）"
    );
    await expect(page.locator("#setup-plan-form")).toContainText("single 未受支持");
    await expect(page.locator("#setup-plan-form")).toContainText("R1/pilot");
    await expect(page.locator("#setup-plan-form")).toContainText("不能用于 R2");
    await expect(page.locator(".setup-seat")).toHaveCount(3);
    await expect(page.locator(".setup-seat legend")).toHaveText([
      "主评审 · primary_reviewer",
      "对抗评审 · adversarial_reviewer",
      "契约评审 · contracts_reviewer"
    ]);

    await setupAssurance.selectOption("dual");
    await expect(page.locator(".setup-seat")).toHaveCount(2);
    const dualSeats = page.locator(".setup-seat");
    await expect(dualSeats.nth(0).locator("legend")).toHaveText("Kilo · primary_reviewer");
    await expect(dualSeats.nth(1).locator("legend")).toHaveText(
      "WorkBuddy · adversarial_reviewer"
    );
    await expect(dualSeats.nth(0)).toContainText("Kilo");
    await expect(dualSeats.nth(1)).toContainText("WorkBuddy");
    await expect(dualSeats.nth(0)).toContainText("不会自动创建 human 或 import 席位");
    for (const index of [0, 1]) {
      await expect(page.locator(`#setup-reviewer-${index}-agent`)).toHaveValue(
        index === 0 ? "kilo" : "workbuddy"
      );
      await expect(page.locator(`#setup-reviewer-${index}-execution`)).toHaveValue(
        index === 0 ? "http-json" : "command"
      );
      await expect(page.locator(`#setup-reviewer-${index}-execution option`)).toHaveText([
        "命令（自动评审）",
        "HTTP JSON（自动评审）"
      ]);
      await expect(page.locator(`#setup-reviewer-${index}-signing option`)).toHaveText([
        "运行时签名",
        "外部签名器",
        "工具托管"
      ]);
    }
    await expect(page.locator(".setup-c0-blocked")).toContainText("C0 在 dual 模式下受阻");
    await expect(page.locator(".setup-c0-blocked")).toContainText(
      "C0 仍需要 3 个独立评审席与 root（3-of-3）"
    );
    await expect(page.locator("#setup-plan-form")).toContainText("不代表已启用 R2");
    await expect(page.locator(".setup-seat")).toHaveCount(2);

    const requests: Array<Record<string, unknown>> = [];
    page.on("request", (request) => {
      if (request.url().includes("/actions/setup") && request.method() === "POST") {
        requests.push(JSON.parse(request.postData() ?? "{}") as Record<string, unknown>);
      }
    });
    await page.locator("#setup-harness-sha").fill(HARNESS_SHA);
    await fillDualSetupSeats(page);
    await page.locator("#setup-confirm").check();
    await page.getByRole("button", { name: "预览候选文件", exact: true }).click();
    await expect(page.locator("#drawer")).toBeVisible();
    expect(requests).toHaveLength(1);
    expect(requests[0].preview).toBe(true);
    const previewPlan = requests[0].plan as {
      assurance: string;
      reviewer_count: number;
      reviewers: Array<{ seat: string; agent: string; execution: string }>;
    };
    expect(previewPlan.assurance).toBe("dual");
    expect(previewPlan.reviewer_count).toBe(2);
    expect(previewPlan.reviewers).toHaveLength(2);
    expect(previewPlan.reviewers.map((item) => item.seat)).toEqual([
      "primary_reviewer",
      "adversarial_reviewer"
    ]);
    expect(previewPlan.reviewers.map((item) => item.agent)).toEqual(["kilo", "workbuddy"]);
    expect(previewPlan.reviewers.map((item) => item.execution)).toEqual([
      "http-json",
      "command"
    ]);
    expect(
      requests.some((body) => body.preview === false),
      "preview must not trigger a write"
    ).toBe(false);
    const drawer = page.locator("#drawer");
    await expect(drawer).toContainText("2 个自动评审席（Kilo / WorkBuddy）");
    await expect(drawer).toContainText("Kilo · primary_reviewer");
    await expect(drawer).toContainText("WorkBuddy · adversarial_reviewer");
    await expect(drawer).toContainText("C0 在 dual 模式下受阻");
    await expect(drawer).toContainText("候选写入不代表 R2 或保护已启用");
    await expect(drawer).not.toContainText("ch reviewer setup");
    await expect(drawer).not.toContainText("ch reviewer add");
    expect(
      existsSync(path.join(fixture.ready.root as string, ".change-harness", "reviewer-plan.json"))
    ).toBe(false);
    await page.keyboard.press("Escape");
    await expect(page.locator("#drawer")).toBeHidden();

    await page.locator(".stepper .step").nth(1).click();
    await expect(page.locator(".identity-wizard")).toBeVisible();
    const reviewerAssurance = page.locator("#reviewer-assurance");
    await expect(reviewerAssurance).toHaveValue("triple");
    await expect(reviewerAssurance.locator("option")).toHaveCount(2);
    await expect(page.locator(".reviewer-registration-seat")).toHaveCount(3);
    await expect(page.locator("#reviewer-registration-form")).toContainText("R1/pilot");
    await expect(reviewerAssurance).toBeVisible();

    await reviewerAssurance.selectOption("dual");
    await expect(page.locator(".reviewer-registration-seat")).toHaveCount(2);
    const reviewerSeats = page.locator(".reviewer-registration-seat");
    await expect(reviewerSeats.nth(0).locator("legend")).toHaveText(
      "Kilo · primary_reviewer"
    );
    await expect(reviewerSeats.nth(1).locator("legend")).toHaveText(
      "WorkBuddy · adversarial_reviewer"
    );
    await expect(page.locator("#reviewer-register-0-agent")).toHaveValue("kilo");
    await expect(page.locator("#reviewer-register-1-agent")).toHaveValue("workbuddy");
    await expect(page.locator("#reviewer-register-0-execution")).toHaveValue("http-json");
    await expect(page.locator("#reviewer-register-1-execution")).toHaveValue("command");
    for (const index of [0, 1]) {
      await expect(page.locator(`#reviewer-register-${index}-execution option`)).toHaveText([
        "命令（自动评审）",
        "HTTP JSON（自动评审）"
      ]);
      await expect(page.locator(`#reviewer-register-${index}-signing option`)).toHaveText([
        "运行时签名",
        "外部签名器",
        "工具托管"
      ]);
    }
    await expect(page.locator(".reviewer-registration-form .reviewer-c0-blocked")).toContainText(
      "C0 在 dual 模式下受阻"
    );
    await expect(page.locator(".reviewer-registration-seat-list")).toContainText("Kilo");
    await expect(page.locator(".reviewer-registration-seat-list")).toContainText("WorkBuddy");
    await expect(page.locator('.identity-wizard input[type="password"]')).toHaveCount(0);
    await expect(page.locator("#reviewer-register-0-public_key")).toBeVisible();
    await expect(page.locator("#reviewer-register-0-public_key_file")).toHaveAttribute(
      "accept",
      ".pub,text/plain"
    );
    await expect(page.locator(".identity-wizard")).not.toContainText("ch reviewer setup");
    await expect(page.locator(".identity-wizard")).not.toContainText("ch reviewer add");
    await expect(page.locator(".step-panel").getByText("已受保护", { exact: true })).toHaveCount(0);
    await expect(page.locator(".step-panel").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await expectNoHorizontalScroll(page, "reviewer onboarding dual");
  });

  test("previews and writes dual reviewer plan, roster, and public keys without private keys", async ({
    page
  }) => {
    await openIdentityStep(page, fixture.ready.url);
    await page.locator("#reviewer-assurance").selectOption("dual");
    await expect(page.locator(".reviewer-registration-seat")).toHaveCount(2);
    await fillDualReviewerSeats(page);

    await page.locator("#reviewer-register-0-public_key").fill(PUBLIC_KEY_A);
    await page
      .locator("#reviewer-register-1-public_key_file")
      .setInputFiles({
        name: "workbuddy.pub",
        mimeType: "text/plain",
        buffer: Buffer.from(PUBLIC_KEY_B, "utf8")
      });
    await expect(page.locator("#reviewer-register-1-public_key")).toHaveValue(PUBLIC_KEY_B);
    await expect(page.locator("#reviewer-register-1-public_key_file-note")).toContainText(
      "已读取公钥文件：workbuddy.pub"
    );

    const requests: Array<Record<string, unknown>> = [];
    page.on("request", (request) => {
      if (request.url().includes("/actions/reviewers") && request.method() === "POST") {
        requests.push(JSON.parse(request.postData() ?? "{}") as Record<string, unknown>);
      }
    });
    await page.getByRole("button", { name: "预览 Reviewer 注册", exact: true }).click();
    await expect(page.locator("#drawer")).toBeVisible();
    expect(requests).toHaveLength(1);
    expect(requests[0].preview).toBe(true);
    const previewPlan = requests[0].plan as {
      assurance: string;
      reviewer_count: number;
      seats: Array<{ seat: string; agent: string; execution: string }>;
    };
    expect(previewPlan.assurance).toBe("dual");
    expect(previewPlan.reviewer_count).toBe(2);
    expect(previewPlan.seats.map((item) => item.seat)).toEqual([
      "primary_reviewer",
      "adversarial_reviewer"
    ]);
    expect(previewPlan.seats.map((item) => item.agent)).toEqual(["kilo", "workbuddy"]);
    expect(previewPlan.seats[0].execution).toBe("http-json");
    expect(previewPlan.seats[1].execution).toBe("command");
    const publicKeys = requests[0].public_keys as Array<{
      seat: string;
      public_key: string;
    }>;
    expect(publicKeys).toHaveLength(2);
    expect(publicKeys.map((item) => item.public_key)).toEqual([PUBLIC_KEY_A, PUBLIC_KEY_B]);
    expect(JSON.stringify(requests[0])).not.toContain("PRIVATE KEY");

    const root = fixture.ready.root as string;
    expect(existsSync(path.join(root, ".change-harness", "reviewer-plan.json"))).toBe(false);
    const drawer = page.locator("#drawer");
    await expect(drawer).toContainText("2 个自动评审席（Kilo / WorkBuddy）");
    await expect(drawer).toContainText("Kilo · primary_reviewer");
    await expect(drawer).toContainText("WorkBuddy · adversarial_reviewer");
    await expect(drawer).toContainText(keyId(PUBLIC_KEY_A));
    await expect(drawer).toContainText(keyId(PUBLIC_KEY_B));
    await expect(drawer).toContainText("C0 在 dual 模式下受阻");
    await expect(drawer).toContainText("只登记评审计划与公钥，不代表 R2 或保护已启用");
    await expect(drawer).toContainText("公钥校验通过");
    await expect(drawer).not.toContainText("ch reviewer setup");
    await expect(drawer).not.toContainText("ch reviewer add");

    await page.getByRole("button", { name: "确认写入 Reviewer 计划与公钥", exact: true }).click();
    await expect(page.locator("#drawer")).toBeHidden();
    await expect.poll(() => requests.length).toBe(2);
    expect(requests[1].preview).toBe(false);
    expect(typeof requests[1].preview_token).toBe("string");
    expect(JSON.stringify(requests[1])).not.toContain("PRIVATE KEY");

    await expect(page.locator(".reviewer-write-feedback")).toContainText(
      "评审计划/公钥已写入，保护尚未生效"
    );
    await expect(page.locator(".reviewer-write-feedback")).toContainText(
      "仍需每个席位测试与 root 离线签名"
    );
    await expect(page.locator(".reviewer-registration-seat")).toHaveCount(2);
    await expect(page.locator(".step-panel").getByText("保护已生效", { exact: true })).toHaveCount(0);
    await expect(page.locator(".step-panel").getByText("已受保护", { exact: true })).toHaveCount(0);

    const plan = JSON.parse(
      readFileSync(path.join(root, ".change-harness", "reviewer-plan.json"), "utf8")
    ) as {
      assurance: string;
      reviewer_count: number;
      seats: Array<{ seat: string; agent: string }>;
    };
    expect(plan.assurance).toBe("dual");
    expect(plan.reviewer_count).toBe(2);
    expect(plan.seats.map((item) => item.seat)).toEqual([
      "primary_reviewer",
      "adversarial_reviewer"
    ]);
    expect(plan.seats.map((item) => item.agent)).toEqual(["kilo", "workbuddy"]);
    expect(
      readFileSync(path.join(root, "root", "reviewer-pubkeys", "kilo.pub"), "utf8")
    ).toBe(PUBLIC_KEY_A);
    expect(
      readFileSync(path.join(root, "root", "reviewer-pubkeys", "workbuddy.pub"), "utf8")
    ).toBe(PUBLIC_KEY_B);
    const roster = JSON.parse(
      readFileSync(path.join(root, "root", "seat-roster.json"), "utf8")
    ) as Record<string, { seat: string }>;
    expect(Object.keys(roster).sort()).toEqual(["kilo", "workbuddy"]);
    expect(roster.kilo.seat).toBe("primary_reviewer");
    expect(roster.workbuddy.seat).toBe("adversarial_reviewer");
    expect(readFileSync(path.join(root, "root", "seat-roster.json"), "utf8")).not.toContain(
      "PRIVATE KEY"
    );
    expect(
      readFileSync(path.join(root, ".change-harness", "reviewer-plan.json"), "utf8")
    ).not.toContain("PRIVATE KEY");
    for (const directory of [".change-harness", "root"]) {
      const stack = [path.join(root, directory)];
      while (stack.length) {
        const current = stack.pop() as string;
        if (!existsSync(current)) continue;
        const fs = await import("node:fs");
        for (const entry of fs.readdirSync(current, { withFileTypes: true })) {
          const full = path.join(current, entry.name);
          if (entry.isDirectory()) stack.push(full);
          else if (entry.isFile()) {
            expect(readFileSync(full, "utf8")).not.toContain("PRIVATE KEY");
          }
        }
      }
    }
  });

  test("rejects private key paste and file upload before any request or write", async ({
    page
  }) => {
    await openIdentityStep(page, fixture.ready.url);
    await page.locator("#reviewer-assurance").selectOption("dual");
    await expect(page.locator(".reviewer-registration-seat")).toHaveCount(2);
    await fillDualReviewerSeats(page);

    const requests: string[] = [];
    page.on("request", (request) => {
      if (request.url().includes("/actions/reviewers")) requests.push(request.postData() ?? "");
    });

    await page.locator("#reviewer-register-0-public_key").fill(PRIVATE_KEY);
    await page.getByRole("button", { name: "预览 Reviewer 注册", exact: true }).click();
    await expect(page.locator("#reviewer-form-error")).toBeVisible();
    await expect(page.locator("#reviewer-form-error")).toContainText("私钥");
    await expect(page.locator("#reviewer-form-error")).toContainText("公钥");
    expect(requests, "private key paste must not reach the API").toEqual([]);

    await page.locator("#reviewer-register-0-public_key").fill("");
    await page.locator("#reviewer-register-0-public_key_file").setInputFiles({
      name: "agent.key",
      mimeType: "text/plain",
      buffer: Buffer.from(PRIVATE_KEY, "utf8")
    });
    await expect(page.locator("#reviewer-register-0-public_key_file-note")).toContainText(
      "已拒绝 agent.key"
    );
    await expect(page.locator("#reviewer-register-0-public_key_file-note")).toContainText(
      "私钥"
    );
    await expect(page.locator("#reviewer-register-0-public_key")).toHaveValue("");
    await page.getByRole("button", { name: "预览 Reviewer 注册", exact: true }).click();
    await expect(page.locator("#reviewer-form-error")).toBeVisible();
    await expect(page.locator("#reviewer-form-error")).toContainText("私钥");
    expect(requests, "private key file must not reach the API").toEqual([]);

    await page.locator("#reviewer-register-0-public_key").fill("not-a-public-key");
    await page.getByRole("button", { name: "预览 Reviewer 注册", exact: true }).click();
    await expect(page.locator("#reviewer-form-error")).toContainText("公钥无效");
    expect(requests, "invalid public key must not reach the API").toEqual([]);

    const root = fixture.ready.root as string;
    expect(existsSync(path.join(root, ".change-harness", "reviewer-plan.json"))).toBe(false);
    expect(existsSync(path.join(root, "root", "seat-roster.json"))).toBe(false);
    await expect(page.locator('.identity-wizard input[type="password"]')).toHaveCount(0);
  });

  test("default triple identity reviewer form stays three seats with triple-only human options", async ({
    page
  }) => {
    await openIdentityStep(page, fixture.ready.url);

    await expect(page.locator("#reviewer-assurance")).toHaveValue("triple");
    const reviewerSeats = page.locator(".reviewer-registration-seat");
    await expect(reviewerSeats).toHaveCount(3);
    await expect(reviewerSeats.locator("legend")).toHaveText([
      "主评审 · primary_reviewer",
      "对抗评审 · adversarial_reviewer",
      "契约评审 · contracts_reviewer"
    ]);
    await expect(reviewerSeats.nth(0)).not.toContainText("Kilo");
    await expect(reviewerSeats.nth(1)).not.toContainText("WorkBuddy");
    for (const index of [0, 1, 2]) {
      await expect(page.locator(`#reviewer-register-${index}-execution option`)).toHaveText([
        "命令",
        "HTTP JSON",
        "人工",
        "导入证明"
      ]);
      await expect(page.locator(`#reviewer-register-${index}-signing option`)).toHaveText([
        "运行时签名",
        "外部签名器",
        "工具托管",
        "建议（仅人工/导入证明）"
      ]);
    }
    await expect(page.locator(".reviewer-c0-blocked")).toHaveCount(0);
    await expect(page.locator(".identity-wizard")).toContainText(
      "C0 仍需要 3 个独立评审席与 root（3-of-3）"
    );

    await page.locator("#reviewer-assurance").selectOption("dual");
    await expect(page.locator(".reviewer-registration-seat")).toHaveCount(2);
    await page.locator("#reviewer-assurance").selectOption("triple");
    await expect(page.locator(".reviewer-registration-seat")).toHaveCount(3);
  });
});
