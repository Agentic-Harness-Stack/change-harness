# Design Contract

Status: **design synthesis / target contract**, 2026-12-11. This page abstracts
the current and target design under `docs/design/` into one product → architecture
→ module contract. It is not a live enforcement claim: code, tests, root-owned
artifacts, and the live ruleset win over prose.

Authority:

- This page is authoritative for product/cross-layer decisions, terminology,
  invariants, risk classes, and module boundaries.
- The linked domain pages remain authoritative for module-level mechanics and
  detailed schemas.
- The [decision register](research/design-decision-register.md) is authoritative
  for decision state, owner, and dependency; ADRs remain the decision history.
- If this page and a subordinate page disagree, fix one of them. Never leave two
  normative statements.

Reading order: product → authority model → risk/quorum → evidence → architecture
→ modules → assurance.

## 1. Purpose and scope

Change Harness is the authorization and evidence layer for gate-mediated,
agent-written changes. It does not review code for quality, run user tests, or
prove that a change is correct. It proves that a specific landing was authorized
by the right actors, on the right evidence, for the exact object that landed, and
that the decision can be replayed.

In scope:

- OSS single-deployment proof and Enterprise managed operations;
- R0/R1/R2/R3/C0 as first-class paths, with R1–C0 fully defined;
- exact landing, evidence, permits, ledger, root lifecycle, seats, review,
  merger, receipts/ACA, GitHub-first hosts, local UI/CLI, and the Enterprise
  control plane boundary;
- the evidence and conformance surface that external tools can implement.

Out of scope:

- implementing code, workflows, keys, UI, or deployment assets;
- vendor selection, pricing, legal certification, or compliance attestation;
- proving change correctness, reviewer judgment quality, or the absence of
  gate bypasses;
- re-litigating historical ADRs; this contract records and clarifies them.

Status vocabulary: **current** (implemented behavior; code/tests win), **target**
(designed, not live), **historical** (decision evidence), **gap** (no complete
design/runbook). A target page is not live regardless of its ADR state.

## 2. Product contract

### 2.1 Target users and pain

Primary ICP: platform/security teams in organizations using coding agents for
high-consequence changes, including regulated and self-hosted environments.

Wedge: engineering teams that need to answer “what exactly did the agent get
authorized to land, on what evidence, and why should we believe it?” without
building a governance system themselves.

Industry pain:

1. Delegation has outrun accountability: agents produce changes faster than
   human review can scale.
2. Approval is prose: `LGTM`, a green check, and a merge click do not bind the
   decision to evidence, policy, or the landed object.
3. The approved object is not the landed object: rebase, squash, merge queue, or
   a stale base can change the tree after approval.
4. Evidence can grade its own homework: the change under review can influence
   the workflow that produces its green check.
5. The decision evaporates: logs expire, chat disappears, and there is no
   durable, verifiable answer to “who allowed this, on what evidence?”.
6. Authority is conflated: verifier, adjudicator, and merger are often the same
   actor, so separation of powers is absent.

### 2.2 Category and positioning

Public category: **the merge gate for agent-written changes**.

Enterprise/technical category: **audit-grade authorization and evidence**.

The public entrance is the merge gate because it is concrete and urgent. The
architecture remains audit-grade: exact authority, separated power, coverage-
honest evidence, replayable decisions. Enterprise does not buy a different trust
model; it buys custody, retention, compliance, HA, multi-tenancy, SLA, and
managed operations.

### 2.3 First 60 seconds

The first workflow is a local exact-landing refusal demo:

1. a temporary repository and a simulated change;
2. a “looks green” landing where the base is stale, the candidate tree differs,
   the permit is replayed, or the authorization is forged;
3. Change Harness refuses with a concrete reason;
4. a corrected permit bound to the exact candidate tree is allowed;
5. no GitHub App, root, network, or account is required;
6. the result is marked `non-authoritative` because it uses ephemeral test keys.

This is the product’s proof of relevance: it shows the difference between
“approval” and “authorization of the object that lands” before asking for trust
anchors.

### 2.4 OSS and Enterprise

