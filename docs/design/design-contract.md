# Design Contract

Status: **design synthesis / target contract**, updated 2026-12-26. This page
abstracts the current and target design under `docs/design/` into one product →
architecture → module contract. It is not a live enforcement claim: code, tests,
root-owned artifacts, and the live ruleset win over prose.

Profile amendment: **ADR 0053 (Accepted 2026-12-20)** establishes two C0
deployment profiles: `single-owner` (current default for the reference
deployment) and `multi-custodian` (optional/non-live until real independence
exists). Legacy input names `minimal`/`threshold` are aliases only.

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
- R1/R2/R3 plus the C0 authority class fully defined; R0-preview is the
  current v0.1 path and is not a target risk class;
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

**Status: target.** The current `ch demo` is a scaffold that does not yet run
the full verdict/permit/ledger path; it must not be presented as the completed
first-value proof. The canonical acceptance flow is:

A local exact-landing refusal demo:

1. a temporary repository and a simulated change;
2. a “looks green” landing where the base is stale, the candidate tree differs,
   the permit is replayed, or the authorization is forged;
3. Change Harness refuses with a concrete reason;
4. a corrected permit bound to the exact candidate tree is allowed;
5. no GitHub App, root, network, or account is required;
6. the result is marked `non-authoritative` because it uses ephemeral test keys.

The differentiating scenario is not “a stale PR is refused” (native rulesets
and merge queues already handle some of that). It is:

1. a PR head has valid signed evidence, a green required check, and a reviewer
   approval;
2. the queue/rebase produces a different candidate tree;
3. the evidence still points at the PR head, so it is not evidence for the
   object that would land;
4. a native ruleset/merge queue can merge the green PR, while Change Harness
   refuses because the authorization subject is not the candidate;
5. after candidate-bound evidence, distinct authorization seats, and a separate
   merger consume a permit, the landing is allowed and replayable.

That is the product’s proof of relevance: it shows the difference between
“approval” and “authorization of the object that lands”, and between “signed
evidence” and “authorization”, before asking for trust anchors.

### 2.4 OSS and Enterprise

**Status: target.** The current live ceiling is R0-preview, single-tenant. OSS
“complete single-deployment proof”, self-hosted root, R1–R3/C0, and Enterprise
managed custody/compliance/SLA are targets until their not-live items in §16
close. The table is not a current capability claim.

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

Key custody boundary:

| Key / role | OSS holder | Enterprise holder | Invariant |
|---|---|---|---|
| Root / policy / spec / pins | Consumer, offline/human-held | Consumer; never the managed service | Enterprise must not become root |
| Permit / gate / merger / ledger / checkpoint | Consumer-controlled or consumer HSM/workload | Consumer-controlled; managed service may operate a consumer-controlled signer, not hold the key | No managed key may authorize or land |
| Seat / reviewer | Seat owner (human or agent); root-signed registry | Seat owner; tenant registry | Managed service never signs as a reviewer |
| Managed GitHub App | Consumer BYO App for Regulated; optional managed App | Explicit vendor trust domain | Managed App must be declared; Regulated needs BYO App or consumer-controlled merger |

The managed control plane is operations only. It may hold service data keys,
audit/retention storage, and short-lived installation tokens; it must not hold
root/policy/spec/gate/verifier/merger/ledger/checkpoint/seat/reviewer private
keys. A managed App is a separate vendor trust domain, not “the same trust
model”; say so in procurement and receipts.

### 2.5 Success metrics

- time-to-first-proof (local demo, no credentials);
- share of protected-repository landings that are gate-mediated with a valid
  proof, and bypass/drift incidents;
- false allow on the adversarial corpus and false deny on a benign/representative
  corpus (do not use the adversarial corpus for both);
- machine-only and end-to-end R1/R2/R3 p95 latency; INCOMPLETE rate and
  reviewer/verifier queue time;
- evidence completeness and replay success;
- first protected repo, time-to-enforce, auditor replay success, and
  production false-deny rate;
- number of external producers/consumers passing conformance;
- design-partner deployments with a real root and a C0 drill.

### 2.6 Design completeness vs launch scope

All R1–R3/C0 paths are first-class in this design; none may be left undefined.
That is not a promise that all are live. Launch scope is:

| Stage | Capability | Gate |
|---|---|---|
| Current | R0-preview / observe / scaffold demo | must stay labeled preview |
| Design partner | R1 single deployment with root, seat registry, isolated test evidence | registry + R1 canary; R1 accepts same-operator residual risk |
| Later | R2/R3 with role quorum, verified independence, candidate-bound review | author/operator exclusion + trust-domain fields + evidence producers |
| C0 | profile-selected: `single-owner` owner-signed root approval via verdict; `multi-custodian` per-change root + two C0-scoped seats | nonce/replay + C0 drill + required verdict/no bypass; `multi-custodian` also root ceremony/independence evidence |
| Enterprise | managed custody/HA/compliance/SLA | custody matrix + air-gap/SLA evidence |

A design-complete path is not a live claim; §16 is the authoritative not-live
list.

## 3. System model and glossary

**Landing object**: the canonical schema is [landing authority §1](admission/landing-authority.md).
This page does not re-list it. Summary:

```
subject: (repo, base_tree, base_sha, head_sha, head_tree, candidate_tree,
          diff_digest, changed_paths, policy_digest,
          evidence_collection_digest, evidence_summary_digest,
          verifier_provenance_digest, review_attestation_digests,
          landing_group_id/members)

permit_envelope: (landing_object_id, seat_registry_digest/version/epoch,
                  root_manifest_digest/epoch, root_checkpoint seq/digest/state,
                  freeze_seq/digest, ledger_checkpoint seq/digest,
                  decision_receipt_digest, audience,
                  root_key_id, c0_approval_digest,
                  threshold_proof, c0_authority_proof,
                  evidence/provenance expiry, nonce, issued_at, expires_at,
                  consumption_slot, attempt)
```

