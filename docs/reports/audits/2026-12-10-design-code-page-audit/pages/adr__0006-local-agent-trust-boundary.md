# Page audit: docs/adr/0006-local-agent-trust-boundary.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (accepted trust-boundary decision and current live environment controls; R1 prerequisites and several verification criteria remain unmet/target)
Audit state: code-verified
Doc reader: Kilo (batch2-doc-3)
Code verifier: Kilo (independent batch2 pair 2)

All code evidence was taken from a read-only extraction of the base commit to `/tmp/kilo/b2p2-base`. The working tree is 3 commits ahead of the base; no source or doc was edited by this verifier. Live queries were made on 2026-12-10.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Accepted. Supersedes any assumption that a local file path is a secret boundary." (L5) | status/authority | current | `docs/adr/README.md:36` (Accepted/shipped); `docs/adr/status.json:74-79`; no superseding ADR found in `docs/adr/README.md` | verified | ADR status is current; no supersession recorded. |
| C2 | "The local Kilo agent runs as the same Windows Administrator user as the operator. It can read `D:\secure`, the root key, and any local secret file." (L9) | authority/permission | current | Environment-specific; the audit host is Linux (`uname -a`), and no repository artifact records the operator's Windows account or `D:\secure` | not-applicable | Cannot be verified from the repository; the premise is not reproducible on this host. |
| C3 | "A path, `0o600`, DPAPI without OS separation, or an "offline" directory on the same host is not a boundary." (L9) | authority/security | current | `docs/operations/start/doctor.md:1`; `docs/design/hosts/host-adapters.md:72`; `docs/design/adoption/provisioning-and-onboarding.md:91` | verified | Current docs repeat the same boundary statement. |
| C4 | "inside the development workspace but outside the root and CI signing boundary" (L20) | authority/scope | current | `docs/adr/0005-human-minimal-operating-policy.md:5`; `docs/operations/r1/r1-canary.md:44`; `docs/operations/r1/r1-readiness.md:72` | verified | None. |
| C5 | "The local agent may author code, tests, docs, PRs, reviews, and dry-run plans." (L22) | permission | current | `docs/operations/r1/r1-canary.md:39-40`; `root/authority.yaml:69-86` assigns author/fixer/reviewer seats without a contrary agent restriction | verified | This is a permission policy; no runtime gate is expected. |
| C6 | "must not receive or read root, GitHub App, merger, evidence, permit, or agent-attestation private keys." (L23) | permission/authority | current | `docs/design/history/production-secrets.md:19`; `docs/design/permits/merger-identity.md:30`; `docs/operations/start/bootstrap.md:203-205`; `docs/operations/root/root-ceremony.md:3`; `docs/design/admission/reviewer-onboarding.md:107-108`; `root/trustees.yaml:19-21` | verified | Policy wording is consistent, but technical custody is not closed: active D-13 (`docs/reviews/README.md:28`) says root/App/merger/evidence/permit keys still co-reside with the local agent. |
| C7 | "`bootstrap.py` may be prepared by the agent but must be executed by the operator in a separate trusted terminal/session, not by the agent." (L24) | behavior/permission | current | `docs/operations/start/bootstrap.md:1,93-99`; `docs/operations/start/install.md:219-223`; `scripts/bootstrap.py:451,814-826` | verified | Procedural control only; `scripts/bootstrap.py` cannot detect whether it is running in an agent session. |
| C8 | "Root operations require an offline principal: hardware token or a separate machine/account, not `D:\secure` on the agent host." (L25) | authority | current | `docs/operations/root/root-ceremony.md:5-10,51-55` (trusted/offline machine, key outside repository); `root/trustees.yaml:10` records `offline-encrypted-file` | verified | Offline encrypted file is current custody; hardware token is target, not proven. |
| C9 | "CI signing keys live in a protected GitHub Environment (or an external signer/KMS), with branch policy limited to `main`; repository-scoped copies are removed only after environment verification." (L26) | live control/config | current | Live 2026-12-10T11:01Z: `gh api repos/Agentic-Harness-Stack/change-harness/environments/admission` has a branch-policy protection rule; `.../deployment-branch-policies` returns only `main`; repository secrets `total_count: 0`; environment secrets are the 10 `CHANGE_HARNESS_*` names. Workflow wiring: `.github/workflows/verdict.yml:329,905` and `.github/workflows/change-harness-enforce.yml:475,1368` use `environment: admission`; `docs/operations/r1/r1-readiness.md:28-31`. | verified | Live repository-scoped copies are gone; the environment is protected by branch policy, not reviewers. |
| C10 | "the local orchestrator does not possess other agents' private keys" (L27) | authority | current | `docs/operations/r1/r1-ceremony.md:35-40` (each agent generates and keeps its key); `docs/operations/r1/r1-root-agent.md:179-180` (do not copy private keys between agents) | verified | Policy/design; per-agent keys are not yet created (see C16). |
| C11 | "`D:\secure` may be used for operator convenience, but it is **not** a security boundary and must not be described as one." (L28) | authority | current | `docs/operations/start/doctor.md:1`; `docs/design/hosts/host-adapters.md:72`; `docs/design/adoption/provisioning-and-onboarding.md:91` | verified | No contrary current description found. `docs/adr/0013-c0-change-approval-path.md:310` still shows a `D:\secure` path in a target procedure, but does not call it a boundary. |
| C12 | "Local Kilo agent ... trusted for code work; not a root/signing principal" (L34) | authority | current | `docs/adr/0005-human-minimal-operating-policy.md:5`; `docs/operations/r1/r1-canary.md:44`; `docs/operations/r1/r1-readiness.md:72` | verified | None. |
| C13 | "PR code in CI ... untrusted" (L35) | authority | current | `.github/workflows/verdict.yml:141-144` checks out `main`; `ci.yml:33-68` runs the test suite on PR code without privileged secrets; `scripts/check_workflow_boundaries.py --root . --environment admission` passes all 16 workflows | verified | Test jobs execute PR code; privileged verdict/merge jobs are main/environment-scoped. |
| C14 | "CI privileged jobs ... trusted, environment-scoped, main-only" (L36) | authority/live control | current | Live environment branch policy is only `main` (2026-12-10T11:01Z); `verdict.yml:329,905` and `change-harness-enforce.yml:475,1368` set `environment: admission`; boundary guard PASS | verified | Applies to this repository's gate jobs; reusable consumer workflows receive secrets through `workflow_call`. |
| C15 | "Root operator ... constitutional authority, offline/hardware" (L37) | authority | current | `root/authority.yaml:94` names `human:ralf003`; `root/trustees.yaml:10` records `offline-encrypted-file`; `docs/adr/0045-local-first-evidence-observation.md:118-119` and `docs/adr/0046-root-lifecycle.md:88-89` gate the public word "constitutional" until the root ceremony, #672, a C0 drill, and an amendment/succession or rotation/revocation drill exist; ADR 0037 says no active root key (`docs/adr/0037-no-root-reference-bootstrap.md:11-13`) | contradicted | The trust boundary itself is not contradicted; the public-language claim is. "Constitutional" is currently gated and the root path is unexercised. |
| C16 | "Agent reviewers ... independent principals with their own keys" (L38) | authority | target | `docs/operations/r1/r1-readiness.md:5,32-33` (root-signed registry and per-agent keys/attestations not created; R1 blocked) | not-applicable | Target; correctly not implemented. Ephemeral-key e2e passes, but no live per-agent keys exist. |
| C17 | "R1 remains blocked until environment migration, hidden-test oracle, and real agent attestations exist." (L42) | status/blocker | current | `docs/operations/r1/r1-readiness.md:16` (hidden oracle still required); `:19` (R1 live gate blocked); `:28-33` (environment done; root registry and per-agent keys missing); `:38` (hidden tests are not yet an independent oracle) | verified | Point-in-time list: environment migration is done; the independent hidden oracle and real agent attestations remain open. |
| C18 | "Do not run `bootstrap.py --delete-repo-secrets` from an agent session or before environment verification." (L43) | command/permission | current | `scripts/bootstrap.py:451,814-826` (requires `--confirm-environment-live`); `docs/operations/start/bootstrap.md:93-99,101-123` | verified | Flag enforcement exists; agent-session detection does not. Live repository secrets are now zero. |
| C19 | "move to a non-administrator agent account/VM or an external signer/KMS; this ADR must be superseded explicitly." (L45) | authority/process | target | Active D-13 (`docs/reviews/README.md:28`) records the same custody gap; no superseding ADR found | not-applicable | Conditional target; D-13 remains open. |
| C20 | "No local secret file is read by agent-run processes." (L49) | behavior/verification | current | Active D-13 (`docs/reviews/README.md:28`) says bootstrap/root scripts still read/decrypt keys from an agent-writable checkout; `scripts/ceremony/root_sign_policy.ps1:44-54` reads a root key and decrypts it via `root_decrypt_key.mjs`; `root_decrypt_key.mjs:18-21` reads the encrypted key and writes a plaintext key. No audit log or technical control demonstrates the criterion. | contradicted | Verification criterion is not met/demonstrated; this is the D-13 P0 implementation gap, not a contradiction of the boundary decision. |
| C21 | "No workflow uses repository-scoped privileged secrets after migration." (L50) | live control/verification | target | Live 2026-12-10T11:01Z: repository secrets `total_count: 0`; `admission` environment has the 10 `CHANGE_HARNESS_*` secrets; `docs/operations/r1/r1-readiness.md:29-31` | verified | Target state is met for repository secrets. Optional `onboard_app_*`/`mechanism_token` references remain `workflow_call` inputs in reusable consumer workflows, not repository secrets here. |
| C22 | "Environment branch policy is `main` and live-verified." (L51) | live control/verification | current | Live 2026-12-10T11:01Z: `gh api repos/Agentic-Harness-Stack/change-harness/environments/admission/deployment-branch-policies` returns one branch policy `main`; environment has a `branch_policy` protection rule | verified | Live query recorded. |
| C23 | "Root approval is hardware/offline and recorded." (L52) | authority/verification | current | `git ls-files` finds only root-approval code, schema, and tests; no approval record/artifact. `docs/adr/0037-no-root-reference-bootstrap.md:11-13` says the reference repository has no active root private key; `root/trustees.yaml:10` records `offline-encrypted-file`, not hardware. | not-found | No root approval record exists; the root-approval path is unexercised in this repository. |