| Capability | OSS | Enterprise |
|---|---|---|
| Exact landing, candidate tree, permit/ledger signatures | Yes | Yes |
| Self-hosted root, seats, R1–R3/C0 | Yes | Yes |
| GitHub enforce, local UI/CLI, audit export | Yes | Yes |
| Managed custody/HSM/KMS, HA, multi-tenant control plane | No | Yes |
| Compliance mappings, retention/archival, SLA, support | No | Yes |
| Trust model, invariants, schemas, failure semantics | Shared | Shared |

The OSS boundary is the complete single-deployment proof. Enterprise never gates
a security invariant behind a paid tier.

### 2.5 Success metrics

- time-to-first-proof (local demo, no credentials);
- share of gate-mediated landings with a valid proof;
- false allow / false deny on the adversarial corpus;
- R1/R2/R3 p95 enforce latency and INCOMPLETE rate;
- evidence completeness and replay success;
- number of external producers/consumers passing conformance;
- design-partner deployments with a real root and a C0 drill.

## 3. System model and glossary

**Landing object**: the tuple a permit authorizes:

```
(repo, base_sha, head_sha, head_tree_sha, candidate_tree_sha,
 diff_digest, policy_digest, evidence_collection_digest,
 risk_class, epoch, nonce, expires_at, consumption_slot)
```

**Evidence**: a structured, subject-bound claim about a fact. It is not a log, a
green check, or a prose statement. A test report is evidence only when it binds
the exact subject, producer, method, coverage, result, expiry, digest, and
signature.

**EvidenceCollection**: an ordered, digest-bound set of evidence envelopes for
one landing object, with conflicts and collection-level coverage.

**EvidencePolicy**: the risk/stage rules that say which evidence types are
required, with what coverage/trust/freshness, and what counts as a conflict.

**Permit**: the authorization object. It binds the landing object, policy,
evidence collection, risk class, epoch, expiry, and consumption slot. It is
single-use. A permit is not evidence; evidence never authorizes.

**Receipt / ACA**: the public proof record that says what was authorized, with
which evidence/policy/coverage, by which actors. ACA is a predicate for external
consumption; it never authorizes.

**Ledger**: the append-only order of consumption and landing events. It proves
inclusion/order, not completeness; the receipt must state that limit.

**Root**: the human-held/offline policy sovereign. It signs policy/spec/pins,
seat/identity registries, grants, and C0 approvals; it does not approve every
change.

**RootCheckpoint / LedgerCheckpoint**: separately signed freshness objects. They
are not compared to each other; both bindings appear in the permit/receipt.

**Seat**: a registered review identity and role. A seat may be human or agent;
identity, key/workload, role, and independence are explicit.

**Quorum**: the required set of valid seats for a risk class, with role and
independence constraints.

**Epoch**: the policy/root validity generation. A permit/approval from an older
epoch is invalid after rotation/revocation/freeze.

**Coverage**: `executed`, `observed`, `unobserved` for what ran vs what was seen.

**Trust**: `verified`, `claimed`, `unverified` for the provenance of a claim.
Missing, expired, conflicting, or unverified required evidence is `INCOMPLETE`.

## 4. Authority model

### 4.1 Separation of powers

- **Author/agent** proposes; never authority.
- **Verifier** produces independent evidence/provenance; never authorizes.
- **Reviewer seats** attest a decision; never merge.
- **Adjudicator/policy engine** evaluates deterministic rules; does not land.
- **Merger** consumes a permit and lands; cannot forge evidence or review.
- **Root** controls policy, registries, grants, rotation/revocation/freeze, and
  C0; does not administer every change.
- **Observer** records evidence; never mutates the decision.

### 4.2 Evidence, authorization, proof

- Evidence is input.
- Policy is the rule.
- Permit is authorization.
- LandingReceipt/ACA is proof of authorization.
- Ledger is order/consumption.

A green check is not merge authority. A permit is not a correctness proof. A
receipt is not a claim that nothing was missed.

### 4.3 Deterministic adjudication

The decision loop is deterministic code over untrusted attestations:

- same inputs, same verdict;
- models may draft, summarize, review, and attest; they never authorize;
- root remains human/offline for policy and C0 in the default profile;
- fail closed when classification, evidence, or policy is ambiguous.

### 4.4 What this does not prove

This design does not prove the change is bug-free, safe, or desirable; that an
agent did nothing outside an observed session; that reviewer judgment was good;
that no gate bypass occurred; that the forge/vendor is honest; or that expired/
unobserved evidence was complete. Every receipt must carry a machine-readable
coverage statement, not just prose.

## 5. Risk classes, quorum, independence

Risk classification is deterministic policy. Authors provide facts and cannot
downgrade. Classification failure fails closed upward. Policy changes require
root. The classification result and policy digest enter the permit, evidence,
and ledger.

| Risk | Meaning | Required review / authority | Minimum evidence | Latency target |
|---|---|---|---|---|
| R0 | Legacy/preview path; no general authority claim | exact landing where enabled; no review claim | policy decision; current preview evidence | immediate |
| R1 | Low-risk, reversible, non-critical path | 1 valid seat | verifier provenance, test report, policy decision | p95 ≤ 2 min |
| R2 | Material change, normal production path | 2 distinct seats | R1 + dependency/security evidence; candidate-tree binding | p95 ≤ 10 min |
| R3 | High-consequence or broad-scope change | 1 owner/domain + 1 independent/security seat | R2 + independent verifier/observer, hidden tests, runtime/e2e, SBOM/AIBOM | p95 ≤ 30 min |
| C0 | Root/policy/spec/pins/workflow trust base | human/offline root + 2 C0-scoped seats | R3 + root approval, spec/policy diff, ceremony/C0 evidence, security review | human-bound |

Quorum rules:

- seats must come from a valid registry;
- the same identity/key cannot count twice;
- R1–R3 may use agent seats; agents cannot review their own authored change;
- R2 requires distinct identities/keys; independence may be `claimed`;
- R3’s independent/security seat must be `verified` as a different
  operator/trust domain;
- C0 uses per-change root approval plus two scoped seats; no standing grant for
  C0; break-glass is explicit root action with incident/freeze record;
- regulated/enterprise profiles may require human seats by policy.

Independence is not “a different model” or “a different prompt”. It is a
different seat identity/key and a different operator/trust domain, proven by the
registry. A claim that cannot be proven is `claimed`, not `verified`.

## 6. Evidence contract

### 6.1 Evidence item

An evidence item has:

- `type` (e.g. `slsa-provenance/v1`, `test-report/v1`, `review-attestation/v1`);
- `subject` binding repo/base/head/head_tree/candidate_tree/policy/epoch;
- `producer` identity and key/workload;
- `method` (command, tool, version, environment, review scope);
- `coverage` (`executed|observed|unobserved`);
- `trust` (`verified|claimed|unverified`);
- `result` (`pass|fail|incomplete`);
- `expires_at`, `nonce`, `epoch`;
- `digest`, `signatures`.

No subject means no evidence. No producer/coverage means no authoritative use.

### 6.2 Collection and policy

- EvidenceCollection binds the exact landing object and excludes circular
  fields from its digest.
- EvidencePolicy uses the signed policy bundle; no second PKI or policy engine.
- Required types, functionary mapping, freshness, coverage, and conflict rules
  are explicit.
- Missing, expired, conflicting, unsigned, or unverified required evidence is
  `INCOMPLETE`, never `PASS`.
- Observe mode may use raw envelopes without a collection/permit; it is never
  authority.

### 6.3 Automation boundary

Machine evidence is automatic:

- test reports from CI;
- dependency/security scans and SBOM/AIBOM from security workflows;
- verifier provenance from the independent verifier;
- policy decisions from the policy engine.

Human/agent action is limited to:

- review seat attestations (human or registered agent);
- C0 root approval (human/offline).

Users do not hand-author evidence JSON. A user’s extra actions are normal review
plus, for C0, root approval.

### 6.4 Concrete R2 example

Change: `acme/payments#1842`, add an idempotency key; policy classifies R2.

Timeline:

1. Author/agent opens PR; no evidence JSON is written by hand.
2. CI emits a `test-report` bound to base/head/head_tree/candidate_tree/policy;
   producer is the PR workflow, so trust is `claimed`.
3. Security workflow emits a `dependency-scan`; trust is `verified` if its
   workflow/key is main-controlled.
4. Independent verifier (separate workflow/key) recomputes the candidate tree
   and emits SLSA provenance covering the verification; trust is `verified`.
5. Two registered seats (owner and security) approve the exact subject through
   the review UI/CLI; each emits a signed `review-attestation`; R2 allows
   `claimed` independence but requires distinct identities.
6. EvidenceCollection contains the items, coverage, conflicts, and digest.
7. EvidencePolicy checks required types and quorum; a missing/expired item
   returns `INCOMPLETE`.
8. On pass, a v0.2 permit binds `candidate_tree_sha` and
   `evidence_collection_digest`.
9. Merger consumes the permit, rechecks candidate/live tree, and lands.
10. Ledger records the consumption; receipt/ACA records the proof and coverage.

User-visible result:

```
verdict: INCOMPLETE
risk: R2
missing: dependency-scan (expired)
permit: not issued
```

After rerun:

```
verdict: ALLOW
permit: issued
candidate_tree: d8a7...
```

What is not evidence: PR prose, a raw CI log, a green check from a PR-controlled
workflow, an unregistered reviewer comment, evidence from another tree, expired
evidence, or an author-signed approval.

### 6.5 Bottleneck controls

- risk-tiered evidence, never R3 evidence for R1;
- parallel collection and fail-fast reasons;
- cache/reuse only while base/candidate/policy are unchanged;
- merge-queue/candidate prewarm;
- local preflight for fast feedback; authoritative verifier still runs;
- one verifier run may attest multiple facts;
- do not require manual JSON or duplicate scans;
- separate p95 budgets per risk.

## 7. Architecture invariants

1. **Exact object**: a permit authorizes exactly one landing object; any base/
   head/tree/policy/epoch change invalidates it.
2. **Single use**: one live permit/lease per landing object; replay is refused.
3. **Candidate binding**: the tested candidate tree is the authorized landing
   tree; head-tree-as-result is forbidden for v0.2.
4. **Evidence binding**: every required evidence item binds the same subject;
   cross-tree mixing is refused.
5. **No self-graded evidence**: evidence from the change under review cannot
   satisfy an independence requirement by itself.
6. **Coverage honesty**: executed/observed/unobserved and verified/claimed/
   unverified are first-class; incomplete never passes.
7. **Root is policy, not per-change approval**: root signs rules/registries/
   C0; it does not approve every R1–R3.
8. **Epoch/freeze**: rotation, revocation, freeze, or stale checkpoint invalidates
   old permits/approvals.
9. **Append-only order**: ledger events are hash-chained; checkpoints are signed;
   truncation/reorder is detected. The ledger proves order/inclusion, not
   completeness.
10. **Fail closed**: ambiguity, missing evidence, classification failure, or
    unverifiable signatures become DENY/INCOMPLETE/FREEZE, never PASS.
11. **Deterministic adjudication**: models may draft/attest; they never
    authorize.
12. **Standard proof**: ACA/EvidenceCollection use in-toto/DSSE/Sigstore;
    no private envelope where a standard exists.

## 8. Actors and trust boundaries

| Actor | Produces | Authority | Never |
|---|---|---|---|
| Author/agent | change, intent, fixes | none | review own change, sign permit |
| CI | test reports, artifacts | none | authorize landing |
| Security workflow | scans, SBOM/AIBOM | none | self-approve |
| Independent verifier | provenance, verification result | none | issue permit |
| Evidence collector/policy | collection, policy decision | policy evaluation only | land |
| Reviewer seat | review attestation | quorum input | merge, forge another seat |
| Root | policy/spec/pins/grants/C0 | final policy sovereignty | approve every change |
| Merger | landing | consumes permit only | forge evidence/review |
| Ledger | order/consumption | none | authorize |
| Observer | records | none | mutate decision |
| Enterprise control plane | custody/retention/HA | operations only | become a second trust model |