`landing_object_id` is the digest of the subject fields only: repo/base/head/
candidate/diff/policy/evidence/provenance/review/landing group. It excludes the
permit envelope, expiry, root/ledger checkpoint, seat/root epoch, proofs, slot,
and attempt; those are authorization/freshness bindings, not object identity.
A permit and every ledger event carry the `landing_object_id`. C0 objects
carry profile-selected authority evidence: under `single-owner`, per-change
owner-signed root approval verified by the verdict; under `multi-custodian`,
`c0_authority_proof` with the root threshold proof and two C0-scoped seat
proofs. A root-only approval is invalid for `multi-custodian`; under
`single-owner` it is the explicit owner confirmation and makes no independent
multi-party claim. C0 approval digest and root key id are persisted in the
permit and C0 ledger events; policy/C0 scope is derived from the base tree and
base harness, never from a head-authored policy.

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

**DecisionReceipt / LandingReceipt**: proof records of adjudication/landing.
They state what was authorized, with which evidence/policy/coverage, by which
actors. They never authorize.

**ACA**: an observation predicate for an agent change/evidence; it is external
consumption input, not authorization and not a landing receipt.

**Ledger**: the append-only order of consumption and landing events. It proves
inclusion/order, not completeness; the receipt must state that limit.

**Root**: the human-held/offline policy sovereign. It signs policy/spec/pins,
seat/identity registries, grants, and C0 approvals; it does not approve every
change.

**RootCheckpoint / LedgerCheckpoint**: separately signed freshness objects with
independent sequence spaces. Their sequences are not compared, but the root
checkpoint’s `ledger_anchor` must be checked: the presented ledger checkpoint
must be at or beyond the anchor, equal sequence numbers must have the same
digest, and a later checkpoint must present a checkpoint-chain/inclusion proof
(`prev_checkpoint_digest`/`records_root`) from the anchor. The
permit/collection/receipt bind both the ledger checkpoint
**seq and digest**; a bare seq is not enough to detect a same-seq fork. Both bindings
appear in the permit/receipt.

**Seat**: a registered review identity and role. A seat may be human or agent;
identity, key/workload, role, and independence are explicit.

**Quorum**: the required set of valid seats for a risk class, with role and
independence constraints.

**Epoch**: the policy/root validity generation. A permit/approval from an older
epoch is invalid after root rotation/revocation. Freeze is a separate
`freeze_seq` generation and does not bump the authority epoch.

**Coverage**: `executed`, `observed`, `unobserved` for what ran vs what was seen.

**Trust**: `raw < claimed < verified` for a claim’s provenance. `raw` is
unsigned/unstructured; `claimed` is signed/asserted but not checked against a
trusted functionary, subject, or coverage requirement; `verified` passes those
checks. “Unverified” is a predicate, not a fourth level.
Missing, expired, conflicting, or below-required trust is `INCOMPLETE`.

**Independence**: a separate `verified | claimed` dimension for seats/operators.
It is not the same field as evidence trust.

**Verdict**: `ALLOW | DENY | INCOMPLETE` for adjudication. `PASS` is an
evidence-summary result, not a gate verdict. `FROZEN`, `INCIDENT`,
`REVERT_PENDING`, and `RECEIPT_PENDING` are operational states/events, not
verdict synonyms.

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
- DecisionReceipt / LandingReceipt are proof records; ACA is an observation
  predicate and never authorizes.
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

| Class | Kind | Required review / authority | Minimum evidence | Latency target |
|---|---|---|---|---|
| R0-preview | Current v0.1 preview, not a target risk class | 0 reviewers; exact landing where enabled; no general authority claim | policy decision; current preview evidence | immediate |
| R1 | Low-risk, reversible, non-critical path | 1 valid seat | verifier provenance, isolated test report, policy decision | machine p95 ≤ 2 min |
| R2 | Material change, normal production path | 2 distinct seats; exclude author/same operator | R1 + dependency/security evidence; candidate-tree binding | machine p95 ≤ 10 min |
| R3 | High-consequence or broad-scope change | 1 owner/domain + 1 independent/security seat; root-signed standing grant (or per-change root) | R2 + independent verifier/observer, hidden tests, runtime/e2e, SBOM/AIBOM | machine p95 ≤ 30 min |
| C0 | Authority class for root/policy/spec/pins/workflow trust base; not a numeric risk level | `single-owner`: per-change owner-signed root approval verified by verdict; `multi-custodian`: per-change root threshold + 2 C0-scoped seats; no standing grant | R3 + profile-required root approval, spec/policy diff, freeze/replay checks; C0 evidence/security review as declared | human-bound |

Quorum rules:

- R0-preview is the current adoption Tier 3 preview, not a claim that R0 is a
  general authority class. The target risk classes are R1–R3; C0 is an
  authority class triggered by protected scope.
- R1–R3 may use agent seats. R1 explicitly accepts residual same-operator
  self-review risk; it does not prove author exclusion. R2+ excludes the author
  and any seat controlled by the same operator.
- The base admission path is currently author-agnostic; R2+ is therefore blocked
  until author/operator exclusion is enforced. Until then, do not claim
  self-review prevention.
- R2 requires distinct identities/keys; independence may be `claimed`.
- R3’s independent/security seat must be `verified` as a different
  operator/trust domain; the registry must carry the trust-domain/credential
  evidence. Without it, R3 is `INCOMPLETE`, not silently downgraded.
- R3 root authority may be a root-signed standing grant scoped to R3; if no
  grant, per-change root approval or block.
