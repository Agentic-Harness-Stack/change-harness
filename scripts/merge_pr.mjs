import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const SHA_PATTERN = /^[0-9a-f]{40}$/;

export const MERGE_STRATEGY_DIRECT = "direct";
export const MERGE_STRATEGY_MERGE_QUEUE = "merge-queue";
export const SUPPORTED_MERGE_STRATEGIES = Object.freeze([
  MERGE_STRATEGY_DIRECT,
  MERGE_STRATEGY_MERGE_QUEUE,
]);

export class MergeRefusal extends Error {
  constructor(message, code = "merge-refused") {
    super(message);
    this.name = "MergeRefusal";
    this.code = code;
  }
}

function refuse(message, code) {
  throw new MergeRefusal(message, code);
}

function requireSha(value, label) {
  if (typeof value !== "string" || !SHA_PATTERN.test(value)) {
    refuse(`${label} must be a 40-character hexadecimal SHA`);
  }
  return value;
}

export function resolveStrategy({ args = [], env = {} } = {}) {
  const requireMergeQueue = args.includes("--require-merge-queue");
  const strategyFlags = args.filter((arg) => arg === "--strategy");
  if (strategyFlags.length > 1) refuse("conflicting merge strategies requested");

  let explicit = null;
  if (strategyFlags.length === 1) {
    const index = args.indexOf("--strategy");
    explicit = args[index + 1] ?? null;
    if (explicit === null || explicit.startsWith("--") || explicit === "") {
      refuse("--strategy requires a value");
    }
  }

  const envStrategy = env.CH_MERGE_STRATEGY ?? env.GH_MERGE_STRATEGY ?? null;
  const requested = [];
  if (requireMergeQueue) requested.push(MERGE_STRATEGY_MERGE_QUEUE);
  if (explicit !== null) requested.push(explicit);
  if (envStrategy !== null && envStrategy !== "") requested.push(envStrategy);
  if (new Set(requested).size > 1) refuse("conflicting merge strategies requested");

  const strategy = requested[0] ?? MERGE_STRATEGY_DIRECT;
  if (!SUPPORTED_MERGE_STRATEGIES.includes(strategy)) {
    refuse(`unsupported merge strategy: ${strategy}`);
  }
  return strategy;
}

export function parseArgs(argv, env = process.env) {
  const args = [...argv];
  const value = (name) => {
    const index = args.indexOf(name);
    if (index === -1) return null;
    const candidate = args[index + 1];
    return candidate === undefined || candidate.startsWith("--") ? null : candidate;
  };
  const options = {
    repo: value("--repo"),
    pr: value("--pr"),
    reportPath: value("--report"),
    permitPath: value("--permit"),
    dryRun: args.includes("--dry-run"),
    strategy: resolveStrategy({ args, env }),
  };
  if (!options.repo || !options.pr || !options.reportPath || !options.permitPath) {
    refuse("--repo, --pr, --report, --permit are required");
  }
  return options;
}

export function assertDirectMergeAllowed(strategy) {
  if (strategy === MERGE_STRATEGY_MERGE_QUEUE) {
    refuse(
      "merge queue required: refusing direct merge; no safe GitHub merge_queue API path is wired",
      "merge-queue-required",
    );
  }
  if (strategy !== MERGE_STRATEGY_DIRECT) {
    refuse(`unsupported merge strategy: ${strategy}`, "unsupported-merge-strategy");
  }
}

export function validateReportAndPermit(report, permit, { repo, pr }) {
  if (report?.verdict !== "PASS") refuse("verify report is not PASS");
  if (report.conclusion !== "success") refuse("verify report conclusion is not success");
  if (report.verification?.signatures_verified !== true) refuse("signatures are not verified");
  if (report.consumption?.consumed !== true) refuse("permit is not consumed");
  if (report.authorizes_merge !== false) refuse("report must not itself authorize merge");
  if (permit === null || typeof permit !== "object") refuse("permit is not an object");
  const head = report.inputs?.head_sha;
  if (!head) refuse("report has no head_sha");
  if (permit.permit_id !== report.inputs?.permit_id) refuse("permit id does not match report");
  if (permit.repo !== repo) refuse("permit repo does not match");
  if (String(permit.change_id) !== String(pr)) refuse("permit change id does not match PR");
  if (permit.head_sha !== head) refuse("permit head does not match");
  if (permit.base_sha !== report.inputs?.base_sha) refuse("permit base does not match");
  if (permit.result_tree_sha !== report.inputs?.result_tree_sha) refuse("permit result tree does not match");
  if (permit.head_tree_sha !== report.inputs?.head_tree_sha) refuse("permit head tree does not match report");
  if (permit.evidence_bundle_digest !== report.inputs?.evidence_bundle_digest) refuse("permit evidence digest does not match");
  if (permit.policy_digest !== report.inputs?.policy_digest) refuse("permit policy digest does not match");
  const expiresAt = Date.parse(permit.expires_at);
  if (!Number.isFinite(expiresAt) || expiresAt <= Date.now()) refuse("permit is expired");
  return { head, candidateTreeSha: permit.result_tree_sha };
}