Trust boundaries:

- PR-controlled workflows are untrusted for independence; their output is
  `claimed` unless verified by a main-controlled observer/verifier.
- The verifier runs outside the change’s control; signing keys are not in the
  test sandbox.
- Root keys are offline/human-held; ledger/seat keys are separate.
- The merger has landing authority, not evidence/review authority.
- Enterprise custody changes operations, not the invariants above.

## 9. Landing lifecycle

Observe:

```
propose → observe evidence → local trace/receipt → no permit → non-authoritative
```

Enforce:

```
PROPOSED
  → CLASSIFIED (risk, policy, epoch)
  → EVIDENCE_PENDING
  → INCOMPLETE / READY
  → PERMITTED (permit issued)
  → CONSUMED (single-use lease)
  → LANDED / FAILED
  → RECEIPT/ACA + LEDGER
```

Failure paths:

- stale base or changed candidate → reclassify/re-verify; permit invalid;
- missing/expired/conflicting evidence → INCOMPLETE; no permit;
- replay/double consume → DENY + incident;
- root freeze/revocation/epoch change → DENY; re-verify;
- partial/batch landing → FAILED/incident; no silent success;
- verifier/root compromise → FREEZE; do not auto-recover.

## 10. Module contracts

Each module below states responsibility, key inputs/outputs, invariants, error
states, and the detailed design page. Field-level schemas stay in the linked
pages.

### 10.1 LandingPort

Provider-neutral host operations: fetch base/head, predict candidate tree, verify
merge queue, consume permit, land, observe result.

- Input: landing object, host adapter credentials, candidate tree check.
- Output: landing result, landed tree, host receipt.
- Invariants: candidate tree check before consume; landed tree check after;
  no direct merge bypass.
- Errors: stale/missing candidate, host conflict, merge refused.
- First adapter: GitHub. GitLab target. Gerrit gap.
- Detail: [host adapters](hosts/host-adapters.md),
  [landing authority](admission/landing-authority.md).

### 10.2 RiskPolicy

Deterministic classification and required evidence/quorum per risk.

- Input: change facts, paths, policy bundle, root epoch.
- Output: risk class, policy digest, required evidence/quorum, decision.
- Invariants: author cannot downgrade; ambiguity fails upward; policy digest is
  bound.
- Errors: classification failure, stale policy, root freeze.
- Detail: [role contract](admission/role-contract.md),
  [verification profile](verification/verification-profile.md).

### 10.3 Evidence collection and policy

Collect signed envelopes for one landing object, detect conflicts, evaluate
required types/coverage/trust/freshness.

- Input: evidence envelopes, subject, signed policy.
- Output: EvidenceCollection, EvidenceSummary, INCOMPLETE/READY.
- Invariants: subject binding, no missing/expired/conflicting required items,
  no self-graded independence.
- Errors: unsigned vendor claim, duplicate conflict, expired policy/evidence,
  unverified required signer.
- Detail: [evidence collection](verification/evidence-collection.md).

### 10.4 Verifier and provenance

Independent execution and signed provenance for the verifier run.

- Input: candidate tree, policy, evidence references.
- Output: verification result, SLSA provenance, coverage statement.
- Invariants: no signing key in the test sandbox; provenance binds inputs,
  builder, workflow, runner image; verifier identity is separate from author.
- Errors: unavailable verifier, provenance mismatch, unobserved required stage.
- Detail: [verifier provenance](verification/verifier-provenance.md),
  [trusted verifier](verification/trusted-verifier.md).

### 10.5 Permit

Authorization for one landing object.

- Input: landing object, policy/evidence digests, risk/quorum, epoch.
- Output: signed permit; v0.2 binds `candidate_tree_sha` and
  `evidence_collection_digest`.
- Invariants: single-use, exact candidate tree, result tree = candidate tree,
  no head-tree-as-result, epoch/revocation/expiry bound.
- Errors: stale base, candidate mismatch, replay, expired/revoked permit.
- Current status: v0.2 is implemented as an opt-in path; v0.1 remains the
  default. That gap must not be described as full default enforcement.
