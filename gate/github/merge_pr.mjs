import crypto from "node:crypto";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const SHA_PATTERN = /^[0-9a-f]{40}$/;
const VERDICT_CHECK_NAME = "change-harness/verdict";
const SHA256_DIGEST_PATTERN = /^sha256:[0-9a-f]{64}$/;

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

function positiveId(value, label, code = "adjudicator-identity-missing") {
  const parsed =
    typeof value === "string" && /^[0-9]+$/.test(value) ? Number(value) : value;
  if (!Number.isSafeInteger(parsed) || parsed <= 0) {
    refuse(`${label} must be a positive integer`, code);
  }
  return parsed;
}

function checkRunInstallationId(run) {
  return (
    run?.installation_id ??
    run?.installation?.id ??
    run?.app?.installation_id ??
    run?.check_suite?.app?.installation_id ??
    null
  );
}

function checkRunRepository(run) {
  return (
    run?.repository?.full_name ??
    run?.repo?.full_name ??
    run?.check_suite?.repository?.full_name ??
    null
  );
}

function checkRunOutput(run) {
  const text = run?.output?.text;
  if (typeof text !== "string" || text.trim() === "") return null;
  try {
    const parsed = JSON.parse(text);
    return parsed !== null && typeof parsed === "object" && !Array.isArray(parsed)
      ? parsed
      : null;
  } catch {
    return null;
  }
}

function checkRunOutputErrors(run, {
  expectedHead = null,
  expectedReportDigest = null,
  expectedDecision = null,
  expectedAppId = null,
  expectedInstallationId = null,
} = {}) {
  const output = checkRunOutput(run);
  if (output === null) return [];
  const errors = [];
  if (output.authorizes_merge !== undefined && output.authorizes_merge !== false) {
    errors.push("verdict output claims merge authority");
  }
  if (expectedHead !== null && output.head_sha !== undefined && output.head_sha !== expectedHead) {
    errors.push("verdict output head_sha does not match the candidate head");
  }
  const reportDigest = output.report_digest ?? output.reportDigest;
  if (
    expectedReportDigest !== null &&
    reportDigest !== undefined &&
    reportDigest !== expectedReportDigest
  ) {
    errors.push("verdict output report_digest does not match the signed report");
  }
  const decision = output.decision ?? output.verdict;
  if (expectedDecision !== null && decision !== undefined && decision !== expectedDecision) {
    errors.push("verdict output decision does not match the signed report");
  }
  if (expectedAppId !== null && output.app_id !== undefined && output.app_id !== expectedAppId) {
    errors.push("verdict output app_id does not match the adjudicator App");
  }
  if (
    expectedInstallationId !== null &&
    output.installation_id !== undefined &&
    output.installation_id !== expectedInstallationId
  ) {
    errors.push("verdict output installation_id does not match the adjudicator installation");
  }
  return errors;
}