## Findings

- `C20`/`C6`/`C7`: the trust-boundary decision is clear, but the verification criterion "No local secret file is read by agent-run processes" is not demonstrated and is contradicted by the active D-13 finding and the current root-signing path. `scripts/ceremony/root_sign_policy.ps1:44-54` reads the encrypted root key and `scripts/ceremony/root_decrypt_key.mjs:18-21` writes a plaintext key to a temp path; `docs/reviews/README.md:28` records that root/App/merger/evidence/permit keys still co-reside with the local agent. This is an implementation gap in custody, not a reason to weaken the ADR.
- `C15`: "constitutional authority" is a public-language claim that ADR 0045:118-119 and ADR 0046:88-89 gate until the root ceremony, #672's verdict/root check, a C0 drill, and an amendment/succession (or rotation/revocation) drill exist. At base there is no active root key (ADR 0037:11-13), #672 was closed without applying the control, and no C0 drill is recorded. The word should be removed or marked internal until those gates pass.
- `C9`/`C14`/`C22`: live controls verified on 2026-12-10. The only environment is `admission` (branch policy `main`, no reviewers), it holds exactly the 10 `CHANGE_HARNESS_*` secrets, and repository secrets are empty. `verdict.yml` and `change-harness-enforce.yml` put the privileged jobs in `environment: admission`; `scripts/check_workflow_boundaries.py` passed all 16 workflows. This supports C9, C14, C21, and C22 for this repository.
- `C17`: R1 is still blocked, but the list is point-in-time. The environment migration is complete; the independent hidden-test oracle (`r1-readiness.md:16,38`) and real per-agent keys/attestations (`:32-33`) remain missing. The ADR's blocker conclusion is correct; the prerequisite list is partly stale.
- `C16`/`C19`/`C23`: target or blocked items correctly not implemented. Per-agent keys are not live, the non-administrator/external-signer move is conditionally deferred, and no root approval is recorded because the reference repository has no active root.
- `C2`: environment-specific and not verifiable from this repository. The audit host is Linux, not the Windows Administrator host described in the ADR; this is not evidence that the operator's host contradicts the ADR.
- `C10`: policy and ceremony docs say each agent keeps its own key, but the local orchestrator's possession of other agents' keys is a procedural property with no technical test in this repository. The per-agent-key path is target-only at base.

