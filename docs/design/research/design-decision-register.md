# Design decision register

Status: **research/governance decision register**, updated 2026-12-26. V3 closure
resolved the architecture/security defaults; product/standards/external choices
remain open where marked. This is the single
place for open/recommended/deferred design decisions that were duplicated across
the authority philosophy, competitor adoption, root lifecycle, landing authority,
verifier provenance, evidence collection, seat registry, and reviewer onboarding
pages. It is not a contract and does not authorize implementation.

Status vocabulary: `decided`, `recommended`, `open`, `deferred`,
`blocked-on-root`, `rejected`. `decided` means the design default is chosen;
deployments may raise, not lower, the security threshold without a C0.

| ID | Decision / question | Status | Owner | Dependency / next action | Sources |
|---|---|---|---|---|---|
| D1 | Public category: “audit-grade authorization/evidence” vs “merge gate for agent-written code” | decided | Product | Lead with the merge gate for agent-written changes; keep audit-grade as the enterprise/technical category | authority philosophy, design contract |
| D2 | Receipt/ACA/permit: one bundle or split objects | decided | Architecture | Split DecisionReceipt/LandingReceipt/ACA/permit; receipts never authorize | ADR 0045, evidence, permit-signing |
| D3 | Permit budgets/constraints (Cordum-style) in v0.1 | deferred | Architecture | Keep as optional constraint extension, not authority | competitor adoption |
| D4 | Line attribution format | decided | Standards | Adopt Git AI v3 as observed material; no private format | standards register, git-ai |
| D5 | Public “constitutional” language | blocked-on-root | Product/Security | Root ceremony, #672, C0 drill, amendment/succession first | authority philosophy, root lifecycle |
| D6 | ACA neutral home and namespace | recommended | Standards | in-toto/SLSA vs OpenSSF vs CNCF vs new profile | competitor adoption |
| D7 | Author-agnostic base vs optional author overlay | decided | Admission | Base is author-agnostic; ADR 0009 overlay excludes matching attestations only | ADR 0009, role contract |
| D8 | First external producer and consumer of ACA | recommended | Ecosystem | Pick one agent/tool producer and one verifier/consumer | authority philosophy |
| D9 | Adapter vs port for Chainloop/Skylos/Bernstein/Cordum | decided | Integration | Adapter first; Cordum BUSL design-only; no code copy | external register |
| D10 | Ledger anchor: signed checkpoint in Git tag/release vs Rekor | decided | Ledger | v0.1 local/manual Git-tag checkpoint; Rekor deferred | ADR 0046, ledger |
| D11 | Observe receipt ephemeral signature | decided | Evidence | Optional, clearly non-authoritative, never an enforce input | competitor adoption |
| D12 | Root profiles, thresholds, custody defaults | decided | Security/Root | Basic/Standard/Regulated defaults per deployment type; `multi-custodian` C0 requires at least Standard; `single-owner` is explicit risk-accepted owner approval with no separation claim | root lifecycle, ADR 0053 |
| D13 | TUF-backed root vs RootManifest lite | decided | Root | Prove RootManifest lite first; TUF runtime only with a consumer | ADR 0046 |
| D14 | Checkpoint cadence, max-staleness, anchor | decided | Root/Ledger | Pick cadence and freshness bound; anchor tied to D10 | root lifecycle |
| D15 | Successor activation model | decided | Root | Time-locked vs quorum-signed vs ceremony-only | root lifecycle |
| D16 | Managed/BYOK root assurance differences | recommended | Product/Security | Define risk acceptance and supported tier | root lifecycle |
| D17 | Artifact snapshot analogue for policy/spec/gate | decided | Architecture | Rely on epoch + policy/evidence digests; no snapshot claim | root lifecycle |
| D18 | Observer implementation (job/controller/platform attestation) | decided | Verification | Choose observer boundary per deployment | verifier provenance |
| D19 | Builder id scheme | decided | Verification | OIDC/workflow identity now; SPIFFE deferred | verifier provenance, external register |
| D20 | Hosted-runner coverage and R2+ requirements | decided | Verification | Define observed vs digest-pinned runner coverage | verifier provenance |
| D21 | Required SLSA level / hardware measurement | deferred | Verification | Defer beyond v0 | verifier provenance |
| D22 | Redaction/retention ownership and classes | decided | Evidence/Security | Define ruleset owner, audit floor, access/encryption | evidence collection |
| D23 | EvidencePolicy location | decided | Evidence | Inside the existing signed policy bundle; no second PKI | ADR 0048 |
| D24 | Evidence storage backend | decided | Evidence | CAS/OCI first; graph index optional | evidence collection |
| D25 | Per-type multiplicity/conflict rules | decided | Evidence | R1–C0 minimum evidence matrix; policy may raise, never lower; missing/expired/conflict is INCOMPLETE | evidence collection, design contract |
| D26 | Vendor trust ladder | decided | Evidence | raw/claimed/verified; unlisted signer never satisfies a required type | ADR 0048 |
| D27 | Retention/expiry per kind and offline staleness | decided | Evidence | Tie to permit/ledger audit horizon | evidence collection |
| D28 | Step graph (`artifactsFrom`) vs per-item binding | decided | Evidence | Per-item binding in v0.1; no step graph claim | ADR 0048 |
| D29 | Batch permit envelope vs member permits | decided | Landing | Batch envelope target; v0.1 serial only | landing authority |
| D30 | Candidate-tree cache/reuse | decided | Landing | Reuse only while base unchanged | landing authority |
| D31 | Git/merge-tree version pinning and cross-version fixtures | decided | Landing | Pin versions before batch/queue claims | landing authority |
| D32 | Landing conformance/negative suite | decided | Landing | GitHub merge queue, GitLab trains, Gerrit, direct/observed | landing authority |
| D33 | Seat registry signer/threshold | decided | Admission | Policy role vs root; threshold per profile | seat registry |
| D34 | Trust-domain/credential source | deferred | Admission/Identity | OIDC now; SPIFFE/VC/DID only with a consumer | seat registry, external register |
| D35 | Seat multiplicity (human vs agent) | decided | Admission | R1 one; R2 two distinct; R3 owner + independent/security; C0 root + two scoped; agent seats allowed R1–R3 | seat registry, design contract |
| D36 | Registry cadence, expiry, offline caching | decided | Admission | Tie to root/checkpoint freshness | seat registry |
| D37 | Author overlay × seat registry interaction | decided | Admission | Base quorum never reads author; overlay only excludes matching attestations | ADR 0009, seat registry |
| D38 | Reviewer setup default: TUI vs local UI vs both | recommended | Product | Shared JSON state; choose primary path | reviewer onboarding |
| D39 | Reviewer plan file committed vs local | decided | Product | Secret-free plan can be committed; generated runners need a separate decision | reviewer onboarding |
| D40 | R1 one-seat vs all-risk three-seat | decided | Admission | R1 one seat; R3 uses role-based owner + independent/security, not a universal three-seat rule | reviewer onboarding, design contract |
| D41 | Vendor adapter allowlist | decided | Admission | Required only if core loads adapter code; templates are not loaded | reviewer onboarding |
| D42 | Author policy UI wording | decided | Product | Do not imply importing a reviewer implements self-review prevention | ADR 0009, reviewer onboarding |
| D43 | Public interoperability profile | decided | Standards/Architecture | ACA + EvidenceCollection are the draft target public profile (in-toto/DSSE/Sigstore); Permit/RootManifest/RootCheckpoint stay internal; receipts are public audit objects; no public-contract claim until schemas/vectors/external adopter exist | design contract, evidence collection |
| D44 | Evidence automation, isolation, and minimum sets | decided | Evidence/Security | Machine evidence is automatic; only review attestations and C0 root approval need human/agent action; R1–C0 minimum matrix; test results are verified only with an isolated result channel; policy may raise only | design contract, evidence collection |
| D45 | Agent review seats and independence | decided | Admission | R1–R3 may use registered agent seats; R2 excludes author/same operator and allows claimed independence with distinct keys; R3's independent/security seat must be verified as a different operator/trust domain; R3 review binds candidate; root remains human/offline | design contract, seat registry |
| D46 | Enforce latency budgets | decided | Architecture | Machine-only p95 R1 ≤2m, R2 ≤10m, R3 ≤30m; publish end-to-end separately; C0 human-bound; permit TTL must cover freshness+queue; requires parallel/cache/prewarm/fail-fast | design contract |
| D47 | C0 approval path | decided | Security/Root | Profile-selected: `single-owner` uses per-change owner-signed root approval verified by the verdict; `multi-custodian` uses per-change root threshold + two C0-scoped seats. C0 standing grants rejected; break-glass only by explicit root action with incident/freeze record | design contract, c0-definition, ADR 0053 |
| D48 | OSS / Enterprise boundary | decided | Product | OSS is the complete single-deployment proof; Enterprise adds managed custody, HA, multi-tenancy, compliance, retention, SLA, support; same trust invariants | design contract |
| D49 | First 60-second workflow | decided | Product | Local exact-landing refusal demo with stale base/candidate mismatch/replay/forged authorization; ephemeral keys are non-authoritative; no root/network/App | design contract, first-value |
| D50 | Test result channel isolation | decided | Verification | A test report is `verified` only when its result channel is outside candidate-controlled code; otherwise it is `claimed` and cannot satisfy R2+ required test | design contract, verifier provenance, evidence collection |
| D51 | Author/operator and review-subject binding | decided | Admission | R2+ excludes author and same-operator seats; R3 review binds candidate or requires delta attestation when head_tree != candidate_tree; base admission must enforce before R2+ is unblocked | design contract, role contract, landing authority |
| D52 | C0 deployment profiles and canonical names | decided | Security/Product | Two profiles: `single-owner` (current reference default; protected branch + required verdict + no bypass + owner-signed root approval; no claim of independent multi-party approval) and `multi-custodian` (optional/non-live until independent custodians/security seat/out-of-band fingerprints/unbypassable path exist). Legacy `minimal`/`threshold` are input aliases only | ADR 0053, c0-definition, authorization runbook |

