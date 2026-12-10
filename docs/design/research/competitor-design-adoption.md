# Competitor design adoption: local evidence, receipts, hooks, and policy loop

Status: **reviewed target design**, 2026-12-10. Not current enforcement. Base:
`origin/main` at `eb34c6e`. Sources: [2026-12-10 competitor teardown](../../reports/audits/2026-12-10-competitor-teardown.md),
[prior art](prior-art.md), [upstream adoption](upstream-adoption.md),
[OSS integration backlog](oss-integration-backlog.md).

This document converts the six-competitor teardown (Chainloop, Microsoft AGT,
Skylos, Bernstein, Cordum, git-ai) into design decisions for Change Harness. It
is deliberately about design and source reuse, not about closing the current
implementation gaps.

## 1. Verdict

The exact-tree, role-separated, human-root admission model remains the product's
moat. None of the three competitors has it. The design gap is elsewhere:

1. **The first value is too far away.** Chainloop and Skylos win the first
   minute with local policy/trace and local hooks; Change Harness asks for Apps,
   secrets, and a root before the first useful output.
2. **Evidence capture is missing at the agent boundary.** Chainloop captures
   sessions from six agents; Skylos blocks in a live Claude Code session. Change
   Harness only sees the PR after the fact.
3. **The decision is not a first-class, replayable object.** Skylos' `done`
   receipt and AGT's audit entries are better UX than a prose verdict. Change
   Harness needs a signed, stable receipt with per-check status.