- C0 approval is selected by the named deployment profile (ADR 0053):
  - **`single-owner`** is the current default for the reference deployment:
    protected branch + required trusted `change-harness/verdict` + no bypass +
    per-change owner-signed root-approval artifact verified by the verdict. It
    has no global GitHub required-review count because the sole owner may be the
    PR author. It makes no independent multi-party approval claim.
  - **`multi-custodian`** is optional and non-live until at least three
    independent root custodians, a genuinely independent security seat,
    out-of-band fingerprint publication, and an unbypassable merge path exist.
    Every C0 scope uses a per-change root threshold plus two C0-scoped seats:
    distinct principal/key, at least one independent/security seat `verified` as
    a different operator/trust domain from the author, root, and the other seat.
  - Under both profiles a C0-scoped standing grant or C0 grant route is rejected;
    “C0-scoped seat” means a seat role, not a delegated C0 scope. Break-glass is
    explicit root action with an incident/freeze record.
- Live profile configuration, root keys, verdict enforcement, and protection
  evidence are implementation/operations facts tracked in runbooks and program
  status; this contract does not infer live C0 from code or policy alone.
- regulated/enterprise profiles may require human seats by policy.
- R3 with a standing grant: the grant binds scope/paths/risk/epoch/
  required_seats; the permit and seat proofs bind candidate/policy/evidence.
  Do not require the scope grant to bind a candidate it never saw. Without a
  grant, R3 uses per-change root or blocks.
- **Multi-custodian C0 target:** `C0Approval = {repo, base_sha, head_sha,
  candidate_tree, root_threshold_proof, seat_threshold_proof (two C0-scoped
  seats; one independent/security seat carries `independence: verified`),
  policy_digest, epoch, c0_paths_digest, evidence_collection_digest,
  evidence_summary_digest, verifier_provenance_digest, nonce, approved_at,
  expires_at}`. Compute `c0_payload_digest = sha256(JCS(C0 object excluding both
  proof blocks, `c0_approval_digest`, `payload_digest`, and signatures))`. Both
  proofs carry that same digest; each proof signature covers
  `JCS({payload_digest, role, key_ids, threshold})`. All digests are verified
  atomically. Under this profile a singleton root approval, root-only approval,
  one-seat approval, or substituted evidence is rejected; there is no C0
  standing grant.
- **Single-owner C0:** the owner-signed root-approval artifact is the explicit
  human confirmation outside agent scope. It binds base/head/candidate tree,
  policy digest, C0 paths, epoch, nonce, and expiry; it is not a claim of
  independent multi-party approval. It must not be accepted by a deployment
  claiming `multi-custodian`.

Independence is not “a different model” or “a different prompt”. It is a
different seat identity/key and a different operator/trust domain, proven by the
registry. A claim that cannot be proven is `claimed`, not `verified`.

## 6. Evidence contract

### 6.1 Evidence item

An evidence item has:

The item shape is defined by
[public profile §3](verification/public-profile.md): `kind`, `type`, `digest`
(DSSE envelope identity), `payload_digest`, `signer`, `subject`, `coverage`
(`executed/observed/unobserved` + `reasons`), `expires_at`, `nonce`, `epoch`.
`method`/`result` live in the predicate payload; `trust` is computed by
EvidenceSummary, not self-declared by the item. Sort by
`(kind, type, signer.key_id, digest)`; dedupe by `(signer.key_id, digest)`.

No subject means no evidence. No producer/coverage means no authoritative use.
`raw` is not usable for a required type. `claimed` is observation/non-required
material; a required type must be `verified`: trusted functionary, matching
subject, policy-approved coverage, and freshness. Policy may add requirements,
not lower a required type to `claimed`.

A test report is `verified` only when **both** its result channel and its test
inputs/config are outside candidate control: a separate process/container, clean
import path, pinned launcher/config, a result/exit code the candidate cannot
rewrite, and a base-controlled/hidden or digest-pinned test corpus. Ordinary
test/fixture edits remain R2 and invalidate a required test; startup hooks or
config that can alter the result (`conftest.py`, `sitecustomize.py`, `.pth`,
pytest config) are C0-C or invalidate the required test. An
isolated result channel alone is not enough: if the candidate can change the
tests to trivially pass, the report remains `claimed` and cannot satisfy a
required `test` type for R2+.

### 6.2 Collection and policy

- EvidenceCollection binds the exact landing object. Its digest preimage is
  JCS(header + canonically sorted items + `conflicts`), excluding
  `collection_digest`, `trust`, and summary fields.
- EvidencePolicy uses the signed policy bundle; no second PKI or policy engine.
- Required types, functionary mapping, freshness, coverage, and conflict rules
  are explicit; required types must be `verified`.
- Missing, expired, conflicting, unsigned, or below-required-trust evidence is
  `INCOMPLETE`, never `PASS`.
- Policy carries per-type `max_age`, `required_coverage`, and minimum trust; a
  producer cannot self-assign a longer expiry than policy allows.
- Coverage is attested by the observer/verifier, or the item’s coverage is
  `claimed` and the policy must say whether that is acceptable.
- Observe mode may use raw envelopes without a collection/permit; it is never
  authority.

### 6.3 Automation boundary

Machine evidence is automatic:

- CI test reports are observed/`claimed`; the independent verifier must
  reproduce required tests in an isolated result channel before they count as
  `verified`;
- dependency/security scans and SBOM/AIBOM from security workflows;
- verifier provenance from the independent verifier;
- an isolated test result channel from the verifier wrapper;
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
4. Independent verifier (separate workflow/key) recomputes the candidate tree,
   re-executes the required tests in an isolated process/container, and emits
   both the isolated test result and SLSA provenance; trust is `verified`. If
   the verifier cannot isolate the result channel, the test remains `claimed`
   and R2 is `INCOMPLETE`.