## Proposed disposition

- `drift_type`: proposed — mixed. The trust-boundary decision and live environment controls are current and verified, but C20's verification criterion is contradicted by the D-13 custody gap, C15 uses gated public language, and C23 has no root approval record.
- `design_disposition`: proposed — keep the accepted trust boundary; do not weaken it. Require the D-13 custody migration (separate non-administrator/VM or external signer) and mark C16/C19/C23 as target/blocked rather than current. Remove or internally qualify "constitutional" in public text until ADR 0045/0046 gates pass.
- `repair_target`: both (document language and custody implementation)
- `owner_decision`: yes (root/agent custody, public-language change)
- Next action: Design Judge confirms the mixed lifecycle; the operator resolves D-13 and supplies audit evidence for C20; docs replace the gated word and update the R1 prerequisite list. No source changes were made by this verifier.

---

## Current-main revalidation 2026-12-10T15:10Z

Revalidated at `origin/main` `91e32e7` in clean worktree `/tmp/kilo/ch-audit-current`
(prior audit base `2420fd8`). Read the current page, `docs/adr/status.json`,
`docs/adr/README.md`, D-13, and live `gh api` state. No source, design, root,
workflow, or other page was modified; only this addendum was appended.

### Claim status

| ID | Prior status | Current status | Evidence | Remaining gap |
|---|---|---|---|---|
| C1 | verified | fixed | `docs/adr/0006-local-agent-trust-boundary.md:5` now says "Accepted as a **policy boundary**; implementation is **partial**"; `docs/adr/status.json` 0006 is Accepted/partial; `docs/adr/README.md:36` agrees. | None. |
| C6 | verified | fixed wording | `:47` now says the agent "must not be given or intentionally read" the listed keys; `:18-22` says this is "not yet a technical boundary" and points to D-13. | Residual same-user read access is now explicit; the D-13 custody implementation remains open. |
| C9 | verified | verified; verification-table status stale | Live 2026-12-10T15:11Z: `admission` environment, branch policy only `main`, 10 `CHANGE_HARNESS_*` environment secrets, repository secrets `0`; workflows use `environment: admission`. Page `:54-56` correctly calls CI keys a target, but `:92` says "Evidence required" although the live control exists. | Record the live evidence in the verification table; no contradiction with the live state. |
| C14 | verified | verified; trust-table status stale | `:69` labels "CI privileged jobs ... target / verify", while the live environment/branch policy is current. | Same underclaim as C9. |
| C15 | contradicted | fixed | `:70` now labels "Root operator — constitutional authority, offline/hardware" as "target; reference has no active root". | The word remains public, but it is now gated as target rather than presented as current. |
| C17 | verified | still open (partly stale) | `:24-25,73-74` still list environment migration as an R1 blocker; `docs/operations/r1/r1-readiness.md:28` records the environment as done. The hidden oracle and real per-agent attestations remain open (`r1-readiness.md:16,33`). | Replace "environment migration" with the remaining hidden-oracle and attestation blockers. |
| C20 | contradicted | fixed wording; implementation open | `:90` now says "**Not met — D-13**"; D-13 remains P0 at `docs/reviews/README.md:28`; bootstrap/root scripts still read/decrypt from the agent-writable checkout. | D-13 custody migration remains open. |
| C21 | verified | verified; verification-table status stale | `:91` says "Verify / partial"; live repository secrets are `0` and environment secrets are the 10 `CHANGE_HARNESS_*` names. | Record the live evidence; the target state is met for repository-scoped secrets. |
| C22 | verified | verified; verification-table status stale | `:92` says "Evidence required"; live deployment branch policies return only `main` and the protection rule is branch policy only. | Record the live evidence. |
| C23 | not-found | fixed | `:93` now says "N/A in the reference repository (no active root); target"; no root approval record exists. | Target remains. |