4. **The policy author has no local loop.** Chainloop's `policy develop
   init/lint/eval` and AGT's `lint-policy` are the right verbs; Change Harness
   has OPA only as a shadow.
5. **The standards story is incomplete.** Using in-toto/SLSA/Sigstore is good;
   defining an Agent Change Attestation predicate and AIBOM mapping is the
   influence lever.

Design principle: **borrow the adoption surface, not the scope.** Chainloop's
provenance, AGT's policy/identity vocabulary, and Skylos' developer experience
are inputs. Change Harness stays the authorization layer for the exact tree.

## 2. Two modes: observe and enforce

The single most important design correction is to make the trust boundary
explicit instead of pretending local evidence is a permit.

| Mode | Purpose | Evidence | Can allow a merge? | Requires |
|---|---|---|---|---|
| **Observe** | first run, shadow, local trace, policy development | unsigned in-toto statement + local observation receipt | **No** | no account, no App, no root |
| **Enforce** | exact-tree admission | signed evidence bundle, signed permit, exact-tree binding, reviewer/root quorum | **Yes** | App/identity, root, signing key, ledger |

Rules:

- `observe` may return `pass`, `block`, or `incomplete` for the developer, but
  the result is **observation** and never consumes a permit.
- `incomplete` is never displayed as `pass`. Missing session, missing test
  evidence, unreadable material, or a failed transcript copy produces
  `incomplete` with a reason.
- `enforce` is the only mode that can produce a permit; it requires signed
  evidence, exact-tree binding, and a consumed ledger slot.
- Observe and enforce may share check code, but **not the evidence/trust path**.
  They use distinct schemas/predicates and distinct commands. Enforce never
  reads unsigned local observe artifacts, commit trailers, hook events, or
  `.git/change-harness/` files. A forged local PASS is denied by a negative test.
- Every receipt states coverage: `executed/observed/unobserved` for activity and
  `verified/claimed/unverified` for authority (reviewer independence, identity,
  policy, evidence). Missing required coverage is `incomplete`.

This mirrors Chainloop's local/control-plane split and Skylos' local gate, while
preserving Change Harness' authority model.

## 3. Source reuse register

The repository's upstream rules already require a pin, manifest, conformance,
license decision, fallback/exit, and evidence binding (`upstream-adoption.md`,
ADR 0003/0011). The table below records what is worth reusing and **how**.

| Source (license) | Files / modules worth studying | Reuse mode | Why | Guardrail |
|---|---|---|---|---|
| Chainloop `app/cli/internal/trace` (Apache-2.0) | provider hooks for Claude/Cursor/OpenCode/Pi/Codex/Copilot; transcript parsing; line attribution; redaction | **Port patterns / interface adapter** | Best agent-session coverage and commit-trailer model | Do not vendor the Go control plane; keep a versioned `TraceProvider` adapter; missing session => `incomplete` |
| Chainloop `pkg/attestation` (Apache-2.0) | in-toto v1 statement shape, `git.head` subject, material annotations | **Adopt format, not code** | Already close to in-toto/SLSA | Use in-toto libraries; keep predicate versioned |
| Chainloop `pkg/policies` (Apache-2.0) | Rego/WASM policy wrapper, `extends`, policy inputs, material kinds | **Adapt design** | Proven policy developer loop | OPA remains the authority; do not copy the Go wrapper |
| Chainloop `trace run --local` (Apache-2.0) | local-session storage, no login, commit trailer | **Port design** | The zero-credential wedge | Local evidence unsigned; `traceRequired` must fail closed |
| Skylos `skylos/done/receipt.py` (Apache-2.0) | receipt schema, status `pass/fail/incomplete`, per-check evidence, history | **Adapt schema with attribution** | Best decision UX | Add identity, policy digest, permit id, landed tree, and a detached signature bundle (no embedded signature) |
| Skylos `skylos/cicd/approval.py` (Apache-2.0) | veto classes (`tests_weakened`, `ci_weakened`, `secret_added`, ...), base-owned settings | **Adopt taxonomy with attribution** | Strong default risk policy | Map each class to Change Harness risk/quorum; no silent bypass |
| Skylos `skylos/agents` (Apache-2.0) | Claude/Codex/Cursor hook configs; pre-read/pre-bash/pre-edit/stop; portable no-op fallback; doctor self-test | **Port patterns; optional CLI adapter** | Proven in a live agent session | Capture-only by default; block only C0 paths in enforce mode; do not duplicate secret/package scanners |
| Skylos test-tampering / fake-import / CI-weakening detectors (Apache-2.0) | AST checks and rule IDs | **Interface adapter first; selective port** | High-value AI-code risks | Keep rule IDs stable; confidence labels; incomplete never passes |
| Microsoft AGT `agentmesh/governance/approval.py` (MIT) | `ApprovalHandler`, auto-reject, callback, timeout | **Adapt small module** | Clean approval abstraction | Bind approver identity/tree; no ignored config |
| Microsoft AGT `agentmesh/governance/audit.py` (MIT) | Merkle audit chain, inclusion proofs, anchoring threat model | **Adapt design** | Ledger vocabulary | Change Harness signs events; add external anchor; do not treat chain as completeness proof |
| Microsoft AGT `agentmesh/governance/policy.py` (MIT) | priority, conflict strategy, actions, backends (OPA/Cedar) | **Adopt vocabulary, not parser** | Useful rule semantics | OPA/CEL authority; generate schema/validator from one source |
| Microsoft AGT identity specs (MIT) | Ed25519/JWK/key-id, sponsor/delegation vocabulary | **Borrow vocabulary only** | Agent identity vocabulary; no DID/VC/SPIFFE runtime | Use OIDC/certificate constraints in v0.1; external register rejects full VC/DID/SPIFFE |
| Bernstein `core/security/receipts`, `core/verify`, `core/lineage` (Apache-2.0) | signed run receipt, offline verify, coverage-gap receipt, lineage spine | **Adopt design/UX; adapter for receipts** | Best epistemic honesty and zero-key demo | Use DSSE/Sigstore, not Bernstein's custom envelope; no orchestration scope |
| Bernstein ADR-012/017 (Apache-2.0) | governed vs observed, coverage gap, model-drafts-human-signs | **Adopt principles** | Direct upgrade to our receipt philosophy | Do not claim coverage we did not observe |
| Cordum `core/execgrant`, `core/policysign`, `DESIGN.md` (BUSL-1.1) | budgeted job contract, policy constraints, signed grants, audit chain, pointer state | **Design only; no code or close paraphrase** | Contract/approval vocabulary | BUSL-1.1 is not compatible with copying; interface/design only |
| git-ai `specs/git_ai_standard_v3.0.0.md`, `src/authorship` (Apache-2.0) | Git Notes attribution, sessions/prompts, line ranges, redaction | **Adopt standard; adapter for notes** | Portable line attribution, no workflow change | Notes are unsigned/observed; never authority |
| in-toto / DSSE / Sigstore / SLSA / OPA / TUF | statement, envelope, signing, bundles, policy, root metadata | **Use libraries/specs** | Standards and existing implementations | No novel formats where a standard exists |

### Exact source-reuse decisions

| Candidate | Decision | Exact scope | Why |
|---|---|---|---|
| Chainloop `app/cli/internal/trace/{claude,codex,cursor,opencode,pi,copilot}` | **Adapter first; port only hook config templates** | `hooks.go`, `parse.go`, `session.go` patterns; no Go vendoring | The trace provider is large, provider-specific, and moving; a pinned CLI adapter gives the evidence without a fork |
| Chainloop `pkg/attestation/crafter/materials/chainloop_ai_coding_session.go` | **Adopt format** | in-toto material type, annotations, redaction metadata | Format is stable; code is Go and control-plane coupled |
| Chainloop `pkg/policies` | **Design only** | Rego/WASM wrapper, `extends`, policy inputs | OPA is the authority; do not copy the Go policy service |
| Skylos `skylos/done/receipt.py` | **Adapt schema with attribution** | schema constants, validation, `write_receipt`/`read_receipt`, verdict/status shape | Small, stable, Apache-2.0; directly improves decision UX |
| Skylos `skylos/cicd/approval.py` | **Adopt taxonomy with attribution** | veto classes and base-owned settings | High-value default policy; no need to copy the analyzer |
| Skylos `skylos/commands/{hook_cmd,install_hooks_cmd,hook_agent_configs,doctor_hooks}.py` | **Port hook protocol/config; adapter for checks** | hook event names, payload mapping, install/uninstall, doctor self-test | Hook UX is proven; the analyzers are too large and fast-moving to vendor |
| Skylos test-tampering / fake-import / CI-weakening rules | **Adapter first; selective port** | rule IDs and AST checks that are small and stable | High-value evidence; avoid coupling to the full Skylos engine |
| AGT `agentmesh/governance/approval.py` | **Adapt small module** | `ApprovalHandler`, auto-reject, callback, timeout | ~200 lines, MIT, clean abstraction; easy to align with our identity/tree binding |
| AGT `agentmesh/governance/audit.py` | **Adapt design, not vendor** | Merkle chain, inclusion proof, anchoring threat model | Our ledger needs signatures/anchoring; a direct copy brings AGT's quality issues |
| AGT `agentmesh/governance/policy.py` | **Vocabulary only** | priority, conflict strategy, actions, backends | Hand-rolled expression parser is not the authority; OPA/CEL is |
| AGT identity modules | **Borrow vocabulary only** | Ed25519/JWK/key-id + delegation vocabulary | No DID/VC/SPIFFE runtime; OIDC is the v0.1 identity path |
| Bernstein receipt/verify/coverage (Apache-2.0) | **Adopt design; adapter** | receipt UX, offline verify, coverage statement | Custom envelope and orchestration scope are not a base |
| Cordum contracts/grants/audit (BUSL-1.1) | **Design only** | budget/constraint vocabulary, approval state machine, pointer evidence | License forbids copying; no close paraphrase |
| git-ai standard v3 (Apache-2.0) | **Adopt standard; adapter** | `refs/notes/ai`, `authorship/3.0.0`, session/prompt metadata | Notes are unsigned; use as observed material |

**License and attribution.** Chainloop, Skylos, Bernstein, and git-ai are
Apache-2.0; AGT is MIT; **Cordum is BUSL-1.1 and is design-only, no code or close
paraphrase**. Any copied file must retain its copyright/license header, be listed
in `integrations/<name>.json` and the pin registry, and carry a modification
note. Copied code that reaches a C0 path needs the root-approved ADR and
conformance fixtures.

### Standards / provenance sources (wave 3)

| Source (license) | Design adopted | Reuse mode | Guardrail |
|---|---|---|---|
| TUF specification (public spec; no license file) / python-tuf (MIT OR Apache-2.0) | Root metadata roles/thresholds, version/expiry, two-sided rotation, revocation, freeze/rollback | **Model only**; no TUF runtime and no spec prose copying without legal review | RootManifest in [root-lifecycle](../authority/root-manifest-lifecycle.md); ADR 0046; no full snapshot/targets claim |
| Tekton Chains (Apache-2.0) | Observer-style verifier-run provenance: SLSA v1 buildDefinition/runDetails, builder id, resolved dependencies, byproducts, signing/storage ports | **Model only**; emit from the Change Harness runner | No Kubernetes/Tekton dependency; [verifier-provenance](../verification/verifier-provenance.md); ADR 0047 |
| in-toto Witness (Apache-2.0) | Signed EvidencePolicy, functionary mapping, artifact consistency, Rego `deny`, expiry, attestation collection | **Model/interface**; consume DSSE collections | No Witness dependency; `artifactsFrom`/step graph is not implemented in v0.1; [evidence-collection](../verification/evidence-collection.md); ADR 0048 |

### Direct source reuse rules

- **No copy into a C0 path without an ADR and root approval.** Gate, verifier,
  permit, evidence schema, workflows, and policy are C0.
- **Prefer an adapter over a fork.** Chainloop and Skylos are moving targets;
  a CLI/JSON adapter with a pinned version and recorded fixtures is cheaper and
  safer than vendoring their engines.
- **Vendor only small, stable, license-compatible primitives.** If a module is
  copied, record source repo, commit, license, files, modifications, attribution,
  and update policy in `integrations/<name>.json` and the pin registry.
- **No vendor is a trust root.** Third-party findings and receipts enter as
  evidence with a trust level; they never become the authority.

## 4. Contracts to add

### 4.1 `TraceProvider`

A small interface for agent-session capture:

```
TraceProvider:
  id: claude-code | codex | cursor | opencode | copilot | ...
  install_hooks(repo, mode): observe | enforce
  uninstall_hooks(repo)
  on_session_start(event) -> TraceSession
  on_tool_use(event) -> TraceEvent
  on_session_end(event) -> SessionMaterial
  capabilities() -> {transcript, tool_calls, line_attribution, cost, redaction, ...}
