# Authority philosophy: what Change Harness is for, and how high it can go

Status: **reviewed target philosophy**, 2026-12-10. Base: `origin/main` at
`eb34c6e`. Reviewed by six expert roles (vision, security, distributed systems,
agent safety/standards, developer experience, product strategy); see
[review synthesis](#11-multi-role-review-synthesis).

This document is about the project's reason to exist and the standard it should
hold itself to. It is not an implementation claim.

## 1. The ultimate vision

> **Agents may act. Humans set the rules. Every gate-mediated landing carries a
> proof of authorization that is exact, separated, and honest about its own
> coverage.**

The final-state ADRs describe a deployment where agents submit changes, an
independent verifier produces evidence, review seats decide, a merger lands the
exact tree, a human-held root protects the constitution (root, spec, workflows,
pinned inputs), and a replayable ledger lets anyone audit what happened. Humans
do not approve every change; they define the rules and hold the root.

This is a governance vision, not a code-review vision. The product is not "an
AI reviewer" or "a CI check". It is the **authorization and evidence layer for
high-consequence, agent-written changes**.

The qualifier "gate-mediated" matters. Change Harness does not govern changes
that bypass the gate, and it cannot prove the absence of bypasses; it can prove
what it admitted and state what it did not observe.

## 2. The problem, from first principles

1. **Delegation has outrun accountability.** Agents produce changes faster than
   humans can review them. A process whose authority unit is "a human reads the
   diff" cannot scale with agent throughput.
2. **Approval is prose.** `LGTM`, a green check, and a merge click do not say
   what was verified, against which tree, with which evidence, or why the
   approver was entitled to decide.
3. **The approved object is not the landed object.** A PR head, a squash, a
   rebase, or a merge queue can change the tree after approval. A decision bound
   to a head SHA is not a decision bound to what lands.
4. **The evidence can grade its own homework.** A PR can often influence the
   workflow that produces its green check. Self-produced evidence is not
   independent evidence.
5. **The decision evaporates.** CI logs expire; chat threads disappear; the
   question "who allowed this, on what evidence, under which policy?" has no
   durable, verifiable answer.
6. **Authority is conflated.** The entity that verifies, the entity that
   adjudicates, and the entity that merges are often the same actor. Separation
   of powers is absent.

The principles that follow:

- Authority must be separable from execution.
- Evidence must be produced outside the change under review.
- Authorization must bind the exact object that lands.
- Trust must be replayable, and it must state what it did not observe and what
  it did not verify.
- Humans should set rules, not approve every action.
- A model may draft or attest; it may never be the authority that signs.

## 3. The competitor philosophies

| Project | Highest idea | What it optimizes | What it does not claim |
|---|---|---|---|
| **Bernstein** | "Govern what we schedule, observe what we do not"; a receipt states its own coverage gap; no LLM in the coordination loop; a model may draft what a human signs | Epistemic honesty, deterministic coordination, offline-verifiable runs | Exact-tree merge authority, role separation, human root |
| **Chainloop** | "Trusted record from prompt to production"; contracts + policy + signed attestations | Evidence graph, compliance, policy enforcement | Independent authorization of the landing tree |
| **Microsoft AGT** | "Zero-trust governance for autonomous agents": policy, identity, sandbox, SRE | Broad agent control surface, identity vocabulary, enterprise distribution | Merge/landing authority; the project is pre-action |
| **Skylos** | "Local-first done gate": no account, no Docker, no keys | Developer safety, test tampering, agent hooks, decision receipt UX | Governance authority, signed evidence, role separation |
| **Cordum** | "Know what your agents are doing before they do it"; every unit of work is a contract with budgets and policy constraints | Pre-action control, approvals, audit, budgeted contracts | Exact-tree code admission; BUSL license limits reuse |
| **git-ai** | "Never lose the intent behind AI code": line-level attribution as a Git-native open standard | Portable provenance, zero workflow change, privacy | Authorization, role separation, root |
| **GitHub Copilot / Agent HQ** | Platform mission control for coding agents | Distribution, agent execution, native governance, logs | Independent, cross-platform, cryptographic authorization of the exact landing tree |
| **Change Harness** | Exact authority, separated power, honest proof | Independent authorization for the exact tree that lands | Coverage honesty, deterministic-coordination narrative, local-first demo, line attribution, budgeted contracts |

## 4. Where we are higher, and where we are lower

**Higher than the field:**

- **Exact-tree authorization.** The decision should bind repo, base, head tree,
  candidate/result tree, policy, evidence, epoch, nonce, and expiry; stale
  head/rebase/squash/replay invalidate it. This is the distinctive combination,
  not "nobody binds a commit" (Chainloop binds attestations to commits; native
  merge queues test candidate trees).
- **Separation of powers.** Verifier, adjudicator, merger, and root are distinct.
  A green check is not merge authority; the merger cannot forge checks.
- **Human-held policy root.** The root protects the rules, not individual
  changes. In v0.1 we say "entrenched human-held policy root"; the stronger word
  "constitutional" requires the root ceremony, #672's verdict/root check, and a
  C0 drill before it is claimed publicly.
- **Author-agnostic admission + reviewer-only independence.** The author is not
  an admission input; evidence and reviewer seats are. This is deliberate and
  should be optional for organizations with accountability requirements.
- **Replayable decision ledger.** The decision survives the PR, not just the CI
  logs.

**Lower than the field:**

- **Epistemic honesty.** Bernstein's "receipt states its own coverage gap" is a
  higher standard than our current evidence story. We need `executed`,
  `observed`, and `unobserved` and, for authority, `verified`, `claimed`, and
  `unverified` to be machine-readable.
- **Deterministic coordination.** Bernstein publicly claims no LLM in the
  coordination loop. Reviewer seats can be models, so the defensible claim is:
  **deterministic adjudication over untrusted attestations; models may draft and
  attest, but never authorize.** State that boundary.
- **Local-first first minute.** Bernstein and Skylos prove value in under a
  minute with no keys; we ask for Apps/root first.
- **Portable attribution.** git-ai has an open standard and `refs/notes/ai`; we
  should adopt its standard rather than build one.
- **Budgeted contracts.** Cordum embeds budgets/constraints/remediations in the
  unit of work. Our permit could bind constraints, but only as an optional
  extension.
- **Standard envelope.** Chainloop stores DSSE + Sigstore bundle v0.3; our
  design should use the same envelope, not a custom one.

## 5. The synthesis: exact authority, separated power, honest proof

> **Every gate-mediated landing carries a proof of authorization that is exact,
> separated, and honest about its own coverage.**

Six principles:

1. **Authorize the object, not the intention.** The landing object is
   `(repo, base, head tree, candidate/result tree, diff, policy, evidence,
   epoch, expiry)`. A permit is single-use and bound to the object that lands.
2. **Separate the powers that make a landing.** Proposer, verifier, adjudicator,
   merger, and root are distinct. No actor both proves and authorizes, or
   authorizes and lands.
3. **Produce evidence outside the change and recompute it in the gate.** The PR
   cannot grade its own homework.
4. **State the coverage.** Executed/observed/unobserved and
   verified/claimed/unverified are first-class; `incomplete` blocks; "nothing
   happened here" and "we were not watching here" stay distinguishable offline.
   Independence, identity, policy, and evidence all carry a coverage/trust
   statement.
5. **Entrench the root, do not administer every change.** Humans hold policy,
   C0 paths, keys, revocation, freeze, and budget. The root signs rules and
   grants, not every PR. Amendment and succession must be explicit before the
   word "constitutional" is used.
6. **Adjudicate deterministically over untrusted inputs; let models draft.**
   Models may draft, summarize, review, and attest. They never authorize. Same
   inputs, same verdict; fail closed. The coordination loop is deterministic
   code, and replayable.

Supporting principle:

7. **Standardize the proof.** in-toto/DSSE/Sigstore for envelopes; SLSA for
   provenance; OPA/CEL for policy; CycloneDX/SPDX for AIBOM; Git AI standard v3
   for line-level attribution; MCP for agent tooling. Do not invent a private
   format where a standard exists. A claim of "standard" requires a schema,
   test vectors, and an external producer and consumer.

This is higher than "agent firewall" (pre-action only), "evidence graph"
(observation only), "code review" (quality only), "attribution" (provenance
only), or "mission control" (platform-centric). It answers the political
question: **who may authorize an autonomous change, and why should anyone
believe it?**

## 6. What this does not prove

A proof of authorization is not a proof of correctness, safety, or
completeness. The philosophy and every receipt must say so:

- It does not prove the change is bug-free, secure, or desirable.
- It does not prove the agent did not do something outside the observed session.
- It does not prove reviewer independence; independence is claimed unless the
  evidence is verified against a registry/credential trust domain.
- It does not prove the absence of bypasses; it proves what the gate admitted.
- It does not prove the forge or the vendor is honest; a root/trust anchor is a
  deliberate trust choice.
- It does not cover landings that bypass the gate, or evidence that has expired
  or was never observed.

The receipt must carry a machine-readable "does not prove" / coverage statement
rather than relying on prose.

## 7. How far can this go?

The ceiling is not "a better GitHub Action". The ceiling is **the
authorization and evidence standard for high-consequence agent-written
changes**, analogous to what Sigstore/SLSA became for supply chains and what
OPA became for policy. Not "all software delivery": the threat model excludes
malicious forge admins, and most teams will not run an offline root.

Candid scenarios from the strategy review:

| Scenario | What it looks like | Rough condition |
|---|---|---|
| **A. Standard + ecosystem** | ACA/receipt is consumed by forges, agents, reviewers, and evidence tools; Change Harness is the reference verifier | Neutral home, external producer/consumer, design partners |
| **B. Enterprise compliance product** | Strong product for regulated buyers, modest star count | Custody/audit depth, sales, self-hosted GitLab/Gerrit niche |
| **C. Platform feature / squeezed** | GitHub/GitLab/Microsoft bundle equivalent governance; the independent project is niche or acquired | Platform speed, native exact-tree authorization |
| **D. Scope/private failure** | Technically strong but invisible: no public demo, no design partner, too broad | Focus, launch timing, adoption surface |

The difference between A and D is not technical depth. It is:
- time-to-first-proof (< 60 seconds),
- a public, coverage-honest standard with an external implementer,
- integrations with the agents and forges people already use,
- a community launch and design partners,
- and the discipline to say no to commodity layers.

Leading indicators for A:
- a developer sees a forged check blocked in under two minutes with no
  credentials;
- one agent emits ACA evidence without a control plane; one external tool
  consumes it;
- one real merge queue binds a permit to the landing tree and refuses
  rebase/replay;
- a design partner runs enforce mode with a real root for 90 days, including a
  C0 change and an incident drill;
- an external implementation of the verifier/predicate exists;
- gate-mediated landings as a share of total landings; false allow/deny; p95
  latency; public launch gates green.

If the only external consumers are auditors and the only deployments are
regulated pilot repos, it is a compliance tool, not a standard.

## 8. Category and buyer

Public category: **audit-grade authorization and evidence for AI-written
changes**. Buyer: platform/security teams in regulated or high-scale
organizations, especially self-hosted GitLab/Gerrit and GitHub Enterprise.
Budget line: audit evidence, separation of duties, change management, supply
chain assurance (SOX/PCI/DORA/CRA/FedRAMP).

"Constitutional authority" is a philosophy and internal narrative, not a budget
line. The README should lead with the concrete outcome, not the political
metaphor.

## 9. Design implications

| Principle | Design change |
|---|---|
| Proof of authorization | Separate EvidenceEnvelope, ReviewAttestation, Permit, DecisionReceipt, LandingReceipt, ACA; ACA never authorizes |
| Coverage-honest | `executed/observed/unobserved` + `verified/claimed/unverified`; `incomplete` never passes; expired evidence is incomplete |
| Entrenched root | Root signs policy/spec/pins/grants; amendment/succession; no public "constitutional" claim before the root ceremony and #672 |
| Separation of powers | Verifier/adjudicator/merger/root identities; check is not merge authority |
| Deterministic adjudication | Models may draft/attest; deterministic code counts, checks, orders, permits, lands; pin Git/merge algorithm |
| Open standards | DSSE/Sigstore bundle v0.3; in-toto/SLSA; OPA/CEL; CycloneDX/SPDX; Git AI standard v3; MCP |
| Local-first proof | `ch demo`/`ch trace --local` zero-key; observe → enforce upgrade with distinct evidence paths |
| Budgeted contract (optional) | Permit may bind constraints (paths, diff size, runtime, retries, remediation) as a Cordum-inspired extension, not authority |
| Root lifecycle | RootManifest profiles/thresholds/rotation/revocation/freeze/checkpoint/recovery (ADR 0046) |
| Verifier provenance | Observer-signed SLSA v1 provenance for the verifier run; no signing key in the test sandbox (ADR 0047) |
| Evidence collection | Signed EvidencePolicy over functionary-mapped collections; coverage/trust, enforce only (ADR 0048) |

## 10. The north-star statement

Long form:

> **A world where autonomous agents can ship high-consequence software without
> per-change human approval, because every gate-mediated landing carries a
> proof of authorization that is exact, separated, and honest about its own
> coverage.**

Short form for the README:

> **Proof, not prose, for agent-written changes.**
>
> **Exact authority. Separated power. Honest proof.**

## 11. Multi-role review synthesis

Six expert roles reviewed the draft on 2026-12-10. All returned **APPROVE WITH
CHANGES**. The changes below are incorporated in this revision.

| Role | Verdict | Required changes accepted |
|---|---|---|
| Vision & philosophy chair | Approve with changes | Reframe proof-carrying as proof of authorization; add "what this does not prove"; coverage honesty includes authority; gate "constitutional"; fix deterministic/no-model claim; demote local-first/budgeted contracts |
| Security & cryptography red team | Approve with changes | Hard observe/enforce separation; split objects and sign them; real candidate-tree/queue binding; coverage + verifier-derived trust; root/ledger hardening; Cordum BUSL design-only |
| Distributed systems architect | Approve with changes | Candidate/landing-group tree as authorization object; single authoritative ledger with signed events/leases; crash-safe landing; provider-neutral LandingPort; determinism boundary |
| Agent safety & standards | Approve with changes | Split ACA/LandingReceipt; coverage/per-field trust; standards claim register; capture-only hooks + C0 tripwire; launch gated on verdict/root ruleset |
| Developer experience & OSS | Approve with changes | Real `ch demo`; truthful install/docs; DecisionReceipt + policy loop; reversible shadow/hooks/doctor; external evidence before launch |
| Product strategy skeptic | Approve with changes | Reframe category/ICP; cut launch scope; self-hosted/BYOK trust default; design partner before launch; edition matrix and neutral standard |

Deferred or rejected:

- "Constitutional" as a public claim until the root ceremony, #672, and a C0
  drill exist.
- "No model in the decision loop" as a blanket statement; replaced by
  deterministic adjudication over untrusted attestations.
- "Agents as principals with grants" as a current claim; roadmap after an
  agent authority registry exists.
- "Every landing" as a coverage claim; replaced by gate-mediated landings.
- Budgeted contract as core authority; kept as an optional permit constraint.
- Wholesale source reuse of Bernstein/Cordum; adapters and small licensed
  ports only.

## 12. Open questions

1. Is "audit-grade authorization and evidence" the right public category, or
   should the README lead with "the merge gate for agent-written code"?
2. Should the decision receipt and ACA be separate objects (recommended) or one
   bundle with an explicit non-authority flag?
3. Should the permit carry Cordum-style budgets/constraints in v0.1, or defer?
4. Is Git AI standard v3 the line-attribution payload, or should ACA define its
   own and map to Git AI?
5. What is the minimum root lifecycle (amendment, succession, rotation,
   revocation) before "constitutional" is public?
6. Which neutral home for ACA: in-toto/SLSA, OpenSSF, CNCF, or a new profile?
7. How much of author-agnostic admission is default vs opt-in for regulated
   buyers?
8. What is the first external producer and consumer of the standard?

## 13. References

- [Competitor teardown](../../reports/audits/2026-12-10-competitor-teardown.md)
- [Competitor design adoption](competitor-design-adoption.md)
- [Landing authority design](../admission/landing-authority.md)
- [Prior art](prior-art.md)
- [Upstream adoption](upstream-adoption.md)
- ADR 0002 (agent-native authority), ADR 0040 (v0.1 authority), ADR 0041–0044
  (final-state service target), ADR 0045 (local-first evidence is observation),
  ADR 0046 (root lifecycle), ADR 0047 (verifier provenance), ADR 0048
  (evidence collection).