export function validateHeadTree(permit, headTreeSha) {
  requireSha(headTreeSha, "head tree");
  requireSha(permit.head_tree_sha, "permit head tree");
  if (permit.head_tree_sha !== headTreeSha) refuse("permit head tree mismatch");
  return headTreeSha;
}

export function validateCandidateTree(permit, candidateTreeSha) {
  requireSha(candidateTreeSha, "candidate tree");
  requireSha(permit.result_tree_sha, "permit result tree");
  if (permit.result_tree_sha !== candidateTreeSha) refuse("candidate tree mismatch");
  return candidateTreeSha;
}

export function validatePullState({ report, permit, pull, repo, mainSha }) {
  const head = report.inputs?.head_sha;
  if (pull?.head?.sha !== head) refuse("report head does not match current PR head");
  if (pull?.base?.sha !== report.inputs?.base_sha) refuse("report base does not match current PR base");
  if (pull?.base?.ref !== "main") refuse("PR base is not main");
  if (pull?.head?.repo?.full_name !== repo) refuse("fork PR cannot auto-merge");
  if (permit?.repo !== repo) refuse("permit repo does not match");
  if (pull.base.sha !== mainSha) refuse("base moved; re-run verdict");
}

export function validatePreMerge({ report, permit, pull, repo, mainSha, headCommitTreeSha }) {
  validatePullState({ report, permit, pull, repo, mainSha });
  validateHeadTree(permit, headCommitTreeSha);
  validateCandidateTree(permit, headCommitTreeSha);
  return {
    head: report.inputs.head_sha,
    candidateTreeSha: headCommitTreeSha,
    headTreeSha: headCommitTreeSha,
  };
}

export function validateLandedTree(permit, landedTreeSha) {
  requireSha(landedTreeSha, "landed tree");
  requireSha(permit.result_tree_sha, "permit result tree");
  if (permit.result_tree_sha !== landedTreeSha) refuse("landed tree mismatch");
  return landedTreeSha;
}

function readJson(filePath, label) {
  try {
    return JSON.parse(fs.readFileSync(filePath, "utf8"));
  } catch (error) {
    refuse(`cannot read ${label} ${filePath}: ${error.message}`);
  }
}

