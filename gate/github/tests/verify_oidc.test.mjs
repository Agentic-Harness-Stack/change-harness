import test from "node:test";
import assert from "node:assert/strict";

import { assertClaimBindings } from "../verify_oidc.mjs";

const CONSUMER = "Agentic-Harness-Stack/LegacyPilot";
const MECHANISM = "Agentic-Harness-Stack/change-harness";
const SHA = "a".repeat(40);

const expected = {
  repo: CONSUMER,
  ref: "refs/heads/main",
  runId: "45805646484",
  callerWorkflow: "change-harness-verdict.yml",
  reusableRepo: MECHANISM,
  reusableWorkflow: "change-harness-enforce.yml",
  reusableSha: SHA,
};

function validClaims() {
  return {
    repository: CONSUMER,
    ref: "refs/heads/main",
    event_name: "workflow_run",
    run_id: "45805646484",
    workflow_ref: `${CONSUMER}/.github/workflows/change-harness-verdict.yml@refs/heads/main`,
    job_workflow_ref: `${MECHANISM}/.github/workflows/change-harness-enforce.yml@${SHA}`,
    job_workflow_sha: SHA,
  };
}

test("valid caller and reusable bindings pass", () => {
  assert.doesNotThrow(() => assertClaimBindings(validClaims(), expected));
});

test("wrong repository is rejected", () => {
  const claims = validClaims();
  claims.repository = "Agentic-Harness-Stack/other";
  assert.throws(() => assertClaimBindings(claims, expected), /repository\/ref\/event/);
});

test("wrong ref is rejected", () => {
  const claims = validClaims();
  claims.ref = "refs/heads/other";
  assert.throws(() => assertClaimBindings(claims, expected), /repository\/ref\/event/);
});

test("wrong event is rejected", () => {
  const claims = validClaims();
  claims.event_name = "pull_request";
  assert.throws(() => assertClaimBindings(claims, expected), /repository\/ref\/event/);
});

test("wrong run id is rejected", () => {
  const claims = validClaims();
  claims.run_id = "999";
  assert.throws(() => assertClaimBindings(claims, expected), /run mismatch/);
});

test("caller workflow_ref pointing at the reusable file is rejected", () => {
  const claims = validClaims();
  claims.workflow_ref = `${CONSUMER}/.github/workflows/change-harness-enforce.yml@refs/heads/main`;
  assert.throws(() => assertClaimBindings(claims, expected), /caller workflow_ref/);
});

test("caller workflow_ref on the wrong ref is rejected", () => {
  const claims = validClaims();
  claims.workflow_ref = `${CONSUMER}/.github/workflows/change-harness-verdict.yml@refs/pull/1/merge`;
  assert.throws(() => assertClaimBindings(claims, expected), /caller workflow_ref/);
});

test("job_workflow_sha mismatch is rejected", () => {
  const claims = validClaims();
  claims.job_workflow_sha = "b".repeat(40);
  assert.throws(() => assertClaimBindings(claims, expected), /job_workflow_sha/);
});

test("job_workflow_ref from another reusable repo is rejected", () => {
  const claims = validClaims();
  claims.job_workflow_ref = `Agentic-Harness-Stack/fork/.github/workflows/change-harness-enforce.yml@${SHA}`;
  assert.throws(() => assertClaimBindings(claims, expected), /job_workflow_ref prefix/);
});

test("job_workflow_ref with a different workflow file is rejected", () => {
  const claims = validClaims();
  claims.job_workflow_ref = `${MECHANISM}/.github/workflows/verdict.yml@${SHA}`;
  assert.throws(() => assertClaimBindings(claims, expected), /job_workflow_ref prefix/);
});

test("job_workflow_ref trailing sha mismatch is rejected", () => {
  const claims = validClaims();
  claims.job_workflow_ref = `${MECHANISM}/.github/workflows/change-harness-enforce.yml@${"b".repeat(40)}`;
  assert.throws(() => assertClaimBindings(claims, expected), /job_workflow_ref sha/);
});

test("malformed job_workflow_ref without @ is rejected", () => {
  const claims = validClaims();
  claims.job_workflow_ref = `${MECHANISM}/.github/workflows/change-harness-enforce.yml`;
  assert.throws(() => assertClaimBindings(claims, expected), /malformed/);
});

test("non-string job_workflow_ref is rejected", () => {
  const claims = validClaims();
  claims.job_workflow_ref = null;
  assert.throws(() => assertClaimBindings(claims, expected), /malformed/);
});