export function selectVerdictCheck({
  checkRuns,
  expectedAppId,
  expectedInstallationId = null,
  externalId,
  permitCheckRunId = 0,
  expectedHead = null,
  expectedRepo = null,
  expectedReportDigest = null,
  expectedDecision = null,
}) {
  const expectedApp = positiveId(
    expectedAppId,
    "expected adjudicator app id",
    "adjudicator-app-id-missing",
  );
  const expectedInstallation =
    expectedInstallationId === null || expectedInstallationId === undefined
      ? null
      : positiveId(
          expectedInstallationId,
          "expected adjudicator installation id",
          "adjudicator-installation-id-missing",
        );
  if (typeof externalId !== "string" || externalId.trim() === "") {
    refuse(
      "verdict selection requires a non-empty signed external_id binding",
      "verdict-external-id-missing",
    );
  }
  if (expectedHead !== null) requireSha(expectedHead, "expected verdict head");
  if (expectedRepo !== null && (typeof expectedRepo !== "string" || expectedRepo === "")) {
    refuse("expected verdict repository is malformed", "verdict-repo-missing");
  }

  const candidates = Array.isArray(checkRuns)
    ? checkRuns.filter((run) => run?.name === VERDICT_CHECK_NAME)
    : [];
  if (candidates.length === 0) {
    refuse(
      `no successful App-owned verdict for the current head: no ${VERDICT_CHECK_NAME} check run`,
    );
  }

  const reasons = [];
  for (const run of candidates) {
    if (run.app === null || typeof run.app !== "object" || run.app.id === undefined) {
      reasons.push("the verdict check run has no adjudicator App identity");
      continue;
    }
    if (run.app.id !== expectedApp) {
      reasons.push(
        `the verdict check run was authored by App ${run.app.id}, not the configured adjudicator App ${expectedApp}`,
      );
      continue;
    }
    const installationId = checkRunInstallationId(run);
    if (
      expectedInstallation !== null &&
      installationId !== null &&
      installationId !== expectedInstallation
    ) {
      reasons.push(
        "the verdict check run belongs to a different adjudicator installation",
      );
      continue;
    }
    if (expectedHead !== null && run.head_sha !== expectedHead) {
      reasons.push("the verdict check run is not bound to the candidate head");
      continue;
    }
    const repository = checkRunRepository(run);
    if (
      expectedRepo !== null &&
      repository !== null &&
      repository.toLowerCase() !== expectedRepo.toLowerCase()
    ) {
      reasons.push("the verdict check run is not bound to the candidate repository");
      continue;
    }
    if (run.conclusion !== "success") {
      reasons.push("the verdict check run is not successful");
      continue;
    }
    if (run.external_id !== externalId) {
      reasons.push(
        "the verdict check run external_id does not bind the signed report/permit",
      );
      continue;
    }
    const outputErrors = checkRunOutputErrors(run, {
      expectedHead,
      expectedReportDigest,
      expectedDecision,
      expectedAppId: expectedApp,
      expectedInstallationId: expectedInstallation,
    });
    if (outputErrors.length > 0) {
      reasons.push(...outputErrors);
      continue;
    }
    // A permit issued before the field existed carries 0. A permit that names a
    // check-run must name the exact App-owned verdict being merged.
    if (permitCheckRunId && run.id !== permitCheckRunId) {
      refuse(
        "permit check_run_id does not match the published verdict",
        "permit-check-run-mismatch",
      );
    }
    return run;
  }

  refuse(
    `no successful App-owned verdict for the current head: ${reasons[0] || "no matching check run"}`,
  );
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
  const prRaw = value("--pr");
  const prNumber = prRaw !== null && /^[0-9]+$/.test(prRaw) && Number(prRaw) > 0
    ? Number(prRaw)
    : null;
  const options = {
    repo: value("--repo"),
    pr: prNumber,
    prRaw,
    reportPath: value("--report"),
    permitPath: value("--permit"),
    candidateCheckPath: value("--candidate-check") ?? value("--candidate-report"),
    permitBundlePath:
      value("--permit-bundle") ?? env.CHANGE_HARNESS_PERMIT_BUNDLE ?? null,
    reportBundlePath:
      value("--report-bundle") ?? env.CHANGE_HARNESS_REPORT_BUNDLE ?? null,
    evidenceBundlePath:
      value("--evidence-bundle") ?? env.CHANGE_HARNESS_EVIDENCE_BUNDLE ?? null,
    permitPublicKeyPath:
      value("--permit-public-key") ??
      env.CHANGE_HARNESS_PERMIT_PUBLIC_KEY ??
      null,
    reportPublicKeyPath:
      value("--report-public-key") ??
      env.CHANGE_HARNESS_EVIDENCE_PUBLIC_KEY ??
      null,
    permitPublicKeyDigest:
      value("--permit-public-key-digest") ??
      env.CHANGE_HARNESS_PERMIT_PUBLIC_KEY_DIGEST ??
      null,
    reportPublicKeyDigest:
      value("--report-public-key-digest") ??
      env.CHANGE_HARNESS_EVIDENCE_PUBLIC_KEY_DIGEST ??
      null,
    cosign:
      value("--cosign") ?? env.CHANGE_HARNESS_COSIGN ?? "cosign",
    dryRun: args.includes("--dry-run"),
    strategy: resolveStrategy({ args, env }),
  };
  if (!options.repo || options.prRaw === null || !options.reportPath || !options.permitPath) {
    refuse("--repo, --pr, --report, --permit are required");
  }
  if (options.pr === null) refuse("--pr must be a positive integer");
  const { prRaw: _prRaw, ...normalized } = options;
  return normalized;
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

export function validateReportAndPermit(
  report,
  permit,
  {
    repo,
    pr,
    expectedAppId = null,
    expectedInstallationId = null,
  },
) {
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
  const permitC0Digest = permit.c0_approval_digest ??
    (permit.c0_approval !== null && typeof permit.c0_approval === "object"
      ? (permit.c0_approval.payload_digest ?? null)
      : null);
  if (
    report.inputs !== null &&
    typeof report.inputs === "object" &&
    Object.prototype.hasOwnProperty.call(report.inputs, "c0_approval_digest") &&
    (report.inputs.c0_approval_digest ?? null) !== permitC0Digest
  ) {
    refuse("report c0_approval_digest does not match the permit");
  }
  if (
    report.inputs !== null &&
    typeof report.inputs === "object" &&
    Object.prototype.hasOwnProperty.call(report.inputs, "root_key_id") &&
    (report.inputs.root_key_id ?? null) !== (permit.root_key_id ?? null)
  ) {
    refuse("report root_key_id does not match the permit");
  }
  if (permit.policy_digest !== report.inputs?.policy_digest) refuse("permit policy digest does not match");
  if (report.inputs?.permit_digest !== undefined) {
    if (canonicalDocumentDigest(permit) !== report.inputs.permit_digest) {
      refuse("report permit_digest does not match the signed permit");
    }
  }
  const hasExpectedApp =
    expectedAppId !== null && expectedAppId !== undefined;
  const hasExpectedInstallation =
    expectedInstallationId !== null && expectedInstallationId !== undefined;
  if (!hasExpectedApp && hasExpectedInstallation) {
    refuse(
      "expected adjudicator app id is required when an installation id is configured",
      "adjudicator-app-id-missing",
    );
  }
  if (hasExpectedApp) {
    const expectedApp = positiveId(
      expectedAppId,
      "expected adjudicator app id",
      "adjudicator-app-id-missing",
    );
    const permitApp = positiveId(
      permit.app_id,
      "permit adjudicator app id",
      "permit-app-id-missing",
    );
    if (permitApp !== expectedApp) {
      refuse(
        "permit app_id does not match the configured adjudicator App",
        "permit-app-id-mismatch",
      );
    }
    const reportApp = positiveId(
      report.inputs?.app_id,
      "report adjudicator app id",
      "report-app-id-missing",
    );
    if (reportApp !== expectedApp) {
      refuse(
        "report app_id does not match the configured adjudicator App",
        "report-app-id-mismatch",
      );
    }
  } else if (permit.app_id !== undefined || report.inputs?.app_id !== undefined) {
    if (
      permit.app_id !== undefined &&
      report.inputs?.app_id !== undefined &&
      permit.app_id !== report.inputs.app_id
    ) {
      refuse(
        "report and permit adjudicator app ids do not match",
        "permit-app-id-mismatch",
      );
    }
  }
  if (hasExpectedInstallation) {
    const expectedInstallation = positiveId(
      expectedInstallationId,
      "expected adjudicator installation id",
      "adjudicator-installation-id-missing",
    );
    const permitInstallation = positiveId(
      permit.installation_id,
      "permit adjudicator installation id",
      "permit-installation-id-missing",
    );
    if (permitInstallation !== expectedInstallation) {
      refuse(
        "permit installation_id does not match the configured adjudicator installation",
        "permit-installation-id-mismatch",
      );
    }
    const reportInstallation = positiveId(
      report.inputs?.installation_id,
      "report adjudicator installation id",
      "report-installation-id-missing",
    );
    if (reportInstallation !== expectedInstallation) {
      refuse(
        "report installation_id does not match the configured adjudicator installation",
        "report-installation-id-mismatch",
      );
    }
  } else if (
    permit.installation_id !== undefined ||
    report.inputs?.installation_id !== undefined
  ) {
    if (
      permit.installation_id !== undefined &&
      report.inputs?.installation_id !== undefined &&
      permit.installation_id !== report.inputs.installation_id
    ) {
      refuse(
        "report and permit adjudicator installation ids do not match",
        "permit-installation-id-mismatch",
      );
    }
  }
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

function firstExisting(candidates) {
  for (const candidate of candidates) {
    if (candidate && fs.existsSync(candidate)) return candidate;
  }
  return null;
}

function defaultBundlePath(payloadPath) {
  if (typeof payloadPath !== "string") return null;
  return /\.json$/i.test(payloadPath)
    ? payloadPath.replace(/\.json$/i, ".bundle")
    : `${payloadPath}.bundle`;
}

function readLockedDigest(names) {
  // Consumer lightweight policy is the identity anchor; use it before any
  // harness-side gates.lock (which records the harness pin, not the consumer).
  for (const policyPath of [
    "root/lightweight-policy.json",
    ".change-harness-runtime/root/lightweight-policy.json",
  ]) {
    if (!fs.existsSync(policyPath)) continue;
    try {
      const policy = JSON.parse(fs.readFileSync(policyPath, "utf8"));
      for (const name of names) {
        const match = /^(evidence|permit)\.digest$/.exec(name);
        const value = match ? policy?.[match[1]]?.digest : null;
        if (typeof value === "string" && value !== "") return value;
      }
    } catch {
      // A malformed policy is not a usable pin; the caller still fails closed.
    }
  }
  const locks = ["root/gates.lock", ".change-harness-runtime/root/gates.lock"];
  for (const lock of locks) {
    if (!fs.existsSync(lock)) continue;
    const text = fs.readFileSync(lock, "utf8");
    for (const name of names) {
      const match = new RegExp(`^\\s*${name}:\\s*(\\S+)\\s*$`, "m").exec(text);
      if (match) return match[1];
    }
  }
  return null;
}

function verifyPublicKeyDigest(publicKeyPath, expectedDigest, label) {
  if (!publicKeyPath) {
    refuse(`${label} public key path is missing`);
  }
  if (!fs.existsSync(publicKeyPath)) {
    refuse(`${label} public key is missing: ${publicKeyPath}`);
  }
  if (typeof expectedDigest !== "string" || !SHA256_DIGEST_PATTERN.test(expectedDigest)) {
    refuse(`${label} trusted public key digest is required`);
  }
  const actual =
    "sha256:" +
    crypto.createHash("sha256").update(fs.readFileSync(publicKeyPath)).digest("hex");
  if (actual !== expectedDigest) {
    refuse(`${label} public key does not match the trusted digest`);
  }
}

function verifySignedBlob({
  payloadPath,
  bundlePath,
  publicKeyPath,
  publicKeyDigest,
  cosign,
  label,
}) {
  if (!payloadPath || !fs.existsSync(payloadPath)) {
    refuse(`${label} payload is missing`);
  }
  if (!bundlePath || !fs.existsSync(bundlePath)) {
    refuse(`${label} signature bundle is missing`);
  }
  verifyPublicKeyDigest(publicKeyPath, publicKeyDigest, label);
  const result = spawnSync(
    cosign,
    [
      "verify-blob",
      "--key",
      publicKeyPath,
      "--bundle",
      bundlePath,
      "--insecure-ignore-tlog=true",
      payloadPath,
    ],
    { encoding: "utf8", timeout: 60000, maxBuffer: 1024 * 1024 },
  );
  if (result.error) {
    if (result.error.code === "ENOENT") refuse("cosign is not available");
    refuse(`${label} signature verification could not run: ${result.error.message}`);
  }
  if (result.status !== 0) {
    const detail = String(result.stderr || result.stdout || "")
      .trim()
      .slice(0, 500);
    refuse(`${label} signature verification failed${detail ? `: ${detail}` : ""}`);
  }
}

export function verifySignedAuthorization({
  reportPath,
  permitPath,
  permitBundlePath = null,
  reportBundlePath = null,
  permitPublicKeyPath = null,
  reportPublicKeyPath = null,
  permitPublicKeyDigest = null,
  reportPublicKeyDigest = null,
  cosign = process.env.CHANGE_HARNESS_COSIGN || "cosign",
} = {}) {
  const resolvedPermitKey =
    permitPublicKeyPath ||
    firstExisting([
      "root/trusted-permit.pub",
      ".change-harness-runtime/root/trusted-permit.pub",
    ]);
  const resolvedReportKey =
    reportPublicKeyPath ||
    firstExisting([
      "root/trusted-evidence.pub",
      ".change-harness-runtime/root/trusted-evidence.pub",
    ]);
  const resolvedPermitDigest =
    permitPublicKeyDigest ||
    readLockedDigest(["permit_public_key_digest", "permit.digest"]);
  const resolvedReportDigest =
    reportPublicKeyDigest ||
    readLockedDigest(["evidence_public_key_digest", "evidence.digest"]);

  verifySignedBlob({
    payloadPath: permitPath,
    bundlePath: permitBundlePath || defaultBundlePath(permitPath),
    publicKeyPath: resolvedPermitKey,
    publicKeyDigest: resolvedPermitDigest,
    cosign,
    label: "permit",
  });
  verifySignedBlob({
    payloadPath: reportPath,
    bundlePath: reportBundlePath || defaultBundlePath(reportPath),
    publicKeyPath: resolvedReportKey,
    publicKeyDigest: resolvedReportDigest,
    cosign,
    label: "verdict report",
  });
  return {
    permit_public_key_digest: resolvedPermitDigest,
    report_public_key_digest: resolvedReportDigest,
  };
}

async function ensureArchiveHeadTag({ apiBase, repo, headers, prNumber, headSha }) {
  const tagName = `archive/pr-${prNumber}-head`;
  const create = await fetch(`${apiBase}/repos/${repo}/git/refs`, {
    method: "POST",
    headers: { ...headers, "Content-Type": "application/json" },
    body: JSON.stringify({ ref: `refs/tags/${tagName}`, sha: headSha }),
  });
  if (create.ok) return;
  if (create.status === 422) {
    const existing = await fetch(`${apiBase}/repos/${repo}/git/ref/tags/${tagName}`, { headers });
    if (!existing.ok) refuse(`archive head tag check failed: ${existing.status}`);
    const ref = await existing.json();
    if (ref?.object?.sha !== headSha) {
      refuse(`archive head tag ${tagName} points at a different commit`);
    }
    return;
  }
  refuse(`archive head tag creation failed: ${create.status}`);
}

async function main() {
  const options = parseArgs(process.argv.slice(2));
  const {
    repo,
    pr,
    reportPath,
    permitPath,
    dryRun,
    strategy,
    candidateCheckPath,
    permitBundlePath,
    reportBundlePath,
    permitPublicKeyPath,
    reportPublicKeyPath,
    permitPublicKeyDigest,
    reportPublicKeyDigest,
    cosign,
  } = options;
  const report = readJson(reportPath, "report");
  const permit = readJson(permitPath, "permit");
  const expectedCheckAppId = Number(
    process.env.CHANGE_HARNESS_ADJUDICATOR_APP_ID || 0,
  );
  const configuredInstallationId = Number(
    process.env.CHANGE_HARNESS_ADJUDICATOR_INSTALLATION_ID || 0,
  );
  const expectedCheckInstallationId =
    Number.isSafeInteger(configuredInstallationId) && configuredInstallationId > 0
      ? configuredInstallationId
      : null;
  const validated = validateReportAndPermit(report, permit, {
    repo,
    pr,
    expectedAppId:
      Number.isSafeInteger(expectedCheckAppId) && expectedCheckAppId > 0
        ? expectedCheckAppId
        : null,
    expectedInstallationId: expectedCheckInstallationId,
  });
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

  if (!Number.isSafeInteger(expectedCheckAppId) || expectedCheckAppId <= 0) {
    refuse(
      "CHANGE_HARNESS_ADJUDICATOR_APP_ID is required to identify the App-owned verdict",
      "adjudicator-app-id-missing",
    );
  }

  // The workflow verifies these bundles before this script runs. Verify them
  // again here so a direct non-dry-run invocation cannot merge with an unsigned
  // or wrong-key permit/report just because the files parse.
  verifySignedAuthorization({
    reportPath,
    permitPath,
    permitBundlePath,
    reportBundlePath,
    permitPublicKeyPath,
    reportPublicKeyPath,
    permitPublicKeyDigest,
    reportPublicKeyDigest,
    cosign,
  });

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
      if (["CONSUMED", "LEASE_ACQUIRED"].includes(type) && ledger.events.some((event) => event.permit_id === permit.permit_id && ["CONSUMED", "MERGED", "FAILED"].includes(event.type))) {
        refuse("permit was already consumed");
      }
      const seq = ledger.events.length ? Math.max(...ledger.events.map((event) => event.seq || 0)) + 1 : 1;
      const leaseExtra = type === "LEASE_ACQUIRED"
        ? (() => {
          const prior = ledger.events.filter((event) => event.type === "LEASE_ACQUIRED" && event.permit_id === permit.permit_id).length;
          const attempt = prior + 1;
          return { lease_attempt: attempt, lease_fence: attempt };
        })()
        : {};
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
        decision_receipt_digest: permit.decision_receipt_digest ?? null,
        c0_approval_digest:
          permit.c0_approval_digest ??
          (permit.c0_approval !== null && typeof permit.c0_approval === "object"
            ? (permit.c0_approval.payload_digest ?? null)
            : null),
        // The published check-run id, not the permit's optional copy. Old
        // permits carry 0, but the merge still records which verdict ran.
        check_run_id: verdictCheckRunId,
        // Which root authorized this event, or null for a change that needed none.
        // The permit carries this from the verified root-approval document. The
        // key is always written, even when null, so a reader can distinguish a
        // null (no root was needed) from a missing key (the event predates the
        // field, so the answer is unknowable).
        root_key_id: permit.root_key_id ?? null,
        risk_class: riskClass,
        at: new Date().toISOString(),
        ...leaseExtra,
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

  const checksResponse = await fetch(
    `${apiBase}/repos/${repo}/commits/${head}/check-runs?check_name=change-harness/verdict&per_page=100`,
    { headers },
  );
  if (!checksResponse.ok) refuse(`verdict check fetch failed: ${checksResponse.status}`);
  const checks = await checksResponse.json();
  const verdict = selectVerdictCheck({
    checkRuns: checks.check_runs,
    expectedAppId: expectedCheckAppId,
    expectedInstallationId: expectedCheckInstallationId,
    externalId: report.external_id,
    permitCheckRunId: permit.check_run_id,
    expectedHead: head,
    expectedRepo: repo,
    expectedReportDigest: report.report_digest,
    expectedDecision: report.verdict,
  });
  verdictCheckRunId = verdict.id;

  await ensureArchiveHeadTag({ apiBase, repo, headers, prNumber: pr, headSha: head });
  const lease = await appendLedgerEvent("LEASE_ACQUIRED", {
    state: "LEASE_ACQUIRED",
    lease_owner: process.env.GH_LEDGER_LEASE_OWNER || `gh-run-${process.env.GITHUB_RUN_ID || process.pid}`,
    lease_deadline: new Date(Date.now() + 300_000).toISOString(),
  });
  const mergeResponse = await fetch(`${apiBase}/repos/${repo}/pulls/${pr}/merge`, {
    method: "PUT",
    headers: { ...headers, "Content-Type": "application/json" },
    body: JSON.stringify({ merge_method: "squash", sha: head }),
  });
  const merged = await mergeResponse.json().catch(() => ({}));
  if (!mergeResponse.ok || merged.merged !== true) {
    await appendLedgerEvent("FAILED", { state: "FAILED", lease_seq: lease.seq, reason: merged.message || `http ${mergeResponse.status}` });
    refuse(`merge failed: ${mergeResponse.status} ${merged.message || ""}`);
  }
  const mergeCommitResponse = await fetch(`${apiBase}/repos/${repo}/git/commits/${merged.sha}`, { headers });
  if (!mergeCommitResponse.ok) {
    await appendLedgerEvent("FAILED", { state: "FAILED", lease_seq: lease.seq, reason: "merge commit fetch failed" });
    refuse(`merge commit fetch failed: ${mergeCommitResponse.status}`);
  }
  const mergeCommit = await mergeCommitResponse.json();
  try {
    validateLandedTree(permit, mergeCommit.tree.sha);
  } catch (error) {
    if (!(error instanceof MergeRefusal)) throw error;
    await appendLedgerEvent("FAILED", { state: "FAILED", lease_seq: lease.seq, reason: error.message, merge_commit_sha: merged.sha });
    throw error;
  }
  const consumed = await appendLedgerEvent("CONSUMED", { state: "CONSUMED", lease_seq: lease.seq });
  const receipt = await appendLedgerEvent("MERGED", { state: "MERGED", consumed_seq: consumed.seq, lease_seq: lease.seq, merge_commit_sha: merged.sha, result_tree_sha: mergeCommit.tree.sha, merge_style: "squash" });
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
