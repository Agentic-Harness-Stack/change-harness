# Role Contract

## Purpose

Change Harness governs **which roles process a change and what evidence they must produce**. The change is untrusted. The base admission contract is author-agnostic: author identity, vendor, model, framework, context, and provenance are not admission, quorum, self-review, or routing inputs. A human, agent, or service may submit a change. Failed evidence or review is returned to the change branch for revision; who pushes the revision is not an admission input. An optional ADR 0009 deployment overlay may supply author aliases for exclusion only; it is additional policy, not identity evidence or reviewer independence.

## Actors

| Role | Authority | Must not |
|---|---|---|
| Author / submitter | open or update a change; not a trust input | be treated as an admission authority |
| Reviewer | produce a head-bound signed attestation from a registered review seat | count twice; claim a seat or independence dimension it does not hold. Credential/trust-domain claims are not current attestation fields. |
| Fixer / any pusher | update the change branch | be treated as a trust role or independence input |
| Verifier | run trusted tests and recompute evidence | approve or merge |
| Adjudicator | publish the verdict check | merge |
| Merger | merge only a consumed permit + PASS report | create a verdict |
| Root | policy, keys, revocation, freeze, C0 approval | become a per-PR reviewer |

Author and fixer are listed only to make their absence from the trust model explicit. They are not seats, and no reviewer must differ from them.

## Risk routing

Quorum and routing are **reviewer-only**.

| Risk | Reviewers | Additional authority |
|---|---|---|
| R0 | 0 | verifier + adjudicator + merger |
| R1 | 1 registered reviewer + hidden/verification | verifier + adjudicator + merger |
| R2 | 2 distinct reviewer seats (independence claimed; verified only with supporting evidence) | verifier + adjudicator + merger |
| R3 | 2 distinct reviewer seats (independence claimed; verified only with supporting evidence) | root authority via signed standing grant; per-change root only for C0-critical |
| C0-scoped **target** | 2 distinct reviewer seats (independence claimed) | root-signed standing grant; no per-PR root; **not a current routed risk class** |
| C0-critical **current** | 0 | per-change root approval; never auto-merge |

The C0-scoped row is target-only. `src/change_harness/policy/roles.py` has no
`C0-scoped` profile; the current `C0` route is per-change root with 0 reviewers.
The standing-grant verifier branch is not live and must not be enabled until it
verifies signatures and recomputes quorum. See ADR 0002's implementation status.

R1 deliberately does **not** claim pairwise/strong independence: one registered reviewer cannot prove that it is not the author, and author identity is out of scope. R1 is a **conditional risk acceptance**: tests-only scope, one registered reviewer, hidden/verification, and full audit; R2 requires two reviewers before expansion. Hidden/verification reduce test bypass and code-quality risk, but they do not prevent a same operator from controlling the author and reviewer. R2 requires two reviewers in different seats; verified independence can only start there, and only with supporting registry/credential evidence. On top of that, `_distinct_conflict` can require that accepted reviewers differ in vendor, model family, framework and context, each governed by its own `require_distinct_*` policy flag. Credential and trust domain are **not** checked, because `Attestation` carries no such fields: a claim that two reviewers hold different credentials or live in different trust domains cannot currently be verified by this gate. Every one of these claims is self-reported at attestation time, so distinctness here means "the claims differ", not "independent judgments were proven".

There is no author-framework inequality requirement. The author's identity, vendor, model, framework, and context are not read by admission.

Attestations bind repository, change id, head_sha/head_tree, policy, nonce, and expiry. Base is recorded as context, not as a reuse key. The landing object (including the candidate/result tree) is bound at permit issuance, not by the reviewer attestation. The authority set is hashed into the permit.

## Self-review

Self-review prevention is explicitly **out of scope** for the base admission contract. The base path does not resolve or consume author identity, so it does not and cannot establish whether an approver is the author or fixer. A deployment that requires that separation opts in to the optional ADR 0009 overlay (`author-principal-mapping`), which supplies author aliases and an auditable binding; it excludes matching attestations from quorum but is not identity evidence, independence, or part of this base contract. The overlay is off by default; with it off the live workflow records that self-review exclusion is not enforced.

## Feedback loop

When evidence or review fails, the gate reports reasons on the PR check/comment. Any principal with forge write permission may update the branch; stale evidence is invalidated by head/tree binding. No principal's identity is an admission input.

