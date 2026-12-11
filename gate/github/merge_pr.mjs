import crypto from "node:crypto";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const SHA_PATTERN = /^[0-9a-f]{40}$/;

// Must equal MAX_PERMIT_TTL_SECONDS in scripts/check_trust_policy.py and
// constraints.max_permit_ttl_seconds in root/trust-policy.json. The trust
// policy check fails CI if either side drifts from this value.
export const MAX_PERMIT_TTL_SECONDS = 600;

export const RISK_CLASS_R0 = "R0";
export const KNOWN_RISK_CLASSES = Object.freeze(["R0", "R1", "R2", "R3", "C0"]);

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

export function resolveRiskClass(permit) {
  if (permit === null || typeof permit !== "object") refuse("permit is not an object");
  const raw = permit.risk_class;
  if (typeof raw !== "string" || raw.trim() === "") {
    refuse("permit risk_class is missing", "permit-risk-class-missing");
  }
  const riskClass = raw.trim().toUpperCase();
  if (!KNOWN_RISK_CLASSES.includes(riskClass)) {
    refuse(`permit risk_class is not recognized: ${raw}`, "permit-risk-class-invalid");
  }
  return riskClass;
}

export function requiresCandidateTree(riskClass) {
  if (!KNOWN_RISK_CLASSES.includes(riskClass)) {
    refuse(`risk class is not recognized: ${riskClass}`, "permit-risk-class-invalid");
  }
  return riskClass !== RISK_CLASS_R0;
}

export function selectVerdictCheck({
  checkRuns,
  expectedAppId,
  externalId,
  permitCheckRunId = 0,
}) {
  const verdict = (checkRuns || []).find(
    (run) =>
      run.name === "change-harness/verdict" &&
      run.app?.id === expectedAppId &&
      run.conclusion === "success" &&
      run.external_id === externalId,
  );
  if (!verdict) refuse("no successful App-owned verdict for the current head");
  // A permit issued before the field existed carries 0. A permit that names a
  // check-run must name the exact App-owned verdict being merged.
  if (permitCheckRunId && verdict.id !== permitCheckRunId) {
    refuse(
      "permit check_run_id does not match the published verdict",
      "permit-check-run-mismatch",
    );
  }
  return verdict;
}

function canonicalJson(value) {
  if (value === null) return "null";
  if (Array.isArray(value)) return "[" + value.map(canonicalJson).join(",") + "]";
  if (typeof value === "object") {
    const keys = Object.keys(value)
      .filter((key) => value[key] !== undefined)
      .sort();
    return "{" + keys.map((key) => JSON.stringify(key) + ":" + canonicalJson(value[key])).join(",") + "}";
  }
  if (value === undefined) return "null";
  if (typeof value === "number" && !Number.isFinite(value)) {
    refuse("ledger event contains a non-finite number");
  }
  return JSON.stringify(value);
}

export function canonicalLedgerEvent(event) {
  if (event === null || typeof event !== "object" || Array.isArray(event)) {
    refuse("ledger event is not an object");
  }
  const unsigned = { ...event };
  delete unsigned.signature;
  return canonicalJson(unsigned);
}

export function canonicalDocumentDigest(document) {
  if (document === null || typeof document !== "object" || Array.isArray(document)) {
    refuse("document is not an object");
  }
  const bytes = Buffer.from(canonicalJson(document), "utf8");
  return "sha256:" + crypto.createHash("sha256").update(bytes).digest("hex");
}

export function signLedgerEvent(event, privateKey, keyId) {
  if (typeof keyId !== "string" || keyId.trim() === "") {
    refuse("ledger signing key id is missing");
  }
  const unsigned = { ...event };
  delete unsigned.signature;
  const signature = crypto
    .sign(null, Buffer.from(canonicalJson(unsigned), "utf8"), privateKey)
    .toString("base64");
  return {
    ...unsigned,
    signature: { key_id: keyId.trim(), alg: "ed25519", sig: signature },
  };
}

export function validateCandidateCheck({ check, permit, baseSha }) {
  if (check === undefined || check === null) {
    refuse("candidate tree check is missing", "candidate-tree-missing");
  }
  if (typeof check !== "object" || Array.isArray(check)) {
    refuse("candidate tree check is malformed", "candidate-tree-malformed");
  }
  const predictedTreeSha = check.predicted_tree ?? check.predictedTree;
  const authorizedTreeSha = check.authorized_tree ?? check.authorizedTree;
  requireSha(predictedTreeSha, "candidate tree");
  requireSha(authorizedTreeSha, "candidate authorized tree");
  if (check.base !== baseSha) {
    refuse("candidate tree check base is stale", "candidate-tree-stale-base");
  }
  if (check.head !== permit.head_sha) {
    refuse("candidate tree check head is stale", "candidate-tree-stale-head");
  }
  if (authorizedTreeSha !== permit.result_tree_sha) {
    refuse("candidate tree mismatch", "candidate-tree-mismatch");
  }
  if (predictedTreeSha !== permit.result_tree_sha) {
    refuse("candidate tree mismatch", "candidate-tree-mismatch");
  }
  if (check.ok !== true) {
    refuse("candidate tree check did not pass", "candidate-tree-failed");
  }
  return predictedTreeSha;
}

