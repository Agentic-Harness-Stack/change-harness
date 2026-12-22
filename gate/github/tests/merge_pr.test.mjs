import test from "node:test";
import assert from "node:assert/strict";
import crypto from "node:crypto";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  MERGE_STRATEGY_DIRECT,
  MERGE_STRATEGY_MERGE_QUEUE,
  MergeRefusal,
  assertDirectMergeAllowed,
  canonicalDocumentDigest,
  canonicalLedgerEvent,
  evaluateCandidateTree,
  parseArgs,
  requiresCandidateTree,
  resolveRiskClass,
  resolveStrategy,
  selectVerdictCheck,
  signLedgerEvent,
  validateCandidateTree,
  validateCandidateCheck,
  validateHeadTree,
  validateLandedTree,
  validatePreMerge,
  validatePullState,
  validateReportAndPermit,
  verifySignedAuthorization,
} from "../merge_pr.mjs";

const REPO = "Agentic-Harness-Stack/change-harness";
const PR = "187";
const PERMIT_ID = "permit-json-test";
const BASE = "a".repeat(40);
const HEAD = "b".repeat(40);
const HEAD_TREE = "c".repeat(40);
const RESULT_TREE = "d".repeat(40);
const OTHER_TREE = "e".repeat(40);
const EVIDENCE_DIGEST = "sha256:" + "1".repeat(64);
const POLICY_DIGEST = "sha256:" + "2".repeat(64);
const APP_ID = 4242;
const INSTALLATION_ID = 99;

function makeReport(overrides = {}) {
  return {
    verdict: "PASS",
    conclusion: "success",
    verification: { signatures_verified: true },
    consumption: { consumed: true },
    authorizes_merge: false,
    external_id: "chv1:test",
    report_digest: "sha256:" + "3".repeat(64),
    inputs: {
      repo: REPO,
      permit_id: PERMIT_ID,
      change_id: PR,
      head_sha: HEAD,
      base_sha: BASE,
      head_tree_sha: HEAD_TREE,
      result_tree_sha: RESULT_TREE,
      evidence_bundle_digest: EVIDENCE_DIGEST,
      policy_digest: POLICY_DIGEST,
      app_id: APP_ID,
      installation_id: INSTALLATION_ID,
    },
    ...overrides,
  };
}

function makePermit(overrides = {}) {
  const issuedAt = Date.now();
  return {
    permit_id: PERMIT_ID,
    repo: REPO,
    change_id: PR,
    head_sha: HEAD,
    base_sha: BASE,
    head_tree_sha: HEAD_TREE,
    result_tree_sha: RESULT_TREE,
    evidence_bundle_digest: EVIDENCE_DIGEST,
    policy_digest: POLICY_DIGEST,
    risk_class: "R0",
    issued_at: new Date(issuedAt).toISOString(),
    expires_at: new Date(issuedAt + 9 * 60 * 1000).toISOString(),
    app_id: APP_ID,
    installation_id: INSTALLATION_ID,
    ...overrides,
  };
}

function makePull(overrides = {}) {
  return {
    head: { sha: HEAD, repo: { full_name: REPO } },
    base: { sha: BASE, ref: "main" },
    ...overrides,
  };
}

function makeCandidateCheck(overrides = {}) {
  return {
    ok: true,
    base: BASE,
    head: HEAD,
    predicted_tree: RESULT_TREE,
    authorized_tree: RESULT_TREE,
    ...overrides,
  };
}

function writeMergeFixtures(permitOverrides = {}) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "merge-pr-candidate-"));
  const reportPath = path.join(directory, "report.json");
  const permitPath = path.join(directory, "permit.json");
  fs.writeFileSync(reportPath, JSON.stringify(makeReport()), "utf8");
  fs.writeFileSync(
    permitPath,
    JSON.stringify(makePermit(permitOverrides)),
    "utf8",
  );
  return { directory, reportPath, permitPath };
}

function expectRefusal(action, pattern) {
  assert.throws(action, (error) => {
    assert.ok(error instanceof MergeRefusal, `expected MergeRefusal, got ${error?.name}`);
    assert.match(error.message, pattern);
    return true;
  });
}