5. Two registered seats (owner and security) approve the exact subject through
   the review UI/CLI; each emits a signed `review-attestation`; R2 allows
   `claimed` independence but requires distinct identities.
6. EvidenceCollection contains the items, coverage, conflicts, and digest.
7. EvidencePolicy checks required types and quorum; a missing/expired item
   returns `INCOMPLETE`.
8. On pass, the gate issues a DecisionReceipt (verdict/coverage).
9. A v0.2 permit binds `candidate_tree_sha`, `evidence_collection_digest`, and
   `decision_receipt_digest`.
10. Merger acquires an active lease, rechecks candidate/live tree, and lands.
    Ledger records consumption after confirmation; LandingReceipt records
    landed proof/coverage. ACA, if used, records observation only.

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
2. **Single use**: one live permit per `landing_object_id`, enforced by the
   authoritative ledger/forge; replay and a second live permit are refused.
   A permit may have bounded lease attempts, but at most one eventual landing.
   Issuance and lease acquisition are recorded/CAS-guarded, not just checked at
   consumption.
3. **Candidate binding**: the tested candidate tree is the authorized landing
   tree; head-tree-as-result is forbidden for v0.2.
4. **Evidence binding**: every required evidence item binds the same subject;
   cross-tree mixing is refused.
5. **No self-graded evidence**: evidence from the change under review cannot
   satisfy an independence requirement by itself. A test result is `verified`
   only when its result channel **and** its test inputs/config are outside
   candidate-controlled code; otherwise it is `claimed`. Ordinary test/fixture
   edits stay R2 and invalidate the required test; startup hooks/config that can
   alter the result (`conftest.py`, `sitecustomize.py`, `.pth`, pytest config)
   are C0-C or invalidate the required test.
6. **Coverage honesty**: executed/observed/unobserved and raw/claimed/verified
   are first-class; incomplete never passes. Independence is a separate
   `verified|claimed` dimension.
7. **Root is policy, not per-change approval**: root signs rules/registries/
   C0; it does not approve every R1–R3.
8. **Epoch/freeze**: rotation or revocation invalidates old permits/approvals.
   Freeze pauses issuance/consumption and invalidates permits bound to an older
   `freeze_seq`; unfreeze does not bump the authority epoch but requires
   re-issuance. A stale checkpoint is `INCOMPLETE`/`FROZEN`.
9. **Append-only order**: ledger events are hash-chained; checkpoints are
   signed; truncation/reorder is detected relative to a pinned fresh checkpoint
   (an independent witness is target). Root and ledger checkpoint sequences are
   independent, but the root checkpoint’s `ledger_anchor` must match or precede
   the presented ledger checkpoint; the permit binds the ledger checkpoint
   digest as well as seq. The ledger proves order/inclusion, not completeness.
10. **Fail closed**: ambiguity, missing evidence, classification failure, or
    unverifiable signatures become DENY/INCOMPLETE/FREEZE, never PASS.
11. **Deterministic adjudication**: models may draft/attest; they never
    authorize.
12. **Standard proof**: ACA/EvidenceCollection use in-toto/DSSE/Sigstore;
    no private envelope where a standard exists. Until the public profile has
    schemas and executable vectors, it is a draft target, not a public contract.
13. **Author/operator separation**: R2+ excludes the author and any seat
    controlled by the same operator; R3 requires verified operator/trust-domain
    independence. Base admission does not yet enforce this, so R2+ is blocked
    until it does.
14. **Canonical object/state**: the landing object and state machine have one
    normative schema in `landing-authority.md`; subordinate pages reference it.

## 8. Actors and trust boundaries

| Actor | Produces | Authority | Never |
|---|---|---|---|
| Author/agent | change, intent, fixes | none | review own change at R2+, sign permit |
| CI | test reports, artifacts | none | authorize landing |
| Security workflow | scans, SBOM/AIBOM | none | self-approve |
| Independent verifier | provenance, verification result | none | issue permit |
| Evidence collector/policy | collection, policy decision | policy evaluation only | land |
| Reviewer seat | review attestation | quorum input | merge, forge another seat |
| Root | policy/spec/pins/grants/C0 | final policy sovereignty | approve every change |
| Merger | landing | consumes permit only | forge evidence/review |
| Ledger | order/consumption | none | authorize |
| Observer | records | none | mutate decision |
| Enterprise control plane | custody/retention/HA | operations only | hold root/policy/gate/verifier/merger/ledger/checkpoint/seat/reviewer private keys, or become a second consumer trust model |

Trust boundaries:

- PR-controlled workflows are untrusted for independence; their output is
  `claimed` unless verified by a main-controlled observer/verifier.
- The verifier runs outside the change’s control; signing keys are not in the
  test sandbox. Its result channel must be outside candidate-controlled code.
- Root keys are offline/human-held; ledger/seat keys are separate.
- The merger has landing authority, not evidence/review authority.
- Enterprise custody changes operations, not the invariants above. A managed
  GitHub App is an explicit vendor trust domain; Regulated deployments need a
  BYO App or consumer-controlled merger. The managed service must not hold
  authorization/landing-adjacent private keys.

## 9. Landing lifecycle

Observe:

```
propose → observe evidence → local trace/receipt → no permit → non-authoritative
```

Enforce:

The normative state machine is [landing authority §3](admission/landing-authority.md).
This page does not duplicate it. Its states are:

```
OBSERVED → RESERVED → VERIFIED → ADJUDICATED → PERMITTED
  → ACTIVE → QUEUED → REVERIFY → LANDING → LANDED → VERIFIED_LANDING
  → REVERTED / INVALIDATED / SUPERSEDED / FROZEN / EXPIRED / ABANDONED / CLOSED
  → INCIDENT / REVERT_PENDING / RECEIPT_PENDING / RECEIPTED / PARTIAL_LANDING
```