```

Requirements:

- Missing transcript/session => `incomplete`, never empty success.
- Redaction metadata and rule-set version are part of the material.
- Commit trailer records session IDs; the receipt binds them to the tree.
- Hooks degrade to no-op only when the tool is unavailable, not when a check
  fails.

### 4.2 Split objects: evidence, review, permit, decision, landing

A single receipt, even with a detached signature, must not be merge authority. Split the objects and link
them by digest:

| Object | Signed by | Purpose | Authorizes merge? |
|---|---|---|---|
| **EvidenceEnvelope** | collector/verifier | in-toto/DSSE evidence for tests, policy, scans | No |
| **ReviewAttestation** | reviewer seat key | seat, identity, repo/change, base/head/tree, policy digest, nonce, expiry | No (input to quorum) |
| **ACA** | collector/agent adapter | observation of agent/session/provenance; never authoritative | No |
| **Permit** | gate/root-authorized signer | single-use authorization for the landing object | **Yes** |
| **DecisionReceipt** | gate (detached bundle) | what was checked, coverage, verdict, evidence-set digest, permit digest | No (records the decision) |
| **LandingReceipt** | merger/observer (names detached permit bundle) | landed commit/tree, permit id, ledger seq/anchor, `permit_bundle_digest` | No (records the landing) |

`DecisionReceipt` shape:

```
schema: change-harness.decision/v1
mode: observe | enforce            # enforce receipts name a detached bundle; observe are unsigned
repo, change_ref
base: {commit, tree}
head: {commit, tree}
candidate_tree: {tree, strategy} | null
policy: {digest, engine, version, gates_lock_digest, trust_root_digest}
coverage: {
  activity: {executed[], observed[], unobserved[]},
  authority: {verified[], claimed[], unverified[]},
  incomplete_reasons[]
}
checks: [{id, rule, mode: block|advise, status: pass|fail|incomplete,
          required: bool, evidence_digest, findings[]}]
