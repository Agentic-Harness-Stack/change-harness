# Role Contract

## Purpose

Change Harness governs **which roles process a change and what evidence they must produce**. The change is untrusted. The submitter is outside the trust model: author identity, vendor, model, framework, context, and provenance are never admission, quorum, self-review, or routing inputs. A human, agent, or service may submit a change. Failed evidence or review is returned to the change branch for revision; who pushes the revision is not an admission input.

## Actors

| Role | Authority | Must not |
|---|---|---|
| Author / submitter | open or update a change; not a trust input | be treated as an admission authority |
| Reviewer | produce a head-bound signed attestation from a registered review seat | count twice; claim a seat, credential, or trust domain it does not hold |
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
| R2 | 2 independent reviewers | verifier + adjudicator + merger |
| R3 | 2 independent reviewers | root authority via signed standing grant; per-change root only for C0-critical |
| C0 | 0 | root approval; never auto-merge |

R1 deliberately does **not** claim pairwise/strong independence: one registered reviewer cannot prove that it is not the author, and author identity is out of scope. R1 is a **conditional risk acceptance**: tests-only scope, one registered reviewer, hidden/verification, and full audit; R2 requires two reviewers before expansion. Hidden/verification reduce test bypass and code-quality risk, but they do not prevent a same operator from controlling the author and reviewer. Strong independence starts at R2, where two reviewers must occupy different seats. On top of that, `_distinct_conflict` can require that accepted reviewers differ in vendor, model family, framework and context, each governed by its own `require_distinct_*` policy flag. Credential and trust domain are **not** checked, because `Attestation` carries no such fields: a claim that two reviewers hold different credentials or live in different trust domains cannot currently be verified by this gate. Every one of these claims is self-reported at attestation time, so distinctness here means "the claims differ", not "independent judgments were proven".

There is no author-framework inequality requirement. The author's identity, vendor, model, framework, and context are not read by admission.

Attestations bind repository, change id, base/head, policy, and expiry. The authority set is hashed into the permit.

## Self-review

Self-review prevention is explicitly **out of scope** for admission. Change Harness does not resolve or consume author identity, so it does not and cannot establish whether an approver is the author or fixer. A deployment that requires that separation must add a separate org policy that supplies author identity and an auditable binding; that policy is additional to the reviewer quorum and is not part of this role contract.

## Feedback loop

When evidence or review fails, the gate reports reasons on the PR check/comment. Any principal with forge write permission may update the branch; stale evidence is invalidated by head/tree binding. No principal's identity is an admission input.

## Current implementation

- Implemented: verifier, adjudicator, separate merger identity, main-run OIDC, keyless trusted tests, reviewer routing, signed reviewer attestations in live admission, RootApproval verification/upload, and hidden/structured admission tests.
- Remaining: provider-neutral permit fields (`app_id`, `installation_id`, `merge_group_ref` are still GitHub-shaped); R1/R2 live supply is blocked by the absent root-signed registry and admission variables.
- Policy conflict: `root/authority.yaml` is R0-only while `policies/change-harness.policy.json` declares R3-unrestricted; the deployed ceiling remains R0 until the owner reconciles G-02.
- Author inputs retired in reviewer orchestration: `orchestrate_review` no longer accepts an author, fixer, author seat, or fixer seat, and the author/fixer conflict helpers (`role_conflicts`, `reviewer_may_approve`) and their reason codes are gone. A reviewer is never abstained for being the author or a fixer; independence is enforced among reviewers only (duplicate principal/seat, shared independence dimension). Legacy callers that pass `author=` fail with `TypeError`. The `cli.py self-review` command remains, but only as an advisory out-of-band org policy per ADR 0009 decision 4 — it is not wired into admission.
- Secret-boundary item resolved: privileged App/evidence/permit secrets live in the protected `admission` environment and matching repository-scoped copies are deleted (ADR 0006); local root/App key custody remains D-13.

## Invariants

1. The change is untrusted; author identity, vendor, model, framework, and context are not admission inputs.
2. A reviewer may not merge the change it reviewed.
3. Reviewer independence is machine-checked on the fields the attestation actually carries: distinct seat names within a quorum, plus the vendor, model-family, framework and context fields that `_distinct_conflict` compares. There are no credential or trust-domain fields on `Attestation`, so those dimensions are **not** checked; a deployment that needs them must supply them outside admission.
4. Self-review prevention is out of scope; a deployment that requires it must add a separate org policy with author identity.
5. A permit binds the exact base/head/tree/evidence/policy and is consumed before merge.
6. Missing, stale, or ambiguous evidence fails closed.
7. Core role routing must not depend on GitHub-specific identifiers.
