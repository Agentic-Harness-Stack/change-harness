import crypto from "node:crypto";
import fs from "node:fs";

const args = process.argv.slice(2);
const value = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : null);
const repo = value("--repo");
const pr = value("--pr");
const reportPath = value("--report");
const dryRun = args.includes("--dry-run");
const appId = Number(process.env.GH_MERGER_APP_ID);
const installationId = Number(process.env.GH_MERGER_INSTALLATION_ID);
const keyPath = process.env.GH_MERGER_APP_KEY;
const apiBase = process.env.GH_API_URL || "https://api.github.com";

function fail(message) {
  console.error(message);
  process.exit(1);
}

if (!repo || !pr || !reportPath) fail("--repo, --pr, --report are required");
const report = JSON.parse(fs.readFileSync(reportPath, "utf8"));
if (report.verdict !== "PASS") fail("verify report is not PASS");
if (report.conclusion !== "success") fail("verify report conclusion is not success");
if (report.verification?.signatures_verified !== true) fail("signatures are not verified");
if (report.consumption?.consumed !== true) fail("permit is not consumed");
if (report.authorizes_merge !== false) fail("report must not itself authorize merge");
const head = report.inputs?.head_sha;
if (!head) fail("report has no head_sha");

if (dryRun) {
  console.log(JSON.stringify({ ok: true, dry_run: true, repo, pr, head, verdict: report.verdict, consumed: true }, null, 2));
  process.exit(0);
}
if (!appId || !installationId || !keyPath) fail("merger app credentials are required");

const base64url = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");
const now = Math.floor(Date.now() / 1000);
const header = base64url({ alg: "RS256", typ: "JWT" });
const payload = base64url({ iat: now - 60, exp: now + 540, iss: appId });
const signature = crypto
  .sign("RSA-SHA256", Buffer.from(`${header}.${payload}`), fs.readFileSync(keyPath, "utf8"))
  .toString("base64url");
const jwt = `${header}.${payload}.${signature}`;
const apiHeaders = {
  Accept: "application/vnd.github+json",
  "X-GitHub-Api-Version": "2022-11-28",
};

const tokenResponse = await fetch(`${apiBase}/app/installations/${installationId}/access_tokens`, {
  method: "POST",
  headers: { ...apiHeaders, Authorization: `Bearer ${jwt}` },
});
if (!tokenResponse.ok) fail(`merger token failed: ${tokenResponse.status}`);
const { token } = await tokenResponse.json();
const headers = { ...apiHeaders, Authorization: `Bearer ${token}` };

const pullResponse = await fetch(`${apiBase}/repos/${repo}/pulls/${pr}`, { headers });
if (!pullResponse.ok) fail(`pull request fetch failed: ${pullResponse.status}`);
const pull = await pullResponse.json();
if (pull.head.sha !== head) fail("report head does not match current PR head");
if (pull.base.sha !== report.inputs?.base_sha) fail("report base does not match current PR base");
if (pull.base.ref !== "main") fail("PR base is not main");
if (pull.head.repo?.full_name !== repo) fail("fork PR cannot auto-merge");

const checksResponse = await fetch(
  `${apiBase}/repos/${repo}/commits/${head}/check-runs?check_name=change-harness/verdict&per_page=100`,
  { headers },
);
if (!checksResponse.ok) fail(`verdict check fetch failed: ${checksResponse.status}`);
const checks = await checksResponse.json();
const verdict = (checks.check_runs || []).find(
  (run) =>
    run.name === "change-harness/verdict" &&
    run.app?.id === 5871655 &&
    run.conclusion === "success" &&
    run.external_id === report.external_id,
);
if (!verdict) fail("no successful App-owned verdict for the current head");

const mergeResponse = await fetch(`${apiBase}/repos/${repo}/pulls/${pr}/merge`, {
  method: "PUT",
  headers: { ...headers, "Content-Type": "application/json" },
  body: JSON.stringify({ merge_method: "squash", sha: head }),
});
if (!mergeResponse.ok) fail(`merge failed: ${mergeResponse.status} ${await mergeResponse.text()}`);
const merged = await mergeResponse.json();
console.log(JSON.stringify({ ok: merged.merged === true, sha: merged.sha, message: merged.message }, null, 2));
