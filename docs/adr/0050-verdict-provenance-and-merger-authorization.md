# ADR 0050: Verdict checks are App-bound and merge needs a signed permit

- Status: Accepted, **Current**, 2026-12-14.
- Related: ADR 0020 (receipt trust model), ADR 0044 (managed App custody and
  merge authority), ADR 0047 (verifier-run provenance).
- Source: merger-identity audit finding C09/C10 and the adoption shadow-check
  defect; implementation in `gate/github/merge_pr.mjs`,
  `gate/github/check_run.mjs`, `src/change_harness/verification/`, and
  `services/merger`.

## Context

The context string `change-harness/verdict` is not authority. A pull request
can run a workflow with its own `GITHUB_TOKEN`, and that token can create a
check run with any name. Treating the name as sufficient (or letting the
reusable shadow workflow publish the same name with `success`) makes a
PR-controlled check look like adjudication. The App identity, the signed
report, and the candidate binding must all be checked at the point a merge
tool reads the verdict.

## Decision

1. **The accepted verdict is App-bound.** Reading a `change-harness/verdict`
   check requires a positive configured adjudicator `app_id` (and matching
   `installation_id` when configured). A missing App identity, a different
   App/installation, or a context-only check fails closed with a named reason.
2. **The verdict is bound to the change.** The check/status must name the
   candidate head/repository, and its `external_id` must equal the signed
   report's id. That id hashes repo, base, head, head tree, result tree,
   decision, permit, bundle, App, and installation. When present, check output
   must name the same report digest/decision and must not claim merge
   authority.
3. **Signed artifacts are verified by the merger.** The GitHub gate merger runs
   `cosign verify-blob` itself for the permit and verdict report against pinned
   public key digests; the workflow's earlier verification is not the only
   guard. The hosted merger requires `PermitState.signature_verified` and the
   configured App/installation before calling the host merge.
4. **No PR-controlled workflow may mint the context.** Shadow mode publishes
   `change-harness/shadow` with `neutral`, never `change-harness/verdict` and
   never `success`. A consumer may require only the App-bound verdict context.
5. **Provider boundary is explicit.** GitHub App identity binds the check run.
   GitLab commit statuses and Gerrit labels carry the repo/base/head/tree and
   decision binding string, but not an equivalent authenticated App identity;
   the hosted merger rejects them as unsupported for this binding until an
   equivalent author identity exists.
6. **Refusals are auditable.** The hosted merger writes `merge_refused` audit
   events with the target, reason, error, and permit identity. The GitHub
   merger records the selected verdict id and permit/report digests on ledger
   events; it never merges on a context-name match.

## Consequences

- A same-named check from another App or a PR workflow cannot authorize a
  merge, even when branch protection lists the context.
- Existing permits/check runs that predate App identity binding must be
  reissued; a missing App id is a refusal, not a legacy success.
- GitLab/Gerrit verdict acceptance is blocked until an equivalent author
  identity is implemented; publishing remains advisory.
- The shadow workflow is useful for feedback without occupying the authority
  name.

## Alternatives

- **Trust the check name and repository policy.** Rejected: the name is
  attacker-controlled and the shadow workflow already published it.
- **Trust App id alone.** Rejected: it does not bind the check to the signed
  report, candidate tree, or decision, and it cannot detect a replayed or
  wrong-installation check.
- **Let each merge tool reimplement the check.** Rejected: the GitHub gate and
  hosted merger share the App/installation/binding rule, and both refuse
  missing provenance.