`CONSUMED` is the successful-consumption event inside `LANDING`, not a lease or
a terminal state; `LEASE_ACQUIRED`/`LEASE_EXPIRED` carry attempts. `LANDED`
is an observation, not success; `VERIFIED_LANDING` requires the landed tree and
member set to match the authorized candidate. A post-merge tree mismatch is
`INCIDENT`/`REVERT_PENDING`, never `FAILED`. A failed receipt is
`RECEIPT_PENDING`, not a successful landing.

Failure paths:

- stale base or changed candidate before merge → `INVALIDATED`/re-verify;
- missing/expired/conflicting evidence → `INCOMPLETE`; no permit;
- same owner/attempt/fence retry → idempotent; takeover only after lease
  deadline with `attempt+1`/higher fence; stale/foreign fence or a replay of a
  completed permit → `DENY` + incident;
- crash after `LEASE_ACQUIRED` → reconcile forge first; resume same permit if
  valid, new attempt/takeover after deadline, `ABANDONED` only if permit expired
  and not landed; landed match → `VERIFIED_LANDING`, mismatch → `INCIDENT`;
- crash after `CONSUMED` (forge confirmed) → `RECEIPT_PENDING`; retry receipt,
  never `ABANDONED`;
- root freeze/revocation/epoch change → `FROZEN`/`INVALIDATED`; re-verify;
- partial/batch landing → `PARTIAL_LANDING` incident; no silent success;
- verifier/root compromise → `FREEZE`; do not auto-recover;
- receipt failure after landing → `RECEIPT_PENDING`; retry idempotently.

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
  no direct merge bypass. `LEASE_ACQUIRED` carries attempt/owner/deadline/
  fencing token; `CONSUMED` is written after forge confirmation; a crash is
  reconciled against the forge, not retried blindly. The host must reject a
  stale fence or record weaker coverage.
- Errors: stale/missing candidate, host conflict, merge refused, landed-tree
  mismatch after merge (incident, not success).
- First adapter: GitHub. GitLab target. Gerrit gap. Merge-queue prewarm is
  target, not live.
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
- Output: EvidenceCollection and a verifier-signed EvidenceSummary with
  `summary_result: PASS|BLOCKED|INCOMPLETE` (mapped to gate verdict; not a
  separate `COMPLETE` enum).
- Invariants: subject binding, no missing/expired/conflicting required items,
  no self-graded independence.
- Errors: unsigned vendor claim, duplicate conflict, expired policy/evidence,
  below-required-trust signer.
- Detail: [evidence collection](verification/evidence-collection.md).

### 10.4 Verifier and provenance

Independent execution and signed provenance for the verifier run.

- Input: candidate tree, policy, evidence references.
- Output: verification result, SLSA provenance, coverage statement.
- Invariants: no signing key in the test sandbox; provenance binds inputs,
  builder, workflow, runner image; verifier identity is separate from author.
- Errors: unavailable verifier, provenance mismatch, unobserved required stage,
  result channel inside candidate-controlled code.
- Current gap: the main verifier can run candidate code in the same interpreter
  that writes PASS, and test/config files are not yet base-pinned; provenance
  may be valid while the test report remains `claimed`. R2+ required tests are
  not unblocked until result-channel and test-input isolation exist.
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
- Permit TTL is capped by the earliest of policy expiry, root manifest/checkpoint
  freshness, ledger checkpoint freshness, evidence/provenance expiry,
  seat-registry validity, C0 approval expiry, and the permit TTL. The 600s cap is
  current behavior. A queue wait may atomically `SUPERSEDED`-reissue only when
  candidate/evidence/policy are unchanged and the permit is unexpired. Expired
  evidence/provenance is `INCOMPLETE`/`REVERIFY`; an expired permit is
  `EXPIRED` and needs re-verification; a candidate/evidence change is a new
  object. `ACTIVE` binds the new permit digest.
- Current status: v0.2 is implemented as an opt-in path; v0.1 remains the
  default. That gap must not be described as full default enforcement.
- Detail: [permit signing](permits/permit-signing.md).

### 10.6 Ledger

Append-only consumption/landing order with signed checkpoints/events.

- Input: lease acquisition, forge-confirmed landing result, evidence digests.
- Output: events, checkpoint, ledger receipt.
- Invariants: hash chain, monotonic seq, prev binding, truncation/reorder
  detection relative to a pinned fresh checkpoint (independent witness target);
  root checkpoint `ledger_anchor` checked; permit binds checkpoint seq+digest;
  checkpoint signature; event signatures optional but authoritative when
  trusted keys are configured.
- A permit authorizes one eventual landing but may have bounded lease attempts:
  `LEASE_ACQUIRED`/`LEASE_RENEWED` carry `(landing_object_id, slot, attempt,
  owner, deadline, fencing_token)`; a takeover increments attempt and fence.
  `CONSUMED` is written only after forge confirmation of merge (or
  reconciliation confirms landed), not at the first attempt. A conflict first
  reconciles the forge; `LANDED`/`VERIFIED_LANDING`, `ABANDONED`, and `INCIDENT`
  are distinct outcomes.
- Errors: gap, replay, stale fencing token, duplicate terminal event, invalid
  signature, checkpoint/anchor mismatch, landed-tree mismatch.
- Current status: local permit records/checkpoints and optional merge-event
  signatures are implemented; root-pinned production key, default merger
  signing, persistent lease/fencing, and post-merge reconcile remain target.
- Detail: [ledger](permits/ledger.md).

### 10.7 Root lifecycle

Policy sovereign and trust anchor lifecycle.

- Input: root ceremony, policy/spec/pins, seat registry, grants.
- Output: root manifest, checkpoints, approvals, rotation/revocation/freeze.
- Invariants: profiles/thresholds, offline/human custody, epoch propagation,
  successor/rotation/revocation explicit; R1/R2 need no per-change root; R3
  needs a valid standing grant, otherwise per-change root or block.