// --- Self-run (directly-triggered, non-reusable) workflow -------------------
//
// This repository's own verdict.yml is `on: workflow_run`, not `workflow_call`.
// Its token has no reusable identity: workflow_ref and job_workflow_ref are the
// same ref path and neither carries a commit sha.

const SELF = "Agentic-Harness-Stack/change-harness";

const selfExpected = {
  repo: SELF,
  ref: "refs/heads/main",
  runId: "45870295214",
  callerWorkflow: "verdict.yml",
  mode: "self-run",
};

function selfClaims() {
  return {
    repository: SELF,
    ref: "refs/heads/main",
    event_name: "workflow_run",
    run_id: "45870295214",
    workflow_ref: `${SELF}/.github/workflows/verdict.yml@refs/heads/main`,
    job_workflow_ref: `${SELF}/.github/workflows/verdict.yml@refs/heads/main`,
  };
}

test("self-run bindings pass without a reusable sha", () => {
  assert.doesNotThrow(() => assertClaimBindings(selfClaims(), selfExpected));
});

test("self-run accepts an explicit null job_workflow_sha", () => {
  const claims = selfClaims();
  claims.job_workflow_sha = null;
  assert.doesNotThrow(() => assertClaimBindings(claims, selfExpected));
});

test("self-run rejects a reusable-style job_workflow_ref with a sha suffix", () => {
  const claims = selfClaims();
  claims.job_workflow_ref = `${SELF}/.github/workflows/verdict.yml@${SHA}`;
  assert.throws(() => assertClaimBindings(claims, selfExpected), /self-run job_workflow_ref/);
});

test("self-run rejects a different workflow file in job_workflow_ref", () => {
  const claims = selfClaims();
  claims.job_workflow_ref = `${SELF}/.github/workflows/change-harness-enforce.yml@refs/heads/main`;
  assert.throws(() => assertClaimBindings(claims, selfExpected), /self-run job_workflow_ref/);
});

test("self-run accepts job_workflow_sha naming the audited run's workflow commit", () => {
  // GitHub emits job_workflow_sha on workflow_run-triggered runs even though
  // they have no reusable workflow. It is the audited run's commit, not a
  // reusable identity of this job, so it must not be refused.
  const claims = selfClaims();
  claims.job_workflow_sha = SHA;
  assert.doesNotThrow(() => assertClaimBindings(claims, selfExpected));
});

test("self-run rejects a malformed job_workflow_sha claim", () => {
  const claims = selfClaims();
  claims.job_workflow_sha = "not-a-sha";
  assert.throws(() => assertClaimBindings(claims, selfExpected), /job_workflow_sha malformed/);
});

test("self-run still rejects the reusable shape even with a valid sha claim", () => {
  const claims = selfClaims();
  claims.job_workflow_sha = SHA;
  claims.job_workflow_ref = `${SELF}/.github/workflows/verdict.yml@${SHA}`;
  assert.throws(() => assertClaimBindings(claims, selfExpected), /self-run job_workflow_ref/);
});

test("self-run rejects a caller workflow_ref on a non-main ref", () => {
  const claims = selfClaims();
  claims.workflow_ref = `${SELF}/.github/workflows/verdict.yml@refs/pull/1/merge`;
  assert.throws(() => assertClaimBindings(claims, selfExpected), /caller workflow_ref/);
});

test("self-run rejects a mismatched run id", () => {
  const claims = selfClaims();
  claims.run_id = "999";
  assert.throws(() => assertClaimBindings(claims, selfExpected), /run mismatch/);
});

test("self-run never falls back to the reusable path", () => {
  // A token that would satisfy the reusable checks must still be refused in
  // self-run mode: the two identities are not interchangeable.
  const claims = validClaims();
  claims.run_id = selfExpected.runId;
  claims.repository = SELF;
  claims.workflow_ref = `${SELF}/.github/workflows/verdict.yml@refs/heads/main`;
  assert.throws(() => assertClaimBindings(claims, selfExpected), /self-run/);
});

test("unknown verification mode is rejected", () => {
  assert.throws(
    () => assertClaimBindings(selfClaims(), { ...selfExpected, mode: "anything" }),
    /mode unknown/,
  );
});

test("reusable mode stays strict when no mode is passed", () => {
  // The default is reusable; a self-run shaped token must not pass it.
  assert.throws(() => assertClaimBindings(selfClaims(), { ...selfExpected, mode: undefined }), /OIDC/);
});
