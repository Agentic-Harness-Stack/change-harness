import crypto from "node:crypto";
import fs from "node:fs";
import { pathToFileURL } from "node:url";

// Bind the privileged OIDC token to the exact execution context.
//
// Inside a reusable workflow, workflow_ref identifies the caller (the consumer's
// thin workflow_run caller), while job_workflow_ref/job_workflow_sha identify the
// reusable workflow. Pin both ends so the privileged run is bound to the exact
// consumer caller and to the audited change-harness reusable commit.
export function assertClaimBindings(payload, expected) {
  const { repo, ref, runId, callerWorkflow, reusableRepo, reusableWorkflow, reusableSha } = expected;
  if (payload.repository !== repo || payload.ref !== ref || payload.event_name !== "workflow_run") {
    throw new Error("OIDC repository/ref/event mismatch");
  }
  if (payload.run_id !== runId) {
    throw new Error("OIDC run mismatch");
  }
  if (payload.workflow_ref !== `${repo}/.github/workflows/${callerWorkflow}@${ref}`) {
    throw new Error("OIDC caller workflow_ref mismatch");
  }
  if (payload.job_workflow_sha !== reusableSha) {
    throw new Error("OIDC reusable job_workflow_sha mismatch");
  }
  const jobRef = payload.job_workflow_ref;
  const at = typeof jobRef === "string" ? jobRef.lastIndexOf("@") : -1;
  if (at < 0) {
    throw new Error("OIDC reusable job_workflow_ref malformed");
  }
  if (jobRef.slice(0, at) !== `${reusableRepo}/.github/workflows/${reusableWorkflow}`) {
    throw new Error("OIDC reusable job_workflow_ref prefix mismatch");
  }
  if (jobRef.slice(at + 1) !== reusableSha) {
    throw new Error("OIDC reusable job_workflow_ref sha mismatch");
  }
}

async function runCli() {
  const args = process.argv.slice(2);
  const value = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : null);
  const tokenPath = value("--token");
  const repo = value("--repo");
  const ref = value("--ref");
  const runId = value("--run-id");
  const callerWorkflow = value("--caller-workflow");
  const reusableRepo = value("--reusable-repo");
  const reusableWorkflow = value("--reusable-workflow");
  const reusableSha = value("--reusable-sha");
  const expected = { repo, ref, runId, callerWorkflow, reusableRepo, reusableWorkflow, reusableSha };
  if (!tokenPath || Object.values(expected).some((v) => !v)) {
    console.error("--token, --repo, --ref, --run-id, --caller-workflow, --reusable-repo, --reusable-workflow, --reusable-sha are required");
    process.exit(2);
  }
  const token = fs.readFileSync(tokenPath, "utf8").trim();
  const parts = token.split(".");
  if (parts.length !== 3) {
    console.error("invalid JWT");
    process.exit(1);
  }
  const header = JSON.parse(Buffer.from(parts[0], "base64url").toString("utf8"));
  const payload = JSON.parse(Buffer.from(parts[1], "base64url").toString("utf8"));
  if (header.alg !== "RS256") {
    console.error("unexpected JWT alg");
    process.exit(1);
  }
  if (payload.iss !== "https://token.actions.githubusercontent.com") {
    console.error("unexpected issuer");
    process.exit(1);
  }
  const audience = Array.isArray(payload.aud) ? payload.aud : [payload.aud];
  if (!audience.includes("change-harness")) {
    console.error("unexpected audience");
    process.exit(1);
  }
  try {
    assertClaimBindings(payload, expected);
  } catch (error) {
    console.error(error.message);
    process.exit(1);
  }
  const now = Math.floor(Date.now() / 1000);
  if (!Number.isFinite(payload.exp) || payload.exp <= now) {
    console.error("OIDC token expired");
    process.exit(1);
  }
  if (Number.isFinite(payload.nbf) && payload.nbf > now + 60) {
    console.error("OIDC token not yet valid");
    process.exit(1);
  }
  const jwksResponse = await fetch(`${payload.iss}/.well-known/jwks`);
  if (!jwksResponse.ok) {
    console.error("JWKS fetch failed", jwksResponse.status);
    process.exit(1);
  }
  const jwks = await jwksResponse.json();
  const jwk = (jwks.keys || []).find((key) => key.kid === header.kid);
  if (!jwk) {
    console.error("unknown JWKS kid");
    process.exit(1);
  }
  const publicKey = crypto.createPublicKey({ key: jwk, format: "jwk" });
  const valid = crypto.verify("RSA-SHA256", Buffer.from(`${parts[0]}.${parts[1]}`), publicKey, Buffer.from(parts[2], "base64url"));
  if (!valid) {
    console.error("invalid JWT signature");
    process.exit(1);
  }
  console.log(JSON.stringify({ ...payload, verified: true }, null, 2));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  await runCli();
}