test("accepts a consistent report and permit", () => {
  assert.doesNotThrow(() => validateReportAndPermit(makeReport(), makePermit(), { repo: REPO, pr: PR }));
});

test("accepts a report and permit bound to the configured adjudicator App", () => {
  const validated = validateReportAndPermit(makeReport(), makePermit(), {
    repo: REPO,
    pr: PR,
    expectedAppId: APP_ID,
    expectedInstallationId: INSTALLATION_ID,
  });
  assert.equal(validated.head, HEAD);
});

test("rejects a missing expected adjudicator App id", () => {
  expectRefusal(
    () =>
      validateReportAndPermit(makeReport(), makePermit(), {
        repo: REPO,
        pr: PR,
        expectedAppId: undefined,
        expectedInstallationId: INSTALLATION_ID,
      }),
    /expected adjudicator app id/,
  );
  expectRefusal(
    () =>
      selectVerdictCheck({
        checkRuns: [],
        expectedAppId: undefined,
        externalId: "chv1:test",
      }),
    /expected adjudicator app id must be a positive integer/,
  );
});

test("rejects a permit or report without adjudicator app identity", () => {
  expectRefusal(
    () =>
      validateReportAndPermit(makeReport(), makePermit({ app_id: undefined }), {
        repo: REPO,
        pr: PR,
        expectedAppId: APP_ID,
        expectedInstallationId: INSTALLATION_ID,
      }),
    /permit adjudicator app id must be a positive integer/,
  );
  expectRefusal(
    () =>
      validateReportAndPermit(
        makeReport({ inputs: { ...makeReport().inputs, app_id: undefined } }),
        makePermit(),
        {
          repo: REPO,
          pr: PR,
          expectedAppId: APP_ID,
          expectedInstallationId: INSTALLATION_ID,
        },
      ),
    /report adjudicator app id must be a positive integer/,
  );
});

test("rejects a wrong adjudicator app or installation", () => {
  expectRefusal(
    () =>
      validateReportAndPermit(makeReport(), makePermit({ app_id: 1234 }), {
        repo: REPO,
        pr: PR,
        expectedAppId: APP_ID,
      }),
    /permit app_id does not match the configured adjudicator App/,
  );
  expectRefusal(
    () =>
      validateReportAndPermit(
        makeReport(),
        makePermit({ installation_id: 1234 }),
        {
          repo: REPO,
          pr: PR,
          expectedAppId: APP_ID,
          expectedInstallationId: INSTALLATION_ID,
        },
      ),
    /permit installation_id does not match the configured adjudicator installation/,
  );
  expectRefusal(
    () =>
      validateReportAndPermit(
        makeReport({
          inputs: { ...makeReport().inputs, installation_id: 1234 },
        }),
        makePermit(),
        {
          repo: REPO,
          pr: PR,
          expectedAppId: APP_ID,
          expectedInstallationId: INSTALLATION_ID,
        },
      ),
    /report installation_id does not match the configured adjudicator installation/,
  );
});

test("rejects a permit whose TTL exceeds the policy maximum", () => {
  const permit = makePermit({ expires_at: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString() });
  expectRefusal(
    () => validateReportAndPermit(makeReport(), permit, { repo: REPO, pr: PR }),
    /permit TTL exceeds policy maximum/,
  );
});

test("rejects a permit with no issued_at", () => {
  const permit = makePermit({ issued_at: undefined });
  expectRefusal(
    () => validateReportAndPermit(makeReport(), permit, { repo: REPO, pr: PR }),
    /permit issued_at is invalid/,
  );
});

test("rejects a permit whose expiry precedes issuance", () => {
  const permit = makePermit({ issued_at: new Date(Date.now() + 60 * 60 * 1000).toISOString() });
  expectRefusal(
    () => validateReportAndPermit(makeReport(), permit, { repo: REPO, pr: PR }),
    /permit TTL is not positive/,
  );
});

test("rejects a stale report head against the current PR head", () => {
  const pull = makePull({ head: { sha: OTHER_TREE, repo: { full_name: REPO } } });
  expectRefusal(
    () => validatePullState({ report: makeReport(), permit: makePermit(), pull, repo: REPO, mainSha: BASE }),
    /report head does not match current PR head/,
  );
});