evidence: [{kind, digest, trust: raw|claimed|verified, source}]
identity: {agent, reviewer_seats, adjudicator, merger}
root_manifest_digest, epoch
root_checkpoint_seq, root_checkpoint_digest, root_checkpoint_state
ledger_checkpoint_seq
verifier_provenance_digest: ... | null
evidence_collection_digest, evidence_summary_digest
seat_registry_digest, seat_registry_version, seat_registry_epoch
landing_object_id: ... | null
permit_id: ... | null
ledger: {seq, anchor} | null
evidence_expires_at, provenance_expires_at
issued_at, expires_at, nonce
policy_decision: allow | deny | escalate
verdict: PASS | BLOCKED | INCOMPLETE
signature_bundle: {digest, media_type} | null
signatures: []            # ADR 0020: no embedded signature
authorizes_merge: false   # a receipt is never a permit
```

Rules:

- `INCOMPLETE` never allows; expired evidence is `INCOMPLETE`.
- Observe receipts have `signature_bundle: null`, `mode: observe`,
  `authorizes_merge: false`, and no `permit_id`.
- Enforce receipts name a detached signature bundle, include `permit_id`,
  `candidate_tree`, `ledger.seq`, and `expires_at`. They do not embed a
  signature (ADR 0020).
- Receipts never carry a permit; the permit references the receipt/evidence
  digest. A consumer must never treat `verdict: PASS` as authority without a
  separately verified permit.
- Missing `repo`, `change_ref`, signer key id/identity, policy digest, coverage,
  nonce, epoch, expiry, or detached bundle is a schema failure, not a default.

### 4.3 `AgentChangeAttestation` (ACA) and `LandingReceipt`

ACA is an **observation** predicate. It never authorizes and never contains a
permit. Split pre-merge and post-merge:

**ACA (pre-merge):**

```
predicateType: https://change-harness.dev/attestation/agent-change/v1
subject:
  - result_tree {digest}
  - diff_manifest {digest}