- Detail: [permit signing](permits/permit-signing.md).

### 10.6 Ledger

Append-only consumption/landing order with signed checkpoints/events.

- Input: permit consumption, landing result, evidence digests.
- Output: events, checkpoint, ledger receipt.
- Invariants: hash chain, monotonic seq, prev binding, truncation/reorder
  detection; checkpoint signature; event signatures optional but authoritative
  when trusted keys are configured.
- Errors: gap, replay, duplicate terminal event, invalid signature, checkpoint
  mismatch.
- Current status: local permit records/checkpoints and optional merge-event
  signatures are implemented; root-pinned production key and default merger
  signing remain target.
- Detail: [ledger](permits/ledger.md).

### 10.7 Root lifecycle

Policy sovereign and trust anchor lifecycle.

- Input: root ceremony, policy/spec/pins, seat registry, grants.
- Output: root manifest, checkpoints, approvals, rotation/revocation/freeze.
- Invariants: profiles/thresholds, offline/human custody, epoch propagation,
  successor/rotation/revocation explicit, no per-change root for R1–R3.
- Errors: root unavailable, stale checkpoint, revoked epoch, freeze.
- Current status: single Ed25519 root; rotation/revocation/freeze runtime is a
  target gap. ADR 0046 is Proposed/Target.
- Detail: [root lifecycle](authority/root-manifest-lifecycle.md).

### 10.8 Seat registry

Registered review identities, roles, keys, independence, expiry.

- Input: root-signed registry, seat keys/workloads, role mapping.
- Output: valid seats, quorum eligibility, offline cache with digest/epoch.
- Invariants: distinct keys, role constraints, no duplicate seat, independence
  provenance, expiry tied to root/checkpoint.
- Errors: unregistered/expired seat, duplicate identity, unverified
  independence, revoked seat.
- Detail: [seat registry](admission/seat-registry.md).

### 10.9 Review attestation

A seat’s decision over the exact subject.

- Input: subject, seat/role, reviewed diff, scope, method, decision.
- Output: signed attestation (human or agent), findings/coverage.
- Invariants: cannot review own change; exact subject; role/scope; nonce/epoch;
  R3 independence verified.
- Errors: stale subject, invalid key, role mismatch, duplicate seat.
- Detail: [reviewer onboarding](admission/reviewer-onboarding.md),
  [role contract](admission/role-contract.md).

### 10.10 Merger

Consumes permit and lands; no authority to create evidence/review.

- Input: consumed permit, candidate tree, host state.
- Output: landing, landed-tree receipt, ledger event.
- Invariants: permit single-use; candidate/live tree match; no self-approval;
  fail closed.
- Errors: permit missing/expired/replayed, candidate mismatch, host conflict.
- Detail: [merger identity](permits/merger-identity.md).

### 10.11 Receipt and ACA

Public proof of authorization and coverage.

- Input: permit, policy, evidence collection, quorum, root/epoch, landing.
- Output: LandingReceipt/DecisionReceipt, ACA predicate, coverage statement.
- Invariants: ACA never authorizes; receipt states what is not proven; digest
  chain; no secret leakage.
- Errors: missing coverage, inconsistent digest, unverifiable signature.
- Detail: [receipt trust model](../adr/0020-receipt-trust-model.md),
  [evidence collection](verification/evidence-collection.md).

### 10.12 CLI and local UI

Developer entry: demo, verify, explain, review, audit.

- Input: local repo/PR, evidence, seat identity.
- Output: human-readable verdict, reasons, review attestation, checkpoint.
- Invariants: no manual evidence JSON; explanations never authorize; local demo
  is non-authoritative without root.
- Errors: no keys for enforce, stale base, missing evidence.
- Detail: [first value](adoption/first-value.md),
  [local UI](adoption/local-ui.md).

### 10.13 Enterprise control plane

Managed operations for the same proof model.

- Input: tenant/deployment, custody/retention policy, telemetry.
- Output: managed custody, HA, multi-tenant routing, audit/export, SLA.
- Invariants: no second trust model; no root-key takeover; tenant isolation;
  same schemas/invariants.
