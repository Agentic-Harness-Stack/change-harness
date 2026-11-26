import test from "node:test";
import assert from "node:assert/strict";

import { assertClaimBindings } from "../verify_oidc.mjs";

const CONSUMER = "Agentic-Harness-Stack/Zeren";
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