Verified unchanged: C2 (not applicable on this Linux host), C3, C4, C5, C7,
C8, C10, C11, C12, C13, C16 (target), C18, C19 (target). C2 is still
environment-specific and cannot be reproduced from the repository.

### Fixed claims

- The #789 status/security rewrite fixes C1, C6, C15, C20, and C23: the page no
  longer presents the policy boundary as a technical one, labels the root
  operator as target, marks the D-13 verification criterion "not met", and marks
  root approval N/A for the reference repository.
- `status.json` and the ADR index now match the page's "partial" implementation
  label.

### Remaining contradictions

- C20's implementation gap (D-13) remains: root/App/merger/evidence/permit keys
  still co-reside with the local agent, and root scripts still decrypt from the
  agent-writable checkout.
- C17's prerequisite list still includes a completed item (environment
  migration), so the page's blocker list is partly stale.
- C9/C14/C21/C22 are not contradicted by the live state, but the newly written
  verification/trust statuses underclaim it: live evidence exists for
  repository secrets, the `admission` environment, and the `main` branch policy.

### New claims needing audit

- The status paragraph's new claims "implementation partial", "D-13 remains P0
  open", "reference repository has no active root", and "R1 remains blocked" are
  verified against `status.json`, `docs/reviews/README.md:28`, ADR 0037, and
  `docs/operations/r1/r1-readiness.md`.
- The softened wording "not given or intentionally read" is a policy scope
  change from the earlier "must not receive or read". It is honest about
  same-user access, but the owner/architecture reviewer should confirm it as the
  accepted reading.
- The verification-table statuses for C21/C22 and the trust-table status for
  C14 should be updated to "verified" with the 2026-12-10T15:11Z live evidence;
  otherwise the page is newly stale in the conservative direction.

## Repair applied 2026-12-11T02:55Z

current-state/status note added; implementation follow-ups remain.