- Errors: root unavailable, stale checkpoint, revoked epoch, freeze.
- Current status: historical single Ed25519 root with no active private key;
  rotation/revocation/freeze runtime remains a target gap. ADR 0046 is an
  accepted design, implementation none; ADR 0037 bootstrap is current.
- Detail: [root lifecycle](authority/root-manifest-lifecycle.md).

### 10.8 Seat registry

Registered review identities, roles, keys, independence, expiry.

- Input: root-signed registry, seat keys/workloads, role mapping.
- Output: valid seats, quorum eligibility, offline cache with digest/epoch.
- Invariants: distinct keys, role constraints, no duplicate seat, independence
  provenance, expiry tied to root/checkpoint.
- Errors: unregistered/expired seat, duplicate identity, claimed-only
  independence where verified is required, revoked seat.
- Detail: [seat registry](admission/seat-registry.md).

### 10.9 Review attestation

A seat’s decision over the exact subject.

- Input: subject, seat/role, reviewed diff, scope, method, decision.
- Output: signed attestation (human or agent), findings/coverage.
- Invariants: R2+ cannot review own change and excludes author/same operator;
  exact subject; role/scope; nonce/epoch; R3 independence verified. R3 review
  binds the candidate tree, or the page must require a delta attestation when
  head_tree != candidate_tree.
- Errors: stale subject, author/operator conflict, invalid key, role mismatch,
  duplicate seat.
- Current gap: the base admission path is author-agnostic; R3 binds head tree.
  R2+ is blocked until target author/candidate binding exists.
- Detail: [reviewer onboarding](admission/reviewer-onboarding.md),
  [role contract](admission/role-contract.md).

### 10.10 Merger

Consumes permit and lands; no authority to create evidence/review.

- Input: active permit/lease (not a post-merge `CONSUMED`), candidate tree, host
  state.
- Output: landing, landed-tree receipt, ledger event; `CONSUMED` is written
  after forge confirmation.
- Invariants: permit single-use; candidate/live tree match; no self-approval;
  fail closed.
- Errors: permit missing/expired/replayed, candidate mismatch, host conflict.
- Detail: [merger identity](permits/merger-identity.md).

### 10.11 Receipt and ACA

Public proof of authorization and coverage.

- Input: permit, policy, evidence collection, quorum, root/epoch, landing.
- Output: DecisionReceipt (pre-landing verdict/coverage) and LandingReceipt
  (post-landing landed tree/members/consumption), plus ACA observation predicate.
- Invariants: ACA never authorizes; receipts state what is not proven; digest
  chain; no secret leakage. DecisionReceipt binds landing object/evidence/root/checkpoint/freeze/ledger
  checkpoint/verdict/coverage (not a permit); the permit binds
  `decision_receipt_digest`; LandingReceipt binds decision receipt + landed
  tree/members/consumption/ledger checkpoint. Both use a DSSE envelope in the target profile.
- Errors: missing coverage, inconsistent digest, unverifiable signature.
- Current status: v0.1 receipt is detached, has no signature/coverage and merges
  decision/landing; it is not the target public audit object.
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
- Invariants: no second consumer trust model; no root-key takeover; tenant
  isolation; same schemas/invariants; no authorization/landing-adjacent private
  keys. A Managed App is an explicit vendor trust domain; Regulated uses BYO App
  or a consumer-controlled merger.
- Errors: custody unavailable, tenant boundary violation, retention conflict.
- Detail: [control plane service](control-plane/final-control-plane-service.md).

## 11. Failure and recovery model

| Failure | Detection | Verdict / state | Recovery |
|---|---|---|---|
| Stale base | live base ≠ permit base | DENY/INVALIDATED | re-verify/rebind |
| Rebase/squash before merge | candidate tree ≠ authorized tree | DENY/INVALIDATED | re-verify |
| Landed tree ≠ candidate | forge landed result | INCIDENT/REVERT_PENDING | do not write FAILED; revert or new admitted change |
| Idempotent retry | same owner/attempt/fence (even after CONSUMED) | continue | return recorded result; no new consume |
| Takeover | lease deadline passed, attempt+1/higher fence | continue | one owner; forge rejects stale fence |
| Stale/foreign replay | old fence or other owner | DENY + incident | investigate; no new permit during incident |
| Completed permit replay | new attempt/second consume on an already consumed/landed permit | DENY + incident | new change only |
| Crash after LEASE_ACQUIRED | ledger has lease, forge unknown | reconcile | resume/new attempt/ABANDONED/VERIFIED_LANDING/INCIDENT |
| Crash after CONSUMED | forge confirmed, receipt missing | RECEIPT_PENDING | retry receipt; never ABANDONED |
| Forged check/evidence | producer/signature/subject mismatch | INCOMPLETE/DENY | re-produce by trusted source |
| Self-graded test result | result channel inside candidate code | INCOMPLETE/claimed | isolate result channel or remove required type |
| Missing evidence | required type absent | INCOMPLETE | produce required evidence |
| Expired evidence | expiry < now | INCOMPLETE | refresh |
| Conflicting evidence | duplicate/type conflict | INCOMPLETE | resolve; no majority vote |
| Duplicate seat | same identity/key counted twice | INCOMPLETE | distinct seat |
| Author/same-operator seat | R2+ target conflict | INCOMPLETE | independent operator/seat |
| Non-independent R3 seat | registry says same operator | INCOMPLETE | verified independent seat |
| Reviewer compromised | revocation/incident | FREEZE | revoke/re-review |
| Verifier compromised | provenance/attestation failure | FREEZE | revoke/re-verify |
| Root freeze | root checkpoint/freeze record | FROZEN/DENY | wait for root-signed unfreeze/new freeze_seq |
| Root rotation/revocation | epoch mismatch | INVALIDATED | re-issue under new epoch |
| Key loss | no valid signer | INCOMPLETE/FREEZE | recovery ceremony |
| Partial/batch landing | host result mismatch | PARTIAL_LANDING/INCIDENT | reconcile, no silent success |
| Receipt failure after landing | no signed receipt | RECEIPT_PENDING | retry idempotently |
| Ledger truncation/reorder | seq/prev/checkpoint/anchor mismatch | FREEZE | restore/incident |
| Root compromise | external signal, not gate-detectable | FREEZE/incident | external recovery; do not auto-rotate |
| Break-glass | explicit root action | ALLOW with incident | post-hoc review/freeze |