materials:
  - base_tree, head_tree, policy, gates.lock, trust_root
  - agent/session transcript, tool trace, Git AI note, test evidence
predicate:
  agent: {name, version, model, provider, session_id,
          binary_digest, tool_permission_manifest, mcp_servers[]}
  trace: {transcript_digest, tool_trace_digest, redaction:
          {ruleset, version, count, failures}, storage: pointer}
  change: {base, head, result_tree, diff_digest, changed_paths}
  tests: [{kind: junit|ctrf, digest, status}]
  review: [{seat, identity, independence: verified|claimed|unverified,
            attestation_digest}]
  policy: {digest, decision_reference}
  coverage: {executed[], observed[], unobserved[], incomplete_reasons[]}
  trust: per-field declared|observed|signed|verified
```

**LandingReceipt (post-merge):** landed commit/tree, permit id, candidate tree,
strategy, ledger seq/anchor, merger identity, verification result. It is issued
after landing and never inside ACA.

Rules:

- Base/head are inputs, not the attested artifact; the subject is the result
  tree + diff manifest.
- Permit references the ACA/evidence digest; ACA never references a permit.
  This avoids circularity.
- Agent/model/provider identity is self-reported unless provider/gateway-signed;
  use a provenance ladder (`provider_signed|gateway_signed|framework_signed|
  self_reported|unknown`). Unknown/self-reported never establishes reviewer
  independence.
- Adopt **Git AI standard v3** (`refs/notes/ai`, `authorship/3.0.0`) as optional
  line-level attribution material: note digest, base commit, untracked-line
  count, rewrite coverage. Treat it as `observed`, not authority.
- MCP servers/tool definitions are recorded by digest or marked `unobserved`.
  Change Harness is not the MCP gateway.
- Envelope: v1 interoperability uses a DSSE **`dsseEnvelope`** with a unique
  `payloadType`; the signature covers the PAE. A Sigstore bundle may carry that
  envelope. A detached `messageSignature` over PAE is a compatibility profile
  only: it must be versioned, labeled non-interoperable, and must not be
  described as standard Sigstore/DSSE interoperability. No custom envelope, no
  `alg:none`.
- Redaction: store the ruleset/version/count/failures and a short-retention
  pointer; never raw secrets/PII in the predicate. Redaction failure is
  `incomplete`.

### 4.4 `EvidencePort`

```
EvidencePort:
  kind
  collect(input) -> {raw, claimed, verified}
  trust_level()
  digest()
  fallback()
