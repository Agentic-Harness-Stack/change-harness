import crypto from "node:crypto";
import fs from "node:fs";

const args = process.argv.slice(2);
const value = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : null);
const repo = value("--repo");
const pr = value("--pr");
const reportPath = value("--report");
const permitPath = value("--permit");
const dryRun = args.includes("--dry-run");
const appId = Number(process.env.GH_MERGER_APP_ID);
const installationId = Number(process.env.GH_MERGER_INSTALLATION_ID);
const keyPath = process.env.GH_MERGER_APP_KEY;
const apiBase = process.env.GH_API_URL || "https://api.github.com";
const ledgerBranch = process.env.GH_LEDGER_BRANCH || "ledger";
const ledgerPath = "ledger/events.jsonl";

function fail(message) {
  console.error(message);
  process.exit(1);
}

if (!repo || !pr || !reportPath || !permitPath) fail("--repo, --pr, --report, --permit are required");
const report = JSON.parse(fs.readFileSync(reportPath, "utf8"));
const permit = JSON.parse(fs.readFileSync(permitPath, "utf8"));
if (report.verdict !== "PASS") fail("verify report is not PASS");
if (report.conclusion !== "success") fail("verify report conclusion is not success");
if (report.verification?.signatures_verified !== true) fail("signatures are not verified");
if (report.consumption?.consumed !== true) fail("permit is not consumed");
if (report.authorizes_merge !== false) fail("report must not itself authorize merge");
const head = report.inputs?.head_sha;
if (!head) fail("report has no head_sha");
if (permit.permit_id !== report.inputs?.permit_id) fail("permit id does not match report");
if (permit.repo !== repo) fail("permit repo does not match");
if (String(permit.change_id) !== String(pr)) fail("permit change id does not match PR");
if (permit.head_sha !== head) fail("permit head does not match");
if (permit.base_sha !== report.inputs?.base_sha) fail("permit base does not match");
if (permit.result_tree_sha !== report.inputs?.result_tree_sha) fail("permit result tree does not match");
if (permit.evidence_bundle_digest !== report.inputs?.evidence_bundle_digest) fail("permit evidence digest does not match");
if (permit.policy_digest !== report.inputs?.policy_digest) fail("permit policy digest does not match");
const expiresAt = Date.parse(permit.expires_at);
if (!Number.isFinite(expiresAt) || expiresAt <= Date.now()) fail("permit is expired");

