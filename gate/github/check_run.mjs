import crypto from "node:crypto";
import fs from "node:fs";

const args = process.argv.slice(2);
const reportPath = args.includes("--report") ? args[args.indexOf("--report") + 1] : null;
const dryRun = args.includes("--dry-run");
const checkName = "change-harness/verdict";

function fail(message, code = 2) {
  console.error(message);
  process.exit(code);
}

function deriveConclusion(report) {
  if (report?.verification?.errors?.length) return "failure";
  if (report?.verdict === "FAIL") return "failure";
  if (report?.verdict === "INCOMPLETE") return "action_required";
  if (report?.verdict !== "PASS") return "failure";
  if (report?.verification?.signatures_verified !== true) return "action_required";
  if (report?.consumption?.consumed !== true) return "action_required";
  return "success";
}

if (!reportPath) fail("--report PATH is required");
const report = JSON.parse(fs.readFileSync(reportPath, "utf8"));
if (report.schema !== "change-harness/verify-report/v0.1") fail("unexpected report schema");
if (report.authorizes_merge !== false) fail("report must not authorize merge");
if (!report.external_id) fail("report has no external_id");
if (!report.report_digest) fail("report has no report_digest");
const inputs = report.inputs || {};
if (!inputs.repo || !inputs.head_sha) fail("report has no repo/head binding");

const expectedAppId = Number(process.env.GH_APP_ID || 0);
const expectedInstallationId = Number(process.env.GH_INSTALLATION_ID || 0);
if (expectedAppId > 0 || expectedInstallationId > 0) {
  if (
    !Number.isSafeInteger(expectedAppId) ||
    expectedAppId <= 0 ||
    inputs.app_id !== expectedAppId
  ) {
    fail("report is not bound to the configured adjudicator App installation");
  }
  if (
    expectedInstallationId > 0 &&
    (!Number.isSafeInteger(expectedInstallationId) ||
      inputs.installation_id !== expectedInstallationId)
  ) {
    fail("report is not bound to the configured adjudicator installation id");
  }
}

const conclusion = deriveConclusion(report);
if (report.conclusion !== conclusion) fail(`report conclusion mismatch: ${report.conclusion} != ${conclusion}`);

const repo = inputs.repo;
const headSha = inputs.head_sha;
if (process.env.GH_REPO && process.env.GH_REPO !== repo) fail("GH_REPO does not match report");
if (process.env.GH_HEAD_SHA && process.env.GH_HEAD_SHA !== headSha) fail("GH_HEAD_SHA does not match report");

// A non-success conclusion must say why in the check output itself. Reading it
// otherwise means downloading the artifact, so every failure gets explained here.
// Two independent caps: count, and a character budget for the whole payload.
// Count alone is not a bound - 20 errors of 4k each overflow the API and the
// check then cannot be posted at all, which is worse than a terser reason.
const REASON_LIMIT = 20;
const REASON_CHARS = 4000;
const CHECK_TEXT_LIMIT = 65535;

function clip(value) {
  // `report` arrives via JSON.parse, so only strings can survive here: an Error
  // would already be `{}`, and null or a number carries no diagnosis. Anything
  // that is not a string contributes nothing rather than rendering as "null".
  const text = typeof value === "string" ? value : "";
  // A newline would break the one-line summary; a huge stderr would ride through
  // whole and blow the check text limit.
  return text.replace(/\s+/g, " ").trim();
}

function boundedReasons(errors) {
  // Only non-blank entries become reasons: a null or a number would otherwise
  // render as "null" and push the real message out of the one-line summary.
  const out = [];
  let used = 0;
  for (const raw of errors) {
    if (out.length >= REASON_LIMIT) break;
    const text = clip(raw);
    if (!text) continue;
    const room = REASON_CHARS - used;
    if (room <= 0) break;
    out.push(text.length > room ? `${text.slice(0, room - 1)}\u2026` : text);
    used += Math.min(text.length, room) + 1;
  }
  return out;
}

function failureReasons(report, conclusion) {
  if (conclusion === "success") return [];
  const errors = report.verification?.errors;
  if (Array.isArray(errors)) {
    const reasons = boundedReasons(errors);
    // A list of blanks carries no information, so it falls through to the
    // verdict rather than claiming there was a reason and then naming nothing.
    if (reasons.length) return reasons;
  }
  if (report.verdict === "FAIL") return ["report verdict is FAIL"];
  if (report.verdict === "INCOMPLETE") return ["report verdict is INCOMPLETE"];
  if (report.verdict !== "PASS") return [`report verdict is ${String(report.verdict)}`];
  if (report.verification?.signatures_verified !== true) return ["report signatures were not verified"];
  if (report.consumption?.consumed !== true) return ["report was not consumed"];
  return ["report did not satisfy the success conditions"];
}

const scope = report.verification?.scope || "structural-only";
const title = scope === "policy-only" ? "Change Harness policy verdict" : "Change Harness structural verification";
// One source of truth. Count of usable errors minus count of reported reasons is
// what was held back; when the list held only blanks, nothing was reported from
// it and there is nothing to count.
const errorList = Array.isArray(report.verification?.errors) ? report.verification.errors : [];
const usableErrors = errorList.filter((item) => clip(item)).length;
const reasons = failureReasons(report, conclusion);
const hiddenCount = usableErrors > reasons.length ? usableErrors - reasons.length : 0;
const named = (reasons[0] || "").trim();
const summary = named
  ? `${scope} verification: ${conclusion}. ${named}${hiddenCount ? ` (+${hiddenCount} more)` : ""}`
  : `${scope} verification. Not a merge decision.`;