```

Adapters: Chainloop trace, Skylos `done`/risk-review, git-ai/agentdiff,
PR-Agent/OpenQodex/Alibaba OCR, OPA, cosign/SLSA/SBOM. A declared trust level is
a claim, not a result: the verifier derives `raw|claimed|verified` from a
signature, a registered identity, and a trust root. Unsigned evidence is `raw`;
signed evidence without a functionary match is `claimed`. Neither satisfies a
required type; only `verified` does. A signed vendor finding proves who claimed
it, not that it is true.

### 4.5 Policy developer loop

`ch policy init|lint|eval|test`:

- `init` creates a versioned policy YAML plus Rego/WASM or an embedded rule set.
- `lint` validates structure and references.
- `eval` runs against a recorded material and returns nonzero in gate mode.
- `test` runs a conformance corpus and a runtime/schema parity check.

OPA is the enforce authority; a simple YAML default policy is the first-run
experience. Generate schema and validator from one source; the AGT
`require_approval` lint defect is the cautionary example.

## 5. Design changes by priority

### P0 — first value and truthful evidence

1. **Local trace and observe mode** (`ch trace init --local`, `ch observe`):
   in-toto statement + receipt under `.git/change-harness/`; no login; missing
   evidence => `incomplete`.
2. **`ch demo`**: forged-check, rebase, replay, missing-evidence scenarios;
   reuse production verifier; under 60 seconds; no credentials.
3. **`ch onboard --tier shadow`**: real PR report, no App/secret/root.
4. **`ch doctor`**: self-test CLI, hook, verifier, policy engine; structured
   JSON; copy-paste fixes.
5. **`ch policy init|lint|eval|test`**: Chainloop loop with OPA parity.
6. **Agent hook installer**: Claude/Codex/Cursor; capture-only by default;
   C0-path block only in enforce mode.

### P1 — authorization and interoperability

7. **Split and sign the objects**: EvidenceEnvelope, ReviewAttestation, Permit,
   DecisionReceipt, LandingReceipt, ACA; receipts name detached bundles and
   never authorize; offline `ch verify`.
8. **ACA v0.1** + JSON schema + test vectors + AIBOM mapping; Git AI v3 as
   optional attribution material; split pre-merge ACA from post-merge
   LandingReceipt.
9. **Landing authority**: candidate/landing-group tree, provider-neutral
   `LandingPort`, real merge-queue binding, crash-safe ledger lease, signed
   checkpoints, landed-tree verification/incident. See
   [landing-authority.md](../admission/landing-authority.md).
10. **Evidence adapters** with verifier-derived trust; Chainloop/Skylos/
    git-ai/Bernstein first; unsigned third-party receipts are `raw`.
11. **OPA authority and schema/runtime parity**; signed policy bundles.
12. **Standards claim register**: OWASP/NIST/EU AI Act/SLSA/CycloneDX/SPDX/MCP/
    Git AI claims are supported/aligns/none, never "conforms" without evidence.

### P2 — moat

13. OIDC/short-lived credentials and an agent principal registry projected from
    the ledger. DID/SPIFFE/VC remains deferred for a concrete consumer; see
    [external-design-register.md](external-design-register.md).
14. Signed ledger events, Rekor inclusion proofs, offline trusted root,
    amendment/succession/revocation runbooks.
15. Public launch-gates dashboard, external review, adversarial benchmark.
16. Native/one-command distribution; no Python requirement for the first demo.

### Standards claim register

No "conforms" claim without a published profile and evidence. The table below
is the vocabulary the docs and product may use.

| Framework | Claim we may make | Status / limit |
|---|---|---|
| OWASP LLM Top 10 (2025) | Aligns with selected controls (supply chain, excessive agency, prompt-injection resistance); crosswalk pending | No conformance; no control-ID claim without an edition-specific crosswalk |
| OWASP ASI (2026) | Aligns with selected agent-governance controls; crosswalk pending | No 10/10 badge; runtime/integration controls are out of scope |
| NIST AI RMF / CAISI | Supports GOVERN/MAP/MEASURE/MANAGE for change authorization | Relationship, not conformance; CAISI profiles unpublished |
| EU AI Act Art. 12/19/26 | Supports change record-keeping and human oversight evidence | Not an AI-system runtime log; retention/legal review required |
| SLSA / in-toto | Uses in-toto v1 + DSSE + Sigstore bundle v0.3; ACA is change provenance | ACA is not SLSA build provenance; add SLSA provenance for verifier runs |
| CycloneDX / SPDX | Maps ACA materials to AIBOM fields where known | Hosted model weights may be `unknown`; not a complete AIBOM |
| MCP authorization | Records server/version/tool-definition digests or `unobserved` | Not an MCP gateway; no authorization/conformance claim |
| A2A | Not supported | None; no agent-card/authorization claim |
| Git AI standard v3 | Optional `refs/notes/ai` line attribution material | Notes are unsigned/observed; not review or authority |
| Sigstore | Uses DSSE + bundle v0.3 when a verified certificate/tlog exists | A bundle without verification material is a container, not proof |

## 6. What not to borrow

- **Chainloop's heavy control plane first-run.** It is a good enterprise
  substrate, not a first-minute experience.
- **Chainloop's silent best-effort trace.** Missing evidence must fail closed.
- **AGT's package sprawl and schema/runtime drift.** One source for schema,
  validator, and runtime; no ignored config; no coverage badge without
  components.
- **Skylos' analyzer scope.** Integrate analyzers; do not become one.
- **Unsigned local receipts as authority.** Observe is not enforce.
- **A generic agent firewall or sandbox.** Integrate AGT/Cordum/AgentSafe/
  Daytona; do not rebuild them.
- **Bernstein's custom receipt envelope or orchestration scope.** Use
  DSSE/Sigstore; stay the merge gate.
- **Cordum code.** BUSL-1.1: design vocabulary only.
- **git-ai attribution as authorization.** Notes are observed evidence, not a
  permit.
- **Unsigned local hooks as enforcement.** Capture-only; C0 is server-side.

## 7. Open decisions

1. ACA namespace/versioning and neutral home (in-toto/SLSA, OpenSSF, CNCF, or a
   new profile).
2. Separate objects (recommended) or one bundle with an explicit non-authority
   flag.
3. Chainloop/Skylos/Bernstein adapters: CLI + statement first, or selective
   ports. Cordum is design-only (BUSL).
4. Ledger anchor: signed checkpoint in a Git tag/release vs Rekor for v0.1.
5. Whether `observe` receipts should be signed with an ephemeral key for local
   replay (recommended: optional, clearly labeled non-authoritative).
6. Root lifecycle before "constitutional" is public: amendment, succession,
   rotation, revocation, break-glass.
7. Author-agnostic admission: default vs opt-in for regulated buyers.
8. Permit constraints: adopt Cordum-style budgets/paths/remediation in v0.1 or
   defer.
9. First external producer and consumer of ACA.

## 8. References

- [Competitor teardown](../../reports/audits/2026-12-10-competitor-teardown.md)
- [Authority philosophy](authority-philosophy.md)
- [Landing authority](../admission/landing-authority.md)
- [Prior art matrix](prior-art.md)
- [Upstream adoption](upstream-adoption.md)
- [OSS integration backlog](oss-integration-backlog.md)
- ADR 0002 (agent-native authority), ADR 0003 (reuse primitives), ADR 0011
  (third-party integrations), ADR 0020 (receipt trust model), ADR 0038
  (control-plane boundary), ADR 0041–0044 (final-state service target), ADR
  0045 (local-first evidence is observation), ADR 0046 (root lifecycle), ADR
  0047 (verifier provenance), and ADR 0048 (evidence collection).

## 9. First implementation slices

After this design is accepted, the first slices should be small, testable, and
outside the C0 authority path until reviewed. The multi-role review changed the
order: schemas and boundaries first, analyzers later.

1. **Object schemas + coverage**: DecisionReceipt, EvidenceEnvelope,
   ReviewAttestation, Permit, LandingReceipt, ACA. Include coverage
   (`executed/observed/unobserved`, `verified/claimed/unverified`), signer key
   id, nonce/epoch/expiry, and "what this does not prove". Tests: schema
   acceptance, incomplete-never-pass, receipt-is-not-permit, forged local PASS.
2. **Local observe trace**: ACA statement with result tree + diff manifest,
   session/tool/redaction digests, commit trailer; no permit references; the
   observation receipt is unsigned and non-authoritative. Tests: commit binding,
   missing transcript => INCOMPLETE, rebase => stale.
3. **Git AI adapter**: read `refs/notes/ai` (`authorship/3.0.0`) as observed
   line attribution material; record note digest, base commit, untracked lines.
   Tests: standard fixture parse, malformed note, no note => unobserved.
4. **LandingPort skeleton**: opaque refs, capability flags, candidate tree,
   serial queue; in-memory state machine with slot/attempt lease and
   `ABANDONED`/`CHECKPOINT` events. Tests: stale base, replay, crash window,
   batch partial failure.
5. **Hook installer + doctor**: Claude/Codex/Cursor capture-only; C0 tripwire in
   enforce; portable no-op; hook-answers self-test. Tests: install/uninstall,
   missing hook => incomplete, forged hook event ignored by enforce.
6. **Approval handler**: adapted from AGT (`approval.py`, MIT): auto-reject,
   callback, timeout; bind approver identity/tree; persist decisions.

Each slice needs a pin, manifest, conformance fixture, license/attribution
record, and a fallback. None of them changes the current v0.1 authority until
the ADR 0045 review and C0 path accept it.

## 10. Multi-role review synthesis (2026-12-10)

Six roles reviewed the draft; all returned APPROVE WITH CHANGES. The design
above incorporates the required changes.

| Role | Verdict | Main changes accepted |
|---|---|---|
| Vision & philosophy | Approve with changes | Proof of authorization, coverage honesty includes authority, gate "constitutional", deterministic adjudication, what-it-does-not-prove |
| Security & cryptography | Approve with changes | Hard observe/enforce separation, split signed objects, real candidate-tree/queue binding, verifier-derived trust, ledger/root hardening, Cordum BUSL |
| Distributed systems | Approve with changes | Landing object, LandingPort, single authoritative ledger with leases/checkpoints, crash-safe state machine, determinism boundary |
| Agent safety & standards | Approve with changes | Split ACA/LandingReceipt, coverage/per-field trust, standards claim register, capture-only hooks + C0 tripwire |
| Developer experience | Approve with changes | Real demo, truthful install/docs, DecisionReceipt + policy loop, reversible shadow/hooks/doctor |
| Product strategy | Approve with changes | Audit-grade category/ICP, cut launch scope, self-hosted/BYOK default, design partner before launch, edition matrix |

Deferred: public "constitutional" claim, blanket "no model in the loop",
"agents as principals" as a current claim, "every landing" coverage, budgeted
contract as core authority, wholesale source reuse.

## 11. External design references

The explicit adopt/borrow/reference/defer/reject decisions for C2SP/Rekor/SCITT,
SPIFFE/VC/DID, FROST, Temporal/Restate, Cedar/OpenFGA, GUAC/Archivista,
Nix/Bazel, TLA+/Alloy, OTel GenAI, MCP/A2A, compliance frameworks, and agent
benchmarks are in [external-design-register.md](external-design-register.md).
No row in that register grants a runtime dependency; it is a design-only
decision record.