export function defaultCandidateTreeCheck({
  permitPath,
  baseSha,
  cwd = process.cwd(),
  fetch = true,
  python = process.env.CH_PYTHON,
  scriptPath = process.env.CH_MERGE_TREE_CHECK,
} = {}) {
  const interpreter = python || (process.platform === "win32" ? "python" : "python3");
  const script =
    scriptPath || fileURLToPath(new URL("../../scripts/merge_tree_check.py", import.meta.url));
  const args = [script, "--permit", permitPath, "--base", baseSha];
  if (fetch) args.push("--fetch");
  let result;
  try {
    result = spawnSync(interpreter, args, {
      cwd,
      encoding: "utf8",
      timeout: 120000,
    });
  } catch (error) {
    refuse(
      `candidate tree check could not run: ${error.message}`,
      "candidate-tree-unavailable",
    );
  }
  if (result.error) {
    refuse(
      `candidate tree check could not run: ${result.error.message}`,
      "candidate-tree-unavailable",
    );
  }
  let check = null;
  try {
    check = JSON.parse(result.stdout || "");
  } catch {
    check = null;
  }
  if (result.status !== 0) {
    // merge_tree_check exits 1 with a parseable mismatch result on stdout.
    if (
      check !== null &&
      typeof check === "object" &&
      check.ok === false &&
      check.error === undefined
    ) {
      return check;
    }
    const detail = (result.stderr || "").trim() || `exit ${result.status}`;
    refuse(`candidate tree check failed: ${detail}`, "candidate-tree-failed");
  }
  if (check === null || typeof check !== "object") {
    refuse(
      "candidate tree check produced no parseable result",
      "candidate-tree-malformed",
    );
  }
  return check;
}

