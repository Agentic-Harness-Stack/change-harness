import crypto from "node:crypto";
import fs from "node:fs";

const args = process.argv.slice(2);
const value = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : null);
const tokenPath = value("--token");
const repo = value("--repo");
const ref = value("--ref");
const runId = value("--run-id");
const workflow = value("--workflow");
if (!tokenPath || !repo || !ref || !runId || !workflow) {
  console.error("--token, --repo, --ref, --run-id, --workflow are required");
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
if (payload.repository !== repo || payload.ref !== ref || payload.event_name !== "workflow_run") {
  console.error("OIDC repository/ref mismatch");
  process.exit(1);
}
if (payload.run_id !== runId) {
  console.error("OIDC run mismatch");
  process.exit(1);
}
const expectedWorkflow = `${repo}/.github/workflows/${workflow}@${ref}`;
if (payload.workflow_ref !== expectedWorkflow) {
  console.error("OIDC workflow mismatch");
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