if (dryRun) {
  console.log(JSON.stringify({ ok: true, dry_run: true, repo, pr, head, permit_id: permit.permit_id }, null, 2));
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

async function readLedger() {
  const response = await fetch(`${apiBase}/repos/${repo}/contents/${ledgerPath}?ref=${ledgerBranch}`, { headers });
  if (response.status === 404) return { text: "", sha: null, events: [] };
  if (!response.ok) fail(`ledger read failed: ${response.status}`);
  const data = await response.json();
  const text = Buffer.from(data.content, "base64").toString("utf8");
  const events = text.trim() ? text.trim().split("\n").map((line) => JSON.parse(line)) : [];
  return { text, sha: data.sha, events };
}

async function ensureLedgerBranch() {
  const ref = await fetch(`${apiBase}/repos/${repo}/git/ref/heads/${ledgerBranch}`, { headers });
  if (ref.ok) return;
  if (ref.status !== 404) fail(`ledger ref failed: ${ref.status}`);
  const mainRef = await fetch(`${apiBase}/repos/${repo}/git/ref/heads/main`, { headers });
  if (!mainRef.ok) fail(`ledger main ref failed: ${mainRef.status}`);
  const main = await mainRef.json();
  const created = await fetch(`${apiBase}/repos/${repo}/git/refs`, {
    method: "POST",
    headers: { ...headers, "Content-Type": "application/json" },
    body: JSON.stringify({ ref: `refs/heads/${ledgerBranch}`, sha: main.object.sha }),
  });
  if (!created.ok && created.status !== 422) fail(`ledger branch create failed: ${created.status}`);
}

async function appendLedgerEvent(type, extra = {}) {
  await ensureLedgerBranch();
  for (let attempt = 0; attempt < 5; attempt++) {
    const ledger = await readLedger();
    if (type === "CONSUMED" && ledger.events.some((event) => event.permit_id === permit.permit_id && ["CONSUMED", "MERGED", "FAILED"].includes(event.type))) {
      fail("permit was already consumed");
    }
    const seq = ledger.events.length ? Math.max(...ledger.events.map((event) => event.seq || 0)) + 1 : 1;
    const event = {
      schema: "change-harness/ledger-event/v0.1",
      seq,
      prev: "sha256:" + crypto.createHash("sha256").update(ledger.text).digest("hex"),
      type,
      repo,
      pr,
      permit_id: permit.permit_id,
      base_sha: permit.base_sha,
      head_sha: head,
      result_tree_sha: permit.result_tree_sha,
      report_digest: report.report_digest,
      evidence_bundle_digest: permit.evidence_bundle_digest,
      at: new Date().toISOString(),
      ...extra,
    };
    const content = ledger.text + JSON.stringify(event) + "\n";
    const body = { message: `ledger: ${type.toLowerCase()} ${repo}#${pr}`, content: Buffer.from(content).toString("base64"), branch: ledgerBranch };
    if (ledger.sha) body.sha = ledger.sha;
    const put = await fetch(`${apiBase}/repos/${repo}/contents/${ledgerPath}`, {
      method: "PUT",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (put.ok) return event;
    if (put.status !== 409 && put.status !== 422) fail(`ledger append failed: ${put.status}`);
  }
  fail("ledger append conflict after retries");
}

const pullResponse = await fetch(`${apiBase}/repos/${repo}/pulls/${pr}`, { headers });
if (!pullResponse.ok) fail(`pull request fetch failed: ${pullResponse.status}`);
const pull = await pullResponse.json();
if (pull.head.sha !== head) fail("report head does not match current PR head");
if (pull.base.sha !== report.inputs?.base_sha) fail("report base does not match current PR base");
if (pull.base.ref !== "main") fail("PR base is not main");
if (pull.head.repo?.full_name !== repo) fail("fork PR cannot auto-merge");

const mainRef = await fetch(`${apiBase}/repos/${repo}/git/ref/heads/main`, { headers });
if (!mainRef.ok) fail(`main ref fetch failed: ${mainRef.status}`);
const main = await mainRef.json();
if (pull.base.sha !== main.object.sha) fail("base moved; re-run verdict");
const headCommit = await fetch(`${apiBase}/repos/${repo}/git/commits/${head}`, { headers });
if (!headCommit.ok) fail(`head commit fetch failed: ${headCommit.status}`);
const headCommitData = await headCommit.json();
if (permit.result_tree_sha !== headCommitData.tree.sha) fail("permit result tree mismatch");

const checksResponse = await fetch(
  `${apiBase}/repos/${repo}/commits/${head}/check-runs?check_name=change-harness/verdict&per_page=100`,
  { headers },
);
if (!checksResponse.ok) fail(`verdict check fetch failed: ${checksResponse.status}`);
const checks = await checksResponse.json();
const expectedAppId = Number(
  process.env.CHANGE_HARNESS_ADJUDICATOR_APP_ID || permit.app_id || 0,
);
const verdict = (checks.check_runs || []).find(
  (run) =>
    run.name === "change-harness/verdict" &&
    (expectedAppId > 0 ? run.app?.id === expectedAppId : Boolean(run.app?.id)) &&
    run.conclusion === "success" &&
    run.external_id === report.external_id,
);
if (!verdict) fail("no successful App-owned verdict for the current head");
if (permit.check_run_id && permit.check_run_id !== verdict.id) {
  fail("permit check_run_id does not match the published verdict");
}

const consumed = await appendLedgerEvent("CONSUMED", {
  state: "CONSUMED",
  check_run_id: verdict.id,
});
const mergeResponse = await fetch(`${apiBase}/repos/${repo}/pulls/${pr}/merge`, {
  method: "PUT",
  headers: { ...headers, "Content-Type": "application/json" },
  body: JSON.stringify({ merge_method: "squash", sha: head }),
});
const merged = await mergeResponse.json().catch(() => ({}));
if (!mergeResponse.ok || merged.merged !== true) {
  await appendLedgerEvent("FAILED", { state: "FAILED", consumed_seq: consumed.seq, reason: merged.message || `http ${mergeResponse.status}` });
  fail(`merge failed: ${mergeResponse.status} ${merged.message || ""}`);
}
const mergeCommitResponse = await fetch(`${apiBase}/repos/${repo}/git/commits/${merged.sha}`, { headers });
if (!mergeCommitResponse.ok) {
  await appendLedgerEvent("FAILED", { state: "FAILED", consumed_seq: consumed.seq, reason: "merge commit fetch failed" });
  fail(`merge commit fetch failed: ${mergeCommitResponse.status}`);
}
const mergeCommit = await mergeCommitResponse.json();
if (mergeCommit.tree.sha !== permit.result_tree_sha) {
  await appendLedgerEvent("FAILED", { state: "FAILED", consumed_seq: consumed.seq, reason: "landed tree mismatch", merge_commit_sha: merged.sha });
  fail("landed tree mismatch");
}
const receipt = await appendLedgerEvent("MERGED", { state: "MERGED", consumed_seq: consumed.seq, check_run_id: verdict.id, merge_commit_sha: merged.sha, result_tree_sha: mergeCommit.tree.sha });
console.log(JSON.stringify({ ok: true, sha: merged.sha, permit_id: permit.permit_id, ledger_seq: receipt.seq }, null, 2));