export function evaluateCandidateTree({
  permit,
  permitPath,
  riskClass = null,
  baseSha,
  candidateCheckPath = null,
  runCandidateCheck = null,
}) {
  const effectiveRiskClass = riskClass ?? resolveRiskClass(permit);
  if (!requiresCandidateTree(effectiveRiskClass)) {
    return {
      required: false,
      riskClass: effectiveRiskClass,
      predictedTreeSha: null,
    };
  }
  let check;
  if (candidateCheckPath) {
    check = readJson(candidateCheckPath, "candidate tree check");
  } else if (runCandidateCheck) {
    check = runCandidateCheck({ permit, permitPath, baseSha });
  } else {
    check = defaultCandidateTreeCheck({ permitPath, baseSha });
  }
  const predictedTreeSha = validateCandidateCheck({ check, permit, baseSha });
  return {
    required: true,
    riskClass: effectiveRiskClass,
    predictedTreeSha,
  };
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
    candidateCheckPath: value("--candidate-check") ?? value("--candidate-report"),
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
  requireSha(head, "report head");
  requireSha(permit.head_sha, "permit head");
  requireSha(permit.base_sha, "permit base");
  requireSha(permit.head_tree_sha, "permit head tree");
  requireSha(permit.result_tree_sha, "permit result tree");
  const riskClass = resolveRiskClass(permit);
  if (permit.permit_id !== report.inputs?.permit_id) refuse("permit id does not match report");
  if (permit.repo !== repo) refuse("permit repo does not match");
  if (String(permit.change_id) !== String(pr)) refuse("permit change id does not match PR");
  if (permit.head_sha !== head) refuse("permit head does not match");
  if (permit.base_sha !== report.inputs?.base_sha) refuse("permit base does not match");
  if (permit.result_tree_sha !== report.inputs?.result_tree_sha) refuse("permit result tree does not match");
  if (permit.head_tree_sha !== report.inputs?.head_tree_sha) refuse("permit head tree does not match report");
  if (permit.evidence_bundle_digest !== report.inputs?.evidence_bundle_digest) refuse("permit evidence digest does not match");
  if (permit.policy_digest !== report.inputs?.policy_digest) refuse("permit policy digest does not match");
  const issuedAt = Date.parse(permit.issued_at);
  if (!Number.isFinite(issuedAt)) refuse("permit issued_at is invalid");
  const expiresAt = Date.parse(permit.expires_at);
  if (!Number.isFinite(expiresAt) || expiresAt <= Date.now()) refuse("permit is expired");
  if (expiresAt <= issuedAt) refuse("permit TTL is not positive");
  if (expiresAt - issuedAt > MAX_PERMIT_TTL_SECONDS * 1000) {
    refuse("permit TTL exceeds policy maximum");
  }
  return { head, candidateTreeSha: permit.result_tree_sha, riskClass };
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
  const { repo, pr, reportPath, permitPath, dryRun, strategy, candidateCheckPath } = options;
  const report = readJson(reportPath, "report");
  const permit = readJson(permitPath, "permit");
  const validated = validateReportAndPermit(report, permit, { repo, pr });
  const head = validated.head;
  const riskClass = validated.riskClass;

  // Fail closed before any ledger write or merge call when the caller requires
  // the candidate-tree merge queue. This script has no safe merge_queue API
  // path yet, so the only honest behavior is to refuse direct merge.
  assertDirectMergeAllowed(strategy);

  if (dryRun) {
    const candidate = evaluateCandidateTree({
      permit,
      permitPath,
      riskClass,
      baseSha: permit.base_sha,
      candidateCheckPath,
    });
    console.log(JSON.stringify({
      ok: true,
      dry_run: true,
      strategy,
      repo,
      pr,
      head,
      risk_class: riskClass,
      requires_candidate_tree: candidate.required,
      candidate_tree_sha: candidate.predictedTreeSha ?? validated.candidateTreeSha,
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

  const ledgerKeyPath = process.env.GH_LEDGER_SIGNING_KEY;
  const ledgerKeyId = process.env.GH_LEDGER_KEY_ID;
  if (Boolean(ledgerKeyPath) !== Boolean(ledgerKeyId)) {
    refuse("ledger signing key and key id must be provided together");
  }
  let ledgerPrivateKey = null;
  if (ledgerKeyPath) {
    try {
      ledgerPrivateKey = crypto.createPrivateKey(fs.readFileSync(ledgerKeyPath));
    } catch (error) {
      refuse(`ledger signing key is unreadable: ${error.message}`);
    }
    if (ledgerPrivateKey.asymmetricKeyType !== "ed25519") {
      refuse("ledger signing key must be Ed25519");
    }
  }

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

  // The verdict check-run is recorded on every event once it is selected below.
  // It is the durable link between the published verdict and the merge.
  let verdictCheckRunId = null;
  // The canonical digest of the permit document the merger verified. It ties
  // the ledger event to the exact signed permit, not only to its id.
  const permitDigest = canonicalDocumentDigest(permit);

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
        permit_digest: permitDigest,
        consumption_slot: permit.consumption_slot ?? null,
        base_sha: permit.base_sha,
        head_sha: head,
        result_tree_sha: permit.result_tree_sha,
        report_digest: report.report_digest,
        evidence_bundle_digest: permit.evidence_bundle_digest,
        // The published check-run id, not the permit's optional copy. Old
        // permits carry 0, but the merge still records which verdict ran.
        check_run_id: verdictCheckRunId,
        // Which root authorized this event, or null for a change that needed none.
        // The permit carries this from the verified root-approval document. The
        // key is always written, even when null, so a reader can distinguish a
        // null (no root was needed) from a missing key (the event predates the
        // field, so the answer is unknowable).
        root_key_id: permit.root_key_id ?? null,
        at: new Date().toISOString(),
        ...extra,
      };
      const signedEvent = ledgerPrivateKey
        ? signLedgerEvent(event, ledgerPrivateKey, ledgerKeyId)
        : event;
      const content = ledger.text + JSON.stringify(signedEvent) + "\n";
      const body = { message: `ledger: ${type.toLowerCase()} ${repo}#${pr}`, content: Buffer.from(content).toString("base64"), branch: ledgerBranch };
      if (ledger.sha) body.sha = ledger.sha;
      const put = await fetch(`${apiBase}/repos/${repo}/contents/${ledgerPath}`, {
        method: "PUT",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (put.ok) return signedEvent;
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

  // Non-R0 permits need the predicted merge tree that verification authorized
  // to match the current base before the permit is consumed. R0 keeps the
  // legacy direct path. A missing, stale, malformed, or mismatched candidate
  // check refuses the merge before CONSUMED is written.
  const candidate = evaluateCandidateTree({
    permit,
    permitPath,
    riskClass,
    baseSha: main.object.sha,
    candidateCheckPath,
  });

  const expectedCheckAppId = Number(process.env.CHANGE_HARNESS_ADJUDICATOR_APP_ID || 0);
  if (!Number.isSafeInteger(expectedCheckAppId) || expectedCheckAppId <= 0) {
    refuse("CHANGE_HARNESS_ADJUDICATOR_APP_ID is required to identify the App-owned verdict");
  }
  const checksResponse = await fetch(
    `${apiBase}/repos/${repo}/commits/${head}/check-runs?check_name=change-harness/verdict&per_page=100`,
    { headers },
  );
  if (!checksResponse.ok) refuse(`verdict check fetch failed: ${checksResponse.status}`);
  const checks = await checksResponse.json();
  const verdict = selectVerdictCheck({
    checkRuns: checks.check_runs,
    expectedAppId: expectedCheckAppId,
    externalId: report.external_id,
    permitCheckRunId: permit.check_run_id,
  });
  verdictCheckRunId = verdict.id;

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
  const receipt = await appendLedgerEvent("MERGED", { state: "MERGED", consumed_seq: consumed.seq, merge_commit_sha: merged.sha, result_tree_sha: mergeCommit.tree.sha, merge_style: "squash" });
  console.log(JSON.stringify({ ok: true, sha: merged.sha, permit_id: permit.permit_id, ledger_seq: receipt.seq, strategy, risk_class: riskClass, candidate_tree_sha: candidate.predictedTreeSha }, null, 2));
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