## V3 resolved defaults

These are design defaults, not implementation claims. Deployments may raise
security thresholds; lowering them needs a C0.

| Area | Default |
|---|---|
| Root profiles | Basic 1-of-1 (risk acceptance), Standard 2-of-3, Regulated 3-of-5; `multi-custodian` C0 requires at least Standard; `single-owner` is explicit risk-accepted owner root approval and makes no separation-of-powers claim |
| Root checkpoint | signed RootCheckpoint every ≤15 min, max staleness 30 min, anchored as a signed Git tag/release asset; Rekor deferred |
| Root lifecycle scope | RootManifest lite in v0.1; no TUF runtime/snapshot/targets; successor recovery uses ceremony + external establishment record |
| Verifier provenance | separate main-controlled observer; deployment URI + OIDC workflow/certificate constraints; SLSA v1; hosted image `observed`, self-hosted/R2+ digest-required |
| Evidence retention | `decision|audit|debug|ephemeral`; audit floor tied to permit/ledger horizon; redaction before digest; required items cannot be ephemeral |
| Evidence storage | CAS/OCI first; graph index deferred; no evidence warehouse |
| Evidence multiplicity | explicit min/max per type; required types need `verified`; duplicate/conflict is INCOMPLETE unless policy allows multiplicity |
| Landing | serial v0.1; batch envelope target-only; cache only while base unchanged; pin Git/merge-tree versions; conformance vectors in T7 |
| Seat registry | policy-role threshold signs, root for genesis/rotation; R1 1 seat, R2 2 distinct, R3 owner+independent/security; `multi-custodian` C0 root+2 seats, `single-owner` C0 owner root approval; expiry tied to root checkpoint; offline last-known with digest/epoch |
| Reviewer onboarding | local UI primary, TUI secondary; secret-free plan may be committed, generated runners local; wizard must not force 3 seats for R1; no adapter allowlist until core loads adapter code |
| Observe receipts | optional ephemeral signature for local replay; always non-authoritative and never an enforce input |
| Standards/ACA | use existing in-toto/SLSA/Sigstore/DSSE/Git AI/OIDC; no custom envelope; ACA neutral home remains open |
| Product | developer-first merge gate for agent-written changes; audit-grade authorization/evidence is the enterprise/technical category |
| First value | local exact-landing refusal demo; no root/network/App; ephemeral keys are non-authoritative |
| OSS/Enterprise | OSS complete single-deployment proof; Enterprise managed custody/HA/multi-tenancy/compliance/SLA; same invariants |
| Evidence automation | machine evidence automatic; only review seat and C0 root need human/agent action; R1–C0 minimum matrix; test results verified only with an isolated result channel |
| Review seats | agent seats allowed R1–R3; R2 excludes author/same operator and allows claimed independence; R3 independent/security verified and candidate-bound; root human/offline |
| Latency | machine-only p95 R1 ≤2m, R2 ≤10m, R3 ≤30m; publish end-to-end separately; C0 human-bound; permit TTL covers freshness+queue |
| C0 | profile-selected: `single-owner` owner-signed root approval verified by verdict; `multi-custodian` per-change root + two C0-scoped seats; no standing grant; break-glass with incident/freeze record |