test("rejects a stale base when main moved", () => {
  expectRefusal(
    () =>
      validatePullState({
        report: makeReport(),
        permit: makePermit(),
        pull: makePull(),
        repo: REPO,
        mainSha: OTHER_TREE,
      }),
    /base moved; re-run verdict/,
  );
});

test("rejects a head tree mismatch before merge", () => {
  expectRefusal(
    () => validateHeadTree(makePermit({ head_tree_sha: OTHER_TREE }), HEAD_TREE),
    /permit head tree mismatch/,
  );
});

test("rejects a candidate tree mismatch before merge", () => {
  expectRefusal(
    () => validateCandidateTree(makePermit({ result_tree_sha: OTHER_TREE }), RESULT_TREE),
    /candidate tree mismatch/,
  );
});

test("pre-merge gate passes only when every tree matches", () => {
  const result = validatePreMerge({
    report: makeReport(),
    permit: makePermit({ result_tree_sha: HEAD_TREE }),
    pull: makePull(),
    repo: REPO,
    mainSha: BASE,
    headCommitTreeSha: HEAD_TREE,
  });
  assert.equal(result.head, HEAD);
  assert.equal(result.candidateTreeSha, HEAD_TREE);

  expectRefusal(
    () =>
      validatePreMerge({
        report: makeReport(),
        permit: makePermit(),
        pull: makePull(),
        repo: REPO,
        mainSha: BASE,
        headCommitTreeSha: OTHER_TREE,
      }),
    /permit head tree mismatch/,
  );
});

test("rejects a landed tree mismatch after merge", () => {
  expectRefusal(
    () => validateLandedTree(makePermit(), OTHER_TREE),
    /landed tree mismatch/,
  );
});

test("rejects a permit head tree that does not match the report", () => {
  expectRefusal(
    () => validateReportAndPermit(makeReport(), makePermit({ head_tree_sha: OTHER_TREE }), { repo: REPO, pr: PR }),
    /permit head tree does not match report/,
  );
});

test("refuses direct merge when the merge queue strategy is required", () => {
  assert.throws(
    () => assertDirectMergeAllowed(MERGE_STRATEGY_MERGE_QUEUE),
    (error) => {
      assert.ok(error instanceof MergeRefusal);
      assert.equal(error.code, "merge-queue-required");
      assert.match(error.message, /refusing direct merge/);
      return true;
    },
  );
  assert.doesNotThrow(() => assertDirectMergeAllowed(MERGE_STRATEGY_DIRECT));
});

test("resolves merge strategy from flags and environment", () => {
  assert.equal(resolveStrategy({ args: [], env: {} }), MERGE_STRATEGY_DIRECT);
  assert.equal(resolveStrategy({ args: ["--require-merge-queue"], env: {} }), MERGE_STRATEGY_MERGE_QUEUE);
  assert.equal(resolveStrategy({ args: ["--strategy", "merge-queue"], env: {} }), MERGE_STRATEGY_MERGE_QUEUE);
  assert.equal(resolveStrategy({ args: [], env: { CH_MERGE_STRATEGY: "merge-queue" } }), MERGE_STRATEGY_MERGE_QUEUE);
});

test("conflicting or unsupported merge strategies fail closed", () => {
  expectRefusal(
    () => resolveStrategy({ args: ["--strategy", "merge-queue", "--strategy", "direct"], env: {} }),
    /conflicting merge strategies requested/,
  );
  expectRefusal(
    () => resolveStrategy({ args: ["--require-merge-queue", "--strategy", "direct"], env: {} }),
    /conflicting merge strategies requested/,
  );
  expectRefusal(
    () => resolveStrategy({ args: ["--strategy", "nope"], env: {} }),
    /unsupported merge strategy: nope/,
  );
  expectRefusal(
    () => resolveStrategy({ args: ["--strategy"], env: {} }),
    /--strategy requires a value/,
  );
});