async function main() {
  const options = parseArgs(process.argv.slice(2));
  const { repo, pr, reportPath, permitPath, dryRun, strategy } = options;
  const report = readJson(reportPath, "report");
  const permit = readJson(permitPath, "permit");
  const validated = validateReportAndPermit(report, permit, { repo, pr });
  const head = validated.head;

  // Fail closed before any ledger write or merge call when the caller requires
  // the candidate-tree merge queue. This script has no safe merge_queue API
  // path yet, so the only honest behavior is to refuse direct merge.
  assertDirectMergeAllowed(strategy);

  if (dryRun) {
    console.log(JSON.stringify({
      ok: true,
      dry_run: true,
      strategy,
      repo,
      pr,
      head,
      candidate_tree_sha: validated.candidateTreeSha,
      permit_id: permit.permit_id,
    }, null, 2));
    return;
  }

  const appId = Number(process.env.GH_MERGER_APP_ID);
  const installationId = Number(process.env.GH_MERGER_INSTALLATION_ID);
  const keyPath = process.env.GH_MERGER_APP_KEY;
  const apiBase = process.env.GH_API_URL || "https://api.github.com";
  const ledgerBranch = process.env.GH_LEDGER_BRANCH || "ledger";
  const ledgerPath = "ledger/events.jsonl";

  if (!appId || !installationId || !keyPath) refuse("merger app credentials are required");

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
  if (!tokenResponse.ok) refuse(`merger token failed: ${tokenResponse.status}`);
  const { token } = await tokenResponse.json();
  const headers = { ...apiHeaders, Authorization: `Bearer ${token}` };

  async function readLedger() {
    const response = await fetch(`${apiBase}/repos/${repo}/contents/${ledgerPath}?ref=${ledgerBranch}`, { headers });
    if (response.status === 404) return { text: "", sha: null, events: [] };
    if (!response.ok) refuse(`ledger read failed: ${response.status}`);
    const data = await response.json();
    const text = Buffer.from(data.content, "base64").toString("utf8");
    const events = text.trim() ? text.trim().split("\n").map((line) => JSON.parse(line)) : [];
    return { text, sha: data.sha, events };
  }

  async function ensureLedgerBranch() {
    const ref = await fetch(`${apiBase}/repos/${repo}/git/ref/heads/${ledgerBranch}`, { headers });
    if (ref.ok) return;
    if (ref.status !== 404) refuse(`ledger ref failed: ${ref.status}`);
    const mainRef = await fetch(`${apiBase}/repos/${repo}/git/ref/heads/main`, { headers });
    if (!mainRef.ok) refuse(`ledger main ref failed: ${mainRef.status}`);
    const main = await mainRef.json();
    const created = await fetch(`${apiBase}/repos/${repo}/git/refs`, {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({ ref: `refs/heads/${ledgerBranch}`, sha: main.object.sha }),
    });
    if (!created.ok && created.status !== 422) refuse(`ledger branch create failed: ${created.status}`);
  }

  async function appendLedgerEvent(type, extra = {}) {
    await ensureLedgerBranch();
    for (let attempt = 0; attempt < 5; attempt++) {
      const ledger = await readLedger();
      if (type === "CONSUMED" && ledger.events.some((event) => event.permit_id === permit.permit_id && ["CONSUMED", "MERGED", "FAILED"].includes(event.type))) {
        refuse("permit was already consumed");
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
      if (put.status !== 409 && put.status !== 422) refuse(`ledger append failed: ${put.status}`);
    }
    refuse("ledger append conflict after retries");
  }

  const pullResponse = await fetch(`${apiBase}/repos/${repo}/pulls/${pr}`, { headers });
  if (!pullResponse.ok) refuse(`pull request fetch failed: ${pullResponse.status}`);
  const pull = await pullResponse.json();

  const mainRef = await fetch(`${apiBase}/repos/${repo}/git/ref/heads/main`, { headers });
  if (!mainRef.ok) refuse(`main ref fetch failed: ${mainRef.status}`);
  const main = await mainRef.json();
  const headCommit = await fetch(`${apiBase}/repos/${repo}/git/commits/${head}`, { headers });
  if (!headCommit.ok) refuse(`head commit fetch failed: ${headCommit.status}`);
  const headCommitData = await headCommit.json();

  // Pre-merge exact-tree gate: the tested candidate tree must equal both the
  // reported head tree and the current head commit tree before consuming the
  // permit or calling the merge API.
  validatePreMerge({
    report,
    permit,
    pull,
    repo,
    mainSha: main.object.sha,
    headCommitTreeSha: headCommitData.tree.sha,
  });

  const checksResponse = await fetch(
    `${apiBase}/repos/${repo}/commits/${head}/check-runs?check_name=change-harness/verdict&per_page=100`,
    { headers },
  );
  if (!checksResponse.ok) refuse(`verdict check fetch failed: ${checksResponse.status}`);
  const checks = await checksResponse.json();
  const verdict = (checks.check_runs || []).find(
    (run) =>
      run.name === "change-harness/verdict" &&
      run.app?.id === 5871655 &&
      run.conclusion === "success" &&
      run.external_id === report.external_id,
  );
  if (!verdict) refuse("no successful App-owned verdict for the current head");

  const consumed = await appendLedgerEvent("CONSUMED", { state: "CONSUMED" });
  const mergeResponse = await fetch(`${apiBase}/repos/${repo}/pulls/${pr}/merge`, {
    method: "PUT",
    headers: { ...headers, "Content-Type": "application/json" },
    body: JSON.stringify({ merge_method: "squash", sha: head }),
  });
  const merged = await mergeResponse.json().catch(() => ({}));
  if (!mergeResponse.ok || merged.merged !== true) {
    await appendLedgerEvent("FAILED", { state: "FAILED", consumed_seq: consumed.seq, reason: merged.message || `http ${mergeResponse.status}` });
    refuse(`merge failed: ${mergeResponse.status} ${merged.message || ""}`);
  }
  const mergeCommitResponse = await fetch(`${apiBase}/repos/${repo}/git/commits/${merged.sha}`, { headers });
  if (!mergeCommitResponse.ok) {
    await appendLedgerEvent("FAILED", { state: "FAILED", consumed_seq: consumed.seq, reason: "merge commit fetch failed" });
    refuse(`merge commit fetch failed: ${mergeCommitResponse.status}`);
  }
  const mergeCommit = await mergeCommitResponse.json();
  try {
    validateLandedTree(permit, mergeCommit.tree.sha);
  } catch (error) {
    if (!(error instanceof MergeRefusal)) throw error;
    await appendLedgerEvent("FAILED", { state: "FAILED", consumed_seq: consumed.seq, reason: error.message, merge_commit_sha: merged.sha });
    throw error;
  }
  const receipt = await appendLedgerEvent("MERGED", { state: "MERGED", consumed_seq: consumed.seq, merge_commit_sha: merged.sha, result_tree_sha: mergeCommit.tree.sha });
  console.log(JSON.stringify({ ok: true, sha: merged.sha, permit_id: permit.permit_id, ledger_seq: receipt.seq, strategy }, null, 2));
}

function isDirectExecution() {
  if (!process.argv[1]) return false;
  try {
    const invoked = fs.realpathSync(path.resolve(process.argv[1]));
    const modulePath = fs.realpathSync(fileURLToPath(import.meta.url));
    return process.platform === "win32"
      ? invoked.toLowerCase() === modulePath.toLowerCase()
      : invoked === modulePath;
  } catch {
    return false;
  }
}

if (isDirectExecution()) {
  main().catch((error) => {
    if (error instanceof MergeRefusal) {
      console.error(error.message);
      process.exit(1);
    }
    console.error(error?.stack || String(error));
    process.exit(1);
  });
}