const body = {
  name: checkName,
  head_sha: headSha,
  status: "completed",
  conclusion,
  external_id: report.external_id,
  output: {
    title,
    summary,
    text: JSON.stringify({
      report_digest: report.report_digest,
      repo,
      base_sha: inputs.base_sha ?? null,
      head_sha: headSha,
      head_tree_sha: inputs.head_tree_sha ?? null,
      result_tree_sha: inputs.result_tree_sha ?? null,
      decision: report.verdict,
      verdict: report.verdict,
      app_id: inputs.app_id ?? null,
      installation_id: inputs.installation_id ?? null,
      authorizes_merge: false,
      reasons,
    }),
  },
};

// Last line of defence: the API rejects the whole check above 65535 characters,
// so an oversized payload would turn a diagnosable failure into a missing check.
if (body.output.text.length > CHECK_TEXT_LIMIT) {
  body.output.text = JSON.stringify({
    report_digest: report.report_digest,
    repo,
    base_sha: inputs.base_sha ?? null,
    head_sha: headSha,
    head_tree_sha: inputs.head_tree_sha ?? null,
    result_tree_sha: inputs.result_tree_sha ?? null,
    decision: report.verdict,
    verdict: report.verdict,
    app_id: inputs.app_id ?? null,
    installation_id: inputs.installation_id ?? null,
    authorizes_merge: false,
    reasons: ["reasons omitted: report grew past the check text limit"],
  });
}

if (dryRun) {
  console.log(JSON.stringify({ method: "POST", path: `/repos/${repo}/check-runs`, body }, null, 2));
  process.exit(0);
}

const appId = Number(process.env.GH_APP_ID);
const installationId = Number(process.env.GH_INSTALLATION_ID);
const keyPath = process.env.GH_APP_KEY;
if (!appId || !installationId || !keyPath) fail("GH_APP_ID, GH_INSTALLATION_ID, GH_APP_KEY are required");
if (!fs.existsSync(keyPath)) fail("GH_APP_KEY path does not exist");

const apiBase = process.env.GH_API_URL || "https://api.github.com";
const apiHeaders = {
  Accept: "application/vnd.github+json",
  "X-GitHub-Api-Version": "2022-11-28",
};

const privateKey = fs.readFileSync(keyPath, "utf8");
const base64url = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");
const now = Math.floor(Date.now() / 1000);
const header = base64url({ alg: "RS256", typ: "JWT" });
const payload = base64url({ iat: now - 60, exp: now + 540, iss: appId });
const signature = crypto.sign("RSA-SHA256", Buffer.from(`${header}.${payload}`), privateKey).toString("base64url");
const jwt = `${header}.${payload}.${signature}`;

const tokenResponse = await fetch(`${apiBase}/app/installations/${installationId}/access_tokens`, {
  method: "POST",
  headers: { ...apiHeaders, Authorization: `Bearer ${jwt}` },
});
if (!tokenResponse.ok) fail(`token request failed: ${tokenResponse.status}`, 3);
const { token } = await tokenResponse.json();

const authHeaders = { ...apiHeaders, Authorization: `Bearer ${token}` };
const listUrl = `${apiBase}/repos/${repo}/commits/${headSha}/check-runs?check_name=${encodeURIComponent(checkName)}&filter=all&per_page=100`;
const listResponse = await fetch(listUrl, { headers: authHeaders });
if (!listResponse.ok) fail(`check-run list failed: ${listResponse.status}`, 4);
const list = await listResponse.json();
const matching = (list.check_runs || []).filter(
  (run) => run.name === checkName && run.app?.id === appId && run.head_sha === headSha,
);
if (matching.length > 1) fail("multiple matching check-runs; refusing to create another", 5);

let method = "POST";
let requestPath = `/repos/${repo}/check-runs`;
let response;
if (matching.length === 1) {
  method = "PATCH";
  requestPath = `/repos/${repo}/check-runs/${matching[0].id}`;
  const existing = matching[0];
  const sameReport = (existing.output?.text || "").includes(report.report_digest);
  if (existing.conclusion === conclusion && sameReport) {
    console.log(JSON.stringify({ ok: true, state: "NOOP", id: existing.id, conclusion }, null, 2));
    process.exit(0);
  }
  // A re-run must not be able to turn a red verdict green. Without this, any
  // retry that happens to produce a passing report would flip the check on the
  // same head, and the head that was once rejected would read as approved --
  // the failure would survive only in the run history nobody reads.
  //
  // The legitimate transition is the other way: a later run that finds a real
  // problem may downgrade success -> failure. Equality is already handled by
  // the NOOP branch above, so anything reaching here is a change of verdict.
  if (existing.conclusion !== "success" && existing.conclusion !== null && conclusion === "success") {
    fail(
      "refusing to overwrite a non-success verdict with success on the same head "
        + `(existing=${existing.conclusion}); a failed verdict stands until a new commit`,
      6,
    );
  }
}
const requestBody = { ...body };
if (method === "PATCH") delete requestBody.head_sha;
response = await fetch(`${apiBase}${requestPath}`, {
  method,
  headers: { ...authHeaders, "Content-Type": "application/json" },
  body: JSON.stringify(requestBody),
});
if (!response.ok) fail(`check-run ${method} failed: ${response.status}`, 4);
const check = await response.json();
if (check.app?.id !== appId || check.name !== checkName || check.head_sha !== headSha || check.conclusion !== conclusion) {
  fail("published check-run does not match the requested identity/bindings", 4);
}
console.log(JSON.stringify({ ok: true, state: method === "PATCH" ? "UPDATED" : "CREATED", id: check.id, conclusion, app: check.app.slug }, null, 2));
