import test from "node:test";
import assert from "node:assert/strict";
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
  parseArgs,
  resolveStrategy,
  validateCandidateTree,
  validateHeadTree,
  validateLandedTree,
  validatePreMerge,
  validatePullState,
  validateReportAndPermit,
} from "../../scripts/merge_pr.mjs";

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
    },
    ...overrides,
  };
}

function makePermit(overrides = {}) {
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
    expires_at: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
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
  assert.equal(options.pr, PR);
  assert.equal(options.reportPath, "report.json");
  assert.equal(options.permitPath, "permit.json");
  assert.equal(options.dryRun, true);
  assert.equal(options.strategy, MERGE_STRATEGY_DIRECT);
});

test("missing required arguments fail closed", () => {
  expectRefusal(() => parseArgs([], {}), /--repo, --pr, --report, --permit are required/);
});

test("CLI refuses a direct merge under --require-merge-queue", () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "merge-pr-refusal-"));
  try {
    const reportPath = path.join(directory, "report.json");
    const permitPath = path.join(directory, "permit.json");
    fs.writeFileSync(reportPath, JSON.stringify(makeReport()), "utf8");
    fs.writeFileSync(permitPath, JSON.stringify(makePermit()), "utf8");
    const script = fileURLToPath(new URL("../../scripts/merge_pr.mjs", import.meta.url));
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