- Errors: custody unavailable, tenant boundary violation, retention conflict.
- Detail: [control plane service](control-plane/final-control-plane-service.md).

## 11. Failure and recovery model

| Failure | Detection | Verdict | Recovery |
|---|---|---|---|
| Stale base | live base ≠ permit base | DENY/INCOMPLETE | re-verify/rebind |
| Rebase/squash changes tree | candidate/landed tree mismatch | DENY | re-verify |
| Replay/double consume | permit/lease already consumed | DENY + incident | new permit after investigation |
| Forged check/evidence | producer/signature/subject mismatch | INCOMPLETE/DENY | re-produce by trusted source |
| Missing evidence | required type absent | INCOMPLETE | produce required evidence |
| Expired evidence | expiry < now | INCOMPLETE | refresh |
| Conflicting evidence | duplicate/type conflict | INCOMPLETE | resolve; no majority vote |
| Duplicate seat | same identity/key counted twice | INCOMPLETE | distinct seat |
| Non-independent R3 seat | registry says same operator | INCOMPLETE | verified independent seat |
| Reviewer compromised | revocation/incident | FREEZE | revoke/re-review |
| Verifier compromised | provenance/attestation failure | FREEZE | revoke/re-verify |
| Root freeze | root checkpoint/freeze | DENY | wait for unfreeze/new epoch |
| Root rotation/revocation | epoch mismatch | DENY | re-issue under new epoch |
| Key loss | no valid signer | INCOMPLETE/FREEZE | recovery ceremony |
| Partial/batch landing | host result mismatch | FAILED/incident | reconcile, no silent success |
| Ledger truncation/reorder | seq/prev/checkpoint mismatch | FREEZE | restore/incident |
| Break-glass | explicit root action | ALLOW with incident | post-hoc review/freeze |

Ambiguity is never PASS. Recovery must be explicit, auditable, and bound to a new
epoch/permit where applicable.

## 12. Deployment and editions

Modes:

- **Demo**: local, ephemeral test keys, no root, non-authoritative.
- **Observe**: real repo, evidence/trace feedback, no permit/authority.
- **Enforce**: root-backed exact landing; required for merge authority.

Editions:

- **OSS**: complete single-deployment proof; self-hosted root; GitHub enforce;
  local UI/CLI; R1–R3/C0 defined.
- **Enterprise**: same proof model with managed custody/HSM/KMS, HA,
  multi-tenant control plane, retention/compliance/export, SLA/support.

Hosts: GitHub first (App/merge queue/checks). GitLab self-hosted is the second
adapter; Gerrit remains a documented gap. `LandingPort` is provider-neutral.

Root profiles: Basic/Standard/Regulated defaults, with the security threshold
raised, never lowered, by deployment policy. Enterprise managed keys never
become the consumer’s root.

## 13. Latency and bottleneck controls

Enforce p95 targets, excluding reviewer/root wait:

| Risk | p95 |
|---|---|
| R1 | ≤ 2 minutes |
| R2 | ≤ 10 minutes |
| R3 | ≤ 30 minutes |
| C0 | human-bound; no automated budget |

Controls:

- parallel evidence collection;
- reuse by exact base/candidate/policy;
- candidate/merge-queue prewarm;
- fail-fast with actionable missing/expired reasons;
- local preflight for authors, authoritative verifier still independent;
- one verifier run can attest multiple facts;
- risk-tiered evidence; no R3 checks on R1;
- no manual evidence JSON; no duplicate scans;
- observe/async first, enforce only where policy requires.

Bottleneck metrics: verifier queue time, independent-seat availability, C0 root
latency, INCOMPLETE rate, evidence collection time. High-risk paths may be slower
by design; they must not silently lower evidence to hit a budget.

## 14. Assurance and standards

Public interoperability contract: **ACA + EvidenceCollection**, using
in-toto/DSSE/Sigstore. Permit/RootManifest/RootCheckpoint remain internal
authorization objects; receipts are public audit objects.