Ambiguity is never PASS. Recovery must be explicit, auditable, and bound to a new
epoch/permit where applicable.

## 12. Deployment and editions

Modes:

- **Demo**: local, ephemeral test keys, no root, non-authoritative.
- **Observe**: real repo, evidence/trace feedback, no permit/authority.
- **Shadow**: observe on a real PR; never publishes a `change-harness/verdict`
  success and never becomes required.
- **Enforce**: root-backed exact landing; required for merge authority.

Editions (target/current):

- **OSS**: target complete single-deployment proof; self-hosted root; GitHub
  enforce; local UI/CLI; R1–R3/C0 defined. Current live ceiling is R0-preview,
  single-tenant; R1+ is blocked.
- **Enterprise**: target same proof model with managed custody/HSM/KMS, HA,
  multi-tenant control plane, retention/compliance/export, SLA/support. Managed
  custody does not hold root or authorization/landing-adjacent private keys; a
  managed App is a declared vendor trust domain.

Hosts: GitHub first (App/checks/merge queue when the host supports it). Private
GitLab and Gerrit adapters are part of the host-adapter target; GitLab/Gerrit
host-specific coverage claims require their own tests. `LandingPort` is
provider-neutral.

Root profiles: Basic/Standard/Regulated defaults, with the security threshold
raised, never lowered, by deployment policy. Basic must not claim separation of
powers if gate/verifier/merger/ledger share one key. R2+ needs at least Standard
in `multi-custodian` deployments; `multi-custodian` C0 requires Standard or
Regulated. `single-owner` uses an explicitly risk-accepted owner root approval
and claims no independent separation; it is not evidence for a threshold or
Regulated claim. Enterprise managed keys never become the consumer’s root.

## 13. Latency and bottleneck controls

Machine-only p95 targets (evidence start → verdict, excluding reviewer/root
wait):

| Risk | Machine-only p95 | End-to-end target |
|---|---|---|
| R1 | ≤ 2 minutes | same; one seat |
| R2 | ≤ 10 minutes | includes two-seat wait; measure separately |
| R3 | ≤ 30 minutes | includes independent/security seat wait |
| C0 | human-bound | no automated SLO |

Rules:

- publish machine-only and end-to-end p95 separately; never hide reviewer/root
  wait in the machine-only number;
- permit TTL must cover the remaining root/checkpoint/evidence freshness plus
  the queue wait; if not, re-issue at `ACTIVE` or block; a 600s permit must not
  be used behind a 10–30 minute queue;
- permit issuance is at queue activation or uses a bounded renewal; a re-issue
  atomically marks the old permit `SUPERSEDED` and binds the new permit digest
  at activation only when candidate/evidence/policy are unchanged. A
  candidate/evidence change is `REVERIFY` and a new landing object; expired
  evidence/provenance is `INCOMPLETE`, not a reissue; an expired permit is
  `EXPIRED` and needs re-verification. Base/candidate churn is a documented
  assumption, not hidden from SLOs;
- C0 availability is a human/root duty-roster problem; it cannot be solved by
  weakening evidence.

Controls:

- parallel evidence collection;
- reuse by exact base/candidate/policy;
- candidate/merge-queue prewarm (target, not live);
- fail-fast with actionable missing/expired reasons;
- local preflight for authors, authoritative verifier still independent;
- one verifier run can attest multiple facts;
- risk-tiered evidence; no R3 checks on R1;
- no manual evidence JSON; no duplicate scans;
- observe/shadow first, enforce only where policy requires.

Bottleneck metrics: verifier queue time, independent-seat availability, C0 root
latency, INCOMPLETE rate, evidence collection time, reviewer attestation intake.
High-risk paths may be slower by design; they must not silently lower evidence
to hit a budget.

## 14. Assurance and standards

**Draft target public profile**, not yet a public contract: **ACA +
EvidenceCollection**, using in-toto/DSSE/Sigstore. Permit/RootManifest/
RootCheckpoint remain internal authorization objects; DecisionReceipt/
LandingReceipt are public audit objects. ACA is an observation predicate, not a
receipt and not authorization.

Object boundary:

| Object | Mode | Public? | Role | Current status |
|---|---|---|---|---|
| ACA | observe | draft | observation predicate | target; no public schema/vector yet |
| EvidenceCollection | enforce | draft | evidence set | target |
| EvidencePolicy / EvidenceSummary | enforce | draft | rules / summary | target |
| Permit | enforce | internal | sole authorization | v0.1 live; v0.2 opt-in |
| RootManifest / RootCheckpoint | root | internal | trust anchor/freshness | target; single-key current |
| DecisionReceipt / LandingReceipt | audit | draft | proof record | v0.1 not coverage/signature complete |

Required-type mapping (draft):

| Policy required type | Item kind | Item `type` |
|---|---|---|
| `verifier_provenance` | verifier | `https://slsa.dev/provenance/v1` |
| `test` | test | `change-harness/test-report/v1` |
| `policy_decision` | policy | `change-harness/policy-decision/v1` |
| `dependency_scan` | scan | `change-harness/dependency-scan/v1` |
| `review_attestation` | review | `change-harness/review-attestation/v1` |
| `sbom` | scan | CycloneDX or SPDX |
| `aibom` | scan | `change-harness/aibom/v1` |