## Current implementation

- Implemented: verifier, adjudicator, separate merger identity, main-run OIDC, keyless trusted tests, reviewer routing, signed reviewer attestations in live admission, RootApproval verification/upload, and hidden/structured admission tests.
- Remaining: provider-neutral permit fields (`app_id`, `installation_id`, `merge_group_ref` are still GitHub-shaped); R1/R2 live supply is blocked by the absent root-signed registry and admission variables.
- Live deployment caveat: the current verdict/enforce path passes `--tree` and `--policy-digest`, but not `--evidence-digest` or `--grant-id`. The ADR 0009 author overlay is opt-in through the `CHANGE_HARNESS_AUTHOR_OVERLAY` repository variable (default off); when off, no `--author` is passed and the run records a warning plus step-summary notice that self-review exclusion is not enforced. The base library remains author-agnostic; exact evidence/grant binding is not a live guarantee yet.
- Policy conflict: `root/authority.yaml` is R0-only while `policies/change-harness.policy.json` declares R3-unrestricted; the deployed ceiling remains R0 until the owner reconciles G-02.
- Author inputs retired in reviewer orchestration: `orchestrate_review` no longer accepts an author, fixer, author seat, or fixer seat, and the author/fixer conflict helpers (`role_conflicts`, `reviewer_may_approve`) and their reason codes are gone. A reviewer is never abstained for being the author or a fixer; independence is enforced among reviewers only (duplicate principal/seat, shared independence dimension). Legacy callers that pass `author=` fail with `TypeError`. The `cli.py self-review` command remains, but only as an advisory out-of-band org policy per ADR 0009 decision 4 — it is not wired into admission.
- Secret-boundary item resolved: privileged App/evidence/permit secrets live in the protected `admission` environment and matching repository-scoped copies are deleted (ADR 0006); local root/App key custody remains D-13.

## Invariants

1. The change is untrusted; the base admission contract does not read author identity, vendor, model, framework, or context. An optional ADR 0009 overlay may supply author aliases for excluding matching attestations; that is additional policy, not identity evidence or independence.
2. A reviewer may not merge the change it reviewed.
3. Reviewer independence is machine-checked on the fields the attestation actually carries: distinct seat names within a quorum, plus the vendor, model-family, framework and context fields that `_distinct_conflict` compares. There are no credential or trust-domain fields on `Attestation`, so those dimensions are **not** checked; a deployment that needs them must supply them outside admission.
4. Self-review prevention is out of scope for the base contract; a deployment that requires it must opt in to the optional ADR 0009 overlay with an auditable author binding (`CHANGE_HARNESS_AUTHOR_OVERLAY=true` in the live workflows) and accept the residual trust of the operator-supplied alias.
5. A permit binds the landing object (base/head, candidate/result tree, evidence, policy, epoch, expiry) and is consumed before merge. Reviewer attestations bind the head tree; the landing tree is bound at permit issuance.
6. Missing, stale, or ambiguous evidence fails closed.
7. Core role routing must not depend on GitHub-specific identifiers.

## Reviewed target: coverage and authority (ADR 0045)

The current role contract is honest about self-reported fields; the reviewed
target makes that honesty part of the evidence contract.

- Reviewer independence is **`claimed`** unless the attestation can be verified
  against a registered seat registry; credential/trust-domain verification
  requires target schema fields and is not claimed by the current schema. The decision
  receipt must say which it is; do not render both at one confidence. The
  current attestation schema has no credential/trust-domain fields.
- Attestations and decision receipts carry coverage:
  `executed/observed/unobserved` for activity and
  `verified/claimed/unverified` for authority (independence, identity, policy,
  evidence). Missing required coverage is `INCOMPLETE`. A decision receipt names
  a detached signature bundle; it does not embed a signature and is not a
  permit.
- Agent reviewer seats are identities with keys, not free-text names. Agent
  model/provider provenance is self-reported unless provider/gateway-signed;
  it is an input, never authority.
- Author-agnostic admission remains the default. A deployment that needs
  author/self-review separation adds an optional org policy that supplies
  author identity and an auditable binding; that policy is additional to
  reviewer quorum and is not part of this contract.
- Until reviewer identity/independence verification exists, docs and UI must
  say "distinct claimed seats", not "independent review".

See [landing authority](landing-authority.md) and ADR 0045.