## V3 recommendations (external/product)

| ID | Recommendation | Condition |
|---|---|---|
| D6 | Publish the ACA draft in an OpenSSF/in-toto/SLSA neutral venue; keep `change-harness.dev` as a versioned draft namespace until accepted | External reviewer + venue response |
| D8 | First producer: Skylos `done` receipt or Chainloop trace adapter; first consumer: an independent `ch verify`/evidence consumer | Adapter passes conformance vectors |
| D16 | BYOK/offline root is the default for Standard/Regulated; Managed App keys never become consumer root; Basic is explicit risk acceptance | Deployment profile + root ceremony |

## Rules

- Every unresolved design question belongs here; page-level “Open questions”
  sections point here instead of duplicating status.
- `decided` means the design decision is made, not implemented.
- `blocked-on-root` means the design cannot be claimed publicly until the root
  ceremony/C0 drill/approval exists.
- Changing a status requires updating this register and the linked page/ADR;
  implementation is still out of scope for this register.

## References

- [Design contract](../design-contract.md)
- [Authority philosophy](authority-philosophy.md)
- [Competitor design adoption](competitor-design-adoption.md)
- [External design register](external-design-register.md)
- [Standards claim register](standards-claim-register.md)
- [Design assurance plan](design-assurance-plan.md)
- [Root lifecycle](../authority/root-manifest-lifecycle.md)
- [Landing authority](../admission/landing-authority.md)
- [Verifier provenance](../verification/verifier-provenance.md)
- [Evidence collection](../verification/evidence-collection.md)
- [Seat registry](../admission/seat-registry.md)
- [Reviewer onboarding](../admission/reviewer-onboarding.md)