A policy may add types; the mapping must be published before an external
producer can be expected to satisfy it.

Before calling this a public profile, the following must exist:

1. `spec/public/profile.md` naming payload types, schema `$id`s, canonical
   fields, and exclusions; v1 is published, with the design source at
   [public evidence profile](verification/public-profile.md);
2. versioned JSON Schemas for ACA and EvidenceCollection (then Policy/Summary/
   Receipt);
3. DSSE/in-toto envelope rules and a `VerificationBundle` with root/checkpoint/
   revocation/keys;
4. executable positive and negative vectors, not placeholder tables;
5. one external producer and one external consumer passing the vectors.

Assurance gates:

1. independent security/distributed-systems review of ADR 0045–0048 and this
   contract;
2. versioned schemas + executable conformance vectors, including negative cases;
3. an external producer and consumer passing the vectors;
4. a formal model of landing/permit/ledger/root properties; a bounded
   executable model now exists at
   [formal/landing-model.md](verification/formal/landing-model.md), with TLA+/
   independent review still target;
5. an adversarial benchmark against documented baselines;
6. a neutral-home decision for the ACA profile.

Current status: internal design is strong; external review/formal/benchmark and
external implementation are not done. The ledger event signature has a
cross-language conformance vector; that is evidence of canonicalization, not
external interoperability. The v0.1 receipt is not the target public audit
object. Do not use “advanced”, “industry-leading”, “public contract”, or
“conforms” publicly before the gates.

## 15. Traceability matrix

| Pain / claim | Principle | Invariant | Modules | Evidence / vector | Decision |
|---|---|---|---|---|---|
| Approval is prose | exact authority | I1–I4 | permit, landing, evidence | stale/rebase/replay vectors | D2, D43 |
| Approved object ≠ landed object | authorize the object | I1–I3 | LandingPort, permit, merger | candidate-tree mismatch | D29–D31 |
| Evidence grades own homework | independent evidence + isolated result channel | I5–I6 | verifier, evidence | forged-check/negative vectors | D18–D20, D44, D50 |
| Authority is conflated | separation of powers + author exclusion | I7–I8, I11, I13 | root, seats, merger | seat/quorum tests | D33–D37, D45, D51 |
| Decision evaporates | replayable proof | I9 | ledger, receipts | chain/checkpoint vectors | D10, D14 |
| Per-PR burden | automation/latency | I10, §13 | CI, collector, verifier | p95/INCOMPLETE metrics | D46 |
| Developer first minute | local exact-landing | §2.3 | CLI/UI, demo | demo acceptance | D49 |
| Interoperability | standard proof (draft until schemas/vectors) | I12 | ACA/collection | external producer/consumer | D43, D6, D8 |
| Enterprise scale | same proof, ops | §2.4 | control plane | tenant/custody tests | D48 |

## 16. Open, deferred, and not-live

Recommended/external decisions:

- D6: neutral home/namespace for ACA; the ACA/EvidenceCollection object choice
  is decided, but the public profile is draft until schemas/vectors exist.
- D8: first external producer/consumer; candidates only, no interop claim yet.
- D16: managed/BYOK custody details; Enterprise boundary is decided.
- D38: reviewer setup primary path (UI vs TUI); agent seats are decided.

Deferred:

- D3 permit budgets/constraints;
- D21 required SLSA level/hardware measurement;
- D34 trust-domain/credential source (OIDC now; SPIFFE/VC/DID later).

Blocked:

- D5 public “constitutional” claim until root ceremony, C0 drill, and approval.

C0 implementation status (design contract view):

- The shipped self-policy now selects `c0_profile: single-owner`; the
  `c0_approval` 2/2 thresholds remain available for the `multi-custodian`
  profile and for fail-closed validation.
- Target and landed pieces include the C0 approval binding/routing, durable
  nonce store, legacy `c0_delegation` rejection, the C0-Critical manifest
  validator, and the single-owner owner-signed root-approval path.
- Live status, root custody, ruleset enforcement, and protection evidence are
  recorded by operations runbooks and program status; this design contract does
  not claim live C0 or live R1+.

Not live (design target):

- R1/R2/R3 live routing; the current live ceiling is R0-preview, and R1+ is
  blocked by the missing registry/admission variables. R0-preview is the
  adoption Tier 3 preview, not a general authority class.
- v0.2 candidate-tree default enforcement; v0.1 still uses the head tree.
- root-pinned merge-ledger key, default merger signing, persistent lease/
  fencing, and post-merge reconcile.
- root rotation/revocation/freeze runtime; historical single-key root, ADR 0046
  accepted design (implementation none), ADR 0037 bootstrap current.
- live root-signed seat registry; R2+ author/operator exclusion; R3 verified
  trust-domain independence; R3 review candidate binding.
- C0 profile paths: `single-owner` uses owner-signed root approval verified by
  the verdict; `multi-custodian` uses per-change root + two C0-scoped seats and
  remains optional/non-live. C0 standing grants are rejected in both profiles.
- EvidenceCollection/EvidencePolicy and verifier provenance enforcement;
  isolated test result channel and base-controlled test/config inputs;
  per-type max-age/coverage.
- DecisionReceipt/LandingReceipt v1 coverage/signature; public receipt schema.
- local `ch demo` first-value workflow; the current command is a scaffold.
- draft public profile schemas/vectors; independent external review/formal
  model/conformance/benchmark.
- Enterprise managed custody/HA/multi-tenant/compliance/SLA; managed custody
  key boundary; air-gapped profile.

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
