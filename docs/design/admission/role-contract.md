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
| Merger | merge only an active permit/lease + ALLOW report; write CONSUMED after confirmation | create a verdict |
| Root | policy, keys, revocation, freeze, C0 approval | become a per-PR reviewer |

Author and fixer are listed only to make their absence from the trust model explicit. They are not seats, and no reviewer must differ from them.

## Risk routing

Quorum and routing are **reviewer-only**.

| Risk | Reviewers | Additional authority |
|---|---|---|
| R0-preview | 0 | verifier + adjudicator + merger; current v0.1 preview only |
| R1 | 1 registered reviewer + hidden/verification | verifier + adjudicator + merger |
| R2 | 2 distinct reviewer seats (independence claimed; verified only with supporting evidence) | verifier + adjudicator + merger |
| R3 | 2 distinct reviewer seats: owner/domain + independent/security; independent/security seat must be verified; claimed ⇒ INCOMPLETE | root authority via root-signed R3 standing grant; otherwise per-change root or block |
| C0 **target, all scopes** | 2 distinct C0-scoped reviewer seats; at least one verified independent/security | per-change root approval + seat threshold proof; **no C0 standing grant** |
| C0 **current** | 0 | declared control, not live; the ruleset does not yet require root approval; never auto-merge |

The C0 row is target-only: `src/change_harness/policy/roles.py` still routes C0
as per-change root with 0 reviewers. The target is per-change root plus two
scoped seats, not a C0-scoped standing grant. R3 may use a root-signed standing
grant, but that grant cannot cover C0. The standing-grant verifier branch is not
live and must not be enabled until it verifies signatures and recomputes quorum.
See ADR 0002's implementation status.

R1 deliberately does **not** claim pairwise/strong independence: one registered
reviewer cannot prove that it is not the author, and author identity is out of
scope in the current base path. R1 is a **conditional risk acceptance**:
tests-only scope, one registered reviewer, hidden/verification, and full audit;
R2 requires two reviewers before expansion. Hidden/verification reduce test
bypass and code-quality risk, but they do not prevent a same operator from
controlling the author and reviewer. R2 requires two reviewers in different
seats; verified independence can only start there, and only with supporting
registry/credential evidence. On top of that, `_distinct_conflict` can require
that accepted reviewers differ in vendor, model family, framework and context,
each governed by its own `require_distinct_*` policy flag. Credential and trust
domain are **not** checked in the current schema, because `Attestation` carries
no such fields: a claim that two reviewers hold different credentials or live in
different trust domains cannot currently be verified by this gate. Every one of
these claims is self-reported at attestation time, so distinctness here means
"the claims differ", not "independent judgments were proven".

Target rule (Design Contract): R2+ excludes the author and any seat controlled
by the same operator; R3 requires verified operator/trust-domain independence.
The base path does not enforce this yet, so R2+ is blocked until it does.

There is no author-framework inequality requirement in the current base path.
The target adds author/operator exclusion; it does not infer independence from
model family alone.

Attestations bind repository, change id, head_sha/head_tree, policy, nonce, and
expiry. Base is recorded as context, not as a reuse key. The landing object
(including the candidate/result tree) is bound at permit issuance, not by the
reviewer attestation. The authority set is hashed into the permit. Target R3
review binds the candidate tree, or requires a delta attestation when
head_tree != candidate_tree; current attestations bind the head tree.

## Self-review

Self-review prevention is explicitly **out of scope** for the current base
admission contract. The base path does not resolve or consume author identity,
so it does not and cannot establish whether an approver is the author or fixer.
A deployment that requires that separation opts in to the optional ADR 0009
overlay (`author-principal-mapping`), which supplies author aliases and an
auditable binding; it excludes matching attestations from quorum but is not
identity evidence, independence, or part of this base contract. The overlay is
off by default; with it off the live workflow records that self-review exclusion
is not enforced.

Design Contract target: R2+ must exclude the author and same-operator seats;
R3/C0 require verified operator/trust-domain separation. Until the base path
enforces this, the target rule is not live and R2+ is blocked.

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
5. A permit binds `landing_object_id` (subject) plus its authorization/freshness envelope (epoch, checkpoint, freeze, proofs, expiry) and is authorized by an active lease before merge; `CONSUMED` is written after forge confirmation. Reviewer attestations bind the head tree; the landing tree is bound at permit issuance.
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
  `executed/observed/unobserved` for activity, `raw/claimed/verified` for
  evidence trust, and `claimed/verified` for independence/identity. `raw` is not
  usable for required evidence; required types need `verified`; R3
  independent/security independence needs `verified`. Missing required coverage
  is `INCOMPLETE`. A decision receipt uses a DSSE envelope in the target profile; it does
  not embed a signature and is not a permit.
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