Assurance gates:

1. independent security/distributed-systems review of ADR 0045–0048 and this
   contract;
2. versioned schemas + conformance vectors, including negative cases;
3. an external producer and consumer passing the vectors;
4. a formal model of landing/permit/ledger/root properties;
5. an adversarial benchmark against documented baselines;
6. a neutral-home decision for the ACA profile.

Current status: internal design is strong; external review/formal/benchmark and
external implementation are not done. The ledger event signature has a
cross-language conformance vector; that is evidence of canonicalization, not
external interoperability. Do not use “advanced”, “industry-leading”, or
“conforms” publicly before the gates.

## 15. Traceability matrix

| Pain / claim | Principle | Invariant | Modules | Evidence / vector | Decision |
|---|---|---|---|---|---|
| Approval is prose | exact authority | I1–I4 | permit, landing, evidence | stale/rebase/replay vectors | D2, D43 |
| Approved object ≠ landed object | authorize the object | I1–I3 | LandingPort, permit, merger | candidate-tree mismatch | D29–D31 |
| Evidence grades own homework | independent evidence | I5–I6 | verifier, evidence | forged-check/negative vectors | D18–D20, D44 |
| Authority is conflated | separation of powers | I7–I8, I11 | root, seats, merger | seat/quorum tests | D33–D37, D45 |
| Decision evaporates | replayable proof | I9 | ledger, receipts | chain/checkpoint vectors | D10, D14 |
| Per-PR burden | automation/latency | I10, §13 | CI, collector, verifier | p95/INCOMPLETE metrics | D46 |
| Developer first minute | local exact-landing | §2.3 | CLI/UI, demo | demo acceptance | D49 |
| Interoperability | standard proof | I12 | ACA/collection | external producer/consumer | D43, D6, D8 |
| Enterprise scale | same proof, ops | §2.4 | control plane | tenant/custody tests | D48 |

## 16. Open, deferred, and not-live

Recommended/external decisions:

- D6: neutral home/namespace for ACA; public profile is decided, venue is not.
- D8: first external producer/consumer; candidates only, no interop claim yet.
- D16: managed/BYOK custody details; Enterprise boundary is decided.
- D38: reviewer setup primary path (UI vs TUI); agent seats are decided.

Deferred:

- D3 permit budgets/constraints;
- D21 required SLSA level/hardware measurement;
- D34 trust-domain/credential source (OIDC now; SPIFFE/VC/DID later).

Blocked:

- D5 public “constitutional” claim until root ceremony, C0 drill, and approval.

Not live (design target):

- v0.2 candidate-tree default enforcement;
- root-pinned merge-ledger key and default merger signing;
- root rotation/revocation/freeze runtime;
- live root-signed seat registry and C0 approval/revocation closure;
- EvidenceCollection/EvidencePolicy and verifier provenance enforcement;
- local `ch demo` first-value workflow;
- independent external review/formal model/conformance/benchmark;
- Enterprise managed custody/HA/multi-tenant/compliance.

## 17. References

- [Authority philosophy](research/authority-philosophy.md)
- [Design decision register](research/design-decision-register.md)
- [Design assurance plan](research/design-assurance-plan.md)
- [Landing authority](admission/landing-authority.md)
- [Root lifecycle](authority/root-manifest-lifecycle.md)
- [Verifier provenance](verification/verifier-provenance.md)
- [Evidence collection](verification/evidence-collection.md)
- [Permit signing](permits/permit-signing.md)
- [Ledger](permits/ledger.md)
- [Seat registry](admission/seat-registry.md)
- [Reviewer onboarding](admission/reviewer-onboarding.md)
- [Host adapters](hosts/host-adapters.md)
- [Control plane service](control-plane/final-control-plane-service.md)
- [Conformance vectors](verification/conformance-vectors.md)
- [ADR 0045](../adr/0045-local-first-evidence-observation.md)
- [ADR 0046](../adr/0046-root-lifecycle.md)
- [ADR 0047](../adr/0047-verifier-provenance.md)
- [ADR 0048](../adr/0048-evidence-collection.md)