test("parses required arguments and dry-run", () => {
  const options = parseArgs(
    ["--repo", REPO, "--pr", PR, "--report", "report.json", "--permit", "permit.json", "--dry-run"],
    {},
  );
  assert.equal(options.repo, REPO);
  assert.equal(options.pr, Number(PR));
  assert.equal(options.reportPath, "report.json");
  assert.equal(options.permitPath, "permit.json");
  assert.equal(options.dryRun, true);
  assert.equal(options.strategy, MERGE_STRATEGY_DIRECT);
});

test("missing required arguments fail closed", () => {
  expectRefusal(() => parseArgs([], {}), /--repo, --pr, --report, --permit are required/);
});

test("non-integer PR numbers fail closed", () => {
  expectRefusal(
    () => parseArgs(["--repo", REPO, "--pr", "abc", "--report", "report.json", "--permit", "permit.json"], {}),
    /--pr must be a positive integer/,
  );
  expectRefusal(
    () => parseArgs(["--repo", REPO, "--pr", "0", "--report", "report.json", "--permit", "permit.json"], {}),
    /--pr must be a positive integer/,
  );
});

test("CLI refuses a direct merge under --require-merge-queue", () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "merge-pr-refusal-"));
  try {
    const reportPath = path.join(directory, "report.json");
    const permitPath = path.join(directory, "permit.json");
    fs.writeFileSync(reportPath, JSON.stringify(makeReport()), "utf8");
    fs.writeFileSync(permitPath, JSON.stringify(makePermit()), "utf8");
    const script = fileURLToPath(new URL("../merge_pr.mjs", import.meta.url));
    const result = spawnSync(
      process.execPath,
      [
        script,
        "--repo",
        REPO,
        "--pr",
        PR,
        "--report",
        reportPath,
        "--permit",
        permitPath,
        "--require-merge-queue",
      ],
      { encoding: "utf8" },
    );
    assert.equal(result.status, 1);
    assert.match(result.stderr, /refusing direct merge/);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test("risk class is required, normalized, and preserved by validation", () => {
  assert.equal(resolveRiskClass(makePermit({ risk_class: "r0" })), "R0");
  assert.equal(resolveRiskClass(makePermit({ risk_class: "r1" })), "R1");
  expectRefusal(
    () => resolveRiskClass(makePermit({ risk_class: "" })),
    /permit risk_class is missing/,
  );
  expectRefusal(
    () => resolveRiskClass(makePermit({ risk_class: "R9" })),
    /permit risk_class is not recognized/,
  );
  const validated = validateReportAndPermit(
    makeReport(),
    makePermit({ risk_class: "R1" }),
    { repo: REPO, pr: PR },
  );
  assert.equal(validated.riskClass, "R1");
});

test("signed authorization refuses a missing permit signature bundle", () => {
  const { reportPath, permitPath } = writeMergeFixtures();
  expectRefusal(
    () =>
      verifySignedAuthorization({
        reportPath,
        permitPath,
        permitBundlePath: path.join(path.dirname(permitPath), "missing.bundle"),
        reportBundlePath: path.join(path.dirname(reportPath), "missing.bundle"),
      }),
    /permit signature bundle is missing/,
  );
});

test("R1 permits require a candidate tree check by default", () => {
  assert.equal(requiresCandidateTree("R1"), true);
  const permit = makePermit({ risk_class: "R1" });

  expectRefusal(
    () =>
      evaluateCandidateTree({
        permit,
        permitPath: "permit.json",
        baseSha: BASE,
        runCandidateCheck: () => null,
      }),
    /candidate tree check is missing/,
  );

  const result = evaluateCandidateTree({
    permit,
    permitPath: "permit.json",
    baseSha: BASE,
    runCandidateCheck: () => makeCandidateCheck(),
  });
  assert.equal(result.required, true);
  assert.equal(result.riskClass, "R1");
  assert.equal(result.predictedTreeSha, RESULT_TREE);
});

test("R0 permits keep direct merge without a candidate tree check", () => {
  assert.equal(requiresCandidateTree("R0"), false);
  let called = false;
  const result = evaluateCandidateTree({
    permit: makePermit(),
    permitPath: "permit.json",
    baseSha: BASE,
    runCandidateCheck: () => {
      called = true;
      throw new Error("R0 must not run a candidate tree check");
    },
  });
  assert.equal(result.required, false);
  assert.equal(result.predictedTreeSha, null);
  assert.equal(called, false);
});

test("a candidate tree mismatch is refused", () => {
  expectRefusal(
    () =>
      evaluateCandidateTree({
        permit: makePermit({ risk_class: "R1" }),
        permitPath: "permit.json",
        baseSha: BASE,
        runCandidateCheck: () =>
          makeCandidateCheck({ predicted_tree: OTHER_TREE }),
      }),
    /candidate tree mismatch/,
  );
  expectRefusal(
    () =>
      validateCandidateCheck({
        check: makeCandidateCheck({ authorized_tree: OTHER_TREE }),
        permit: makePermit({ risk_class: "R1" }),
        baseSha: BASE,
      }),
    /candidate tree mismatch/,
  );
});

test("a candidate check for a stale base or head is refused", () => {
  expectRefusal(
    () =>
      validateCandidateCheck({
        check: makeCandidateCheck({ base: OTHER_TREE }),
        permit: makePermit({ risk_class: "R1" }),
        baseSha: BASE,
      }),
    /candidate tree check base is stale/,
  );
  expectRefusal(
    () =>
      validateCandidateCheck({
        check: makeCandidateCheck({ head: OTHER_TREE }),
        permit: makePermit({ risk_class: "R1" }),
        baseSha: BASE,
      }),
    /candidate tree check head is stale/,
  );
});

test("a malformed candidate check is refused", () => {
  expectRefusal(
    () =>
      validateCandidateCheck({
        check: { ok: true },
        permit: makePermit({ risk_class: "R1" }),
        baseSha: BASE,
      }),
    /candidate tree must be a 40-character hexadecimal SHA/,
  );
  expectRefusal(
    () =>
      validateCandidateCheck({
        check: "not-an-object",
        permit: makePermit({ risk_class: "R1" }),
        baseSha: BASE,
      }),
    /candidate tree check is malformed/,
  );
});

test("CLI R1 dry-run accepts a matching candidate tree check", () => {
  const { directory, reportPath, permitPath } = writeMergeFixtures({ risk_class: "R1" });
  try {
    const checkPath = path.join(directory, "candidate.json");
    fs.writeFileSync(checkPath, JSON.stringify(makeCandidateCheck()), "utf8");
    const script = fileURLToPath(new URL("../merge_pr.mjs", import.meta.url));
    const result = spawnSync(
      process.execPath,
      [script, "--repo", REPO, "--pr", PR, "--report", reportPath, "--permit", permitPath, "--candidate-check", checkPath, "--dry-run"],
      { encoding: "utf8" },
    );
    assert.equal(result.status, 0, result.stderr);
    const payload = JSON.parse(result.stdout);
    assert.equal(payload.requires_candidate_tree, true);
    assert.equal(payload.risk_class, "R1");
    assert.equal(payload.candidate_tree_sha, RESULT_TREE);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test("CLI R1 refuses by default when the candidate check cannot run", () => {
  const { directory, reportPath, permitPath } = writeMergeFixtures({ risk_class: "R1" });
  try {
    const script = fileURLToPath(new URL("../merge_pr.mjs", import.meta.url));
    const result = spawnSync(
      process.execPath,
      [script, "--repo", REPO, "--pr", PR, "--report", reportPath, "--permit", permitPath, "--dry-run"],
      {
        encoding: "utf8",
        env: { ...process.env, CH_PYTHON: path.join(directory, "missing-python") },
      },
    );
    assert.equal(result.status, 1);
    assert.match(result.stderr, /candidate tree check could not run/);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test("CLI R1 refuses a candidate check for another tree", () => {
  const { directory, reportPath, permitPath } = writeMergeFixtures({ risk_class: "R1" });
  try {
    const checkPath = path.join(directory, "candidate.json");
    fs.writeFileSync(
      checkPath,
      JSON.stringify(makeCandidateCheck({ predicted_tree: OTHER_TREE })),
      "utf8",
    );
    const script = fileURLToPath(new URL("../merge_pr.mjs", import.meta.url));
    const result = spawnSync(
      process.execPath,
      [script, "--repo", REPO, "--pr", PR, "--report", reportPath, "--permit", permitPath, "--candidate-check", checkPath, "--dry-run"],
      { encoding: "utf8" },
    );
    assert.equal(result.status, 1);
    assert.match(result.stderr, /candidate tree mismatch/);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test("CLI R0 dry-run stays compatible without a candidate tree check", () => {
  const { directory, reportPath, permitPath } = writeMergeFixtures();
  try {
    const script = fileURLToPath(new URL("../merge_pr.mjs", import.meta.url));
    const result = spawnSync(
      process.execPath,
      [script, "--repo", REPO, "--pr", PR, "--report", reportPath, "--permit", permitPath, "--dry-run"],
      {
        encoding: "utf8",
        env: { ...process.env, CH_PYTHON: path.join(directory, "missing-python") },
      },
    );
    assert.equal(result.status, 0, result.stderr);
    const payload = JSON.parse(result.stdout);
    assert.equal(payload.requires_candidate_tree, false);
    assert.equal(payload.risk_class, "R0");
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test("ledger events sign canonically with Ed25519", () => {
  const { privateKey, publicKey } = crypto.generateKeyPairSync("ed25519");
  const event = {
    schema: "change-harness/ledger-event/v0.1",
    seq: 1,
    prev: "sha256:" + "0".repeat(64),
    type: "CONSUMED",
    permit_id: "permit-1",
    at: "2026-12-11T00:00:00Z",
  };
  const signed = signLedgerEvent(event, privateKey, "ledger-1");
  assert.deepEqual(Object.keys(signed.signature).sort(), ["alg", "key_id", "sig"]);
  assert.equal(signed.signature.alg, "ed25519");
  assert.equal(signed.signature.key_id, "ledger-1");
  const verify = (value) => crypto.verify(
    null,
    Buffer.from(canonicalLedgerEvent(value), "utf8"),
    publicKey,
    Buffer.from(value.signature.sig, "base64"),
  );
  assert.equal(verify(signed), true);
  assert.equal(verify({ ...signed, seq: 2 }), false);
});

test("permit digest matches the cross-language receipt fixture", () => {
  const fixturePath = new URL(
    "../../../tests/fixtures/ledger-receipt-binding.json",
    import.meta.url,
  );
  const fixture = JSON.parse(fs.readFileSync(fixturePath, "utf8"));
  assert.equal(
    canonicalDocumentDigest(fixture.permit),
    fixture.receipt.permit_digest,
  );
  assert.notEqual(
    canonicalDocumentDigest({ ...fixture.permit, head_sha: "0".repeat(40) }),
    canonicalDocumentDigest(fixture.permit),
  );
});

test("verdict selection binds a non-zero permit check_run_id", () => {
  const run = {
    id: 9001,
    name: "change-harness/verdict",
    app: { id: 4242 },
    conclusion: "success",
    external_id: "chv1:test",
  };
  assert.equal(
    selectVerdictCheck({
      checkRuns: [run],
      expectedAppId: 4242,
      externalId: "chv1:test",
      permitCheckRunId: 9001,
    }),
    run,
  );
  assert.equal(
    selectVerdictCheck({
      checkRuns: [run],
      expectedAppId: 4242,
      externalId: "chv1:test",
      permitCheckRunId: 0,
    }),
    run,
  );
  expectRefusal(
    () =>
      selectVerdictCheck({
        checkRuns: [run],
        expectedAppId: 4242,
        externalId: "chv1:test",
        permitCheckRunId: 9002,
      }),
    /permit check_run_id does not match the published verdict/,
  );
});

test("verdict selection requires the App-owned check for the report", () => {
  const base = {
    id: 9001,
    name: "change-harness/verdict",
    app: { id: 4242 },
    conclusion: "success",
    external_id: "chv1:test",
  };
  const cases = [
    { ...base, app: { id: 1 } },
    { ...base, conclusion: "failure" },
    { ...base, external_id: "chv1:other" },
    { ...base, name: "other/check" },
  ];
  for (const run of cases) {
    expectRefusal(
      () =>
        selectVerdictCheck({
          checkRuns: [run],
          expectedAppId: 4242,
          externalId: "chv1:test",
        }),
      /no successful App-owned verdict/,
    );
  }
});

test("verdict selection rejects a check run with no App identity", () => {
  const run = {
    id: 9001,
    name: "change-harness/verdict",
    conclusion: "success",
    external_id: "chv1:test",
  };
  expectRefusal(
    () =>
      selectVerdictCheck({
        checkRuns: [run],
        expectedAppId: 4242,
        externalId: "chv1:test",
      }),
    /no adjudicator App identity/,
  );
});

test("verdict selection rejects a context-only check and a wrong installation", () => {
  const contextOnly = {
    id: 9001,
    name: "change-harness/verdict",
    app: { id: 4242 },
    conclusion: "success",
  };
  expectRefusal(
    () =>
      selectVerdictCheck({
        checkRuns: [contextOnly],
        expectedAppId: 4242,
        externalId: "chv1:test",
      }),
    /external_id does not bind the signed/,
  );
  const wrongInstallation = {
    id: 9001,
    name: "change-harness/verdict",
    app: { id: 4242, installation_id: 100 },
    conclusion: "success",
    external_id: "chv1:test",
  };
  expectRefusal(
    () =>
      selectVerdictCheck({
        checkRuns: [wrongInstallation],
        expectedAppId: 4242,
        expectedInstallationId: 99,
        externalId: "chv1:test",
      }),
    /different adjudicator installation/,
  );
});

test("verdict selection binds repo, head, report digest, and decision", () => {
  const output = {
    report_digest: "sha256:" + "3".repeat(64),
    repo: REPO,
    head_sha: HEAD,
    decision: "PASS",
    app_id: APP_ID,
    installation_id: INSTALLATION_ID,
    authorizes_merge: false,
  };
  const run = {
    id: 9001,
    name: "change-harness/verdict",
    app: { id: APP_ID },
    head_sha: HEAD,
    repository: { full_name: REPO },
    conclusion: "success",
    external_id: "chv1:test",
    output: { text: JSON.stringify(output) },
  };
  assert.equal(
    selectVerdictCheck({
      checkRuns: [run],
      expectedAppId: APP_ID,
      expectedInstallationId: INSTALLATION_ID,
      externalId: "chv1:test",
      expectedHead: HEAD,
      expectedRepo: REPO,
      expectedReportDigest: output.report_digest,
      expectedDecision: "PASS",
    }),
    run,
  );
  for (const changed of [
    { ...run, repository: { full_name: "other/repo" } },
    { ...run, head_sha: OTHER_TREE },
    {
      ...run,
      output: {
        text: JSON.stringify({ ...output, authorizes_merge: true }),
      },
    },
    {
      ...run,
      output: {
        text: JSON.stringify({ ...output, decision: "FAIL" }),
      },
    },
  ]) {
    expectRefusal(
      () =>
        selectVerdictCheck({
          checkRuns: [changed],
          expectedAppId: APP_ID,
          expectedInstallationId: INSTALLATION_ID,
          externalId: "chv1:test",
          expectedHead: HEAD,
          expectedRepo: REPO,
          expectedReportDigest: output.report_digest,
          expectedDecision: "PASS",
        }),
      /no successful App-owned verdict/,
    );
  }
});

test("cross-language ledger signature fixture verifies", () => {
  const vectorPath = new URL(
    "../../../tests/fixtures/ledger-event-signature.json",
    import.meta.url,
  );
  const vector = JSON.parse(fs.readFileSync(vectorPath, "utf8"));
  const signed = { ...vector.event, signature: vector.signature };
  const publicKey = crypto.createPublicKey({
    key: {
      kty: "OKP",
      crv: "Ed25519",
      x: Buffer.from(vector.public_key_b64, "base64").toString("base64url"),
    },
    format: "jwk",
  });
  assert.equal(
    crypto.verify(
      null,
      Buffer.from(canonicalLedgerEvent(signed), "utf8"),
      publicKey,
      Buffer.from(signed.signature.sig, "base64"),
    ),
    true,
  );
  assert.equal(
    crypto.verify(
      null,
      Buffer.from(canonicalLedgerEvent({ ...signed, event: "tampered" }), "utf8"),
      publicKey,
      Buffer.from(signed.signature.sig, "base64"),
    ),
    false,
  );
});
