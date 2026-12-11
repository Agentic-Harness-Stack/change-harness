# Page audit: docs/adr/0006-local-agent-trust-boundary.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (accepted trust-boundary decision; environment migration and real attestations still future per L42)
Audit state: claims-extracted
Doc reader: Kilo (batch2-doc-3)
Code verifier: unassigned

## Claims

| ID | Quote / line | Claim type | Presented as | Candidate implementation surface | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|---|
| C1 | "Accepted. Supersedes any assumption that a local file path is a secret boundary." (L5) | status/authority | current | `docs/adr/0006-local-agent-trust-boundary.md`; ADR index; `docs/design/authority/c0-and-root.md` | — | pending | ADR status is an owner/authority claim; check it has not been superseded. |
| C2 | "The local Kilo agent runs as the same Windows Administrator user as the operator. It can read `D:\secure`, the root key, and any local secret file." (L9) | authority/permission | current | `docs/design/authority/c0-and-root.md`; `docs/design/permits/permit-signing.md`; operator environment | — | pending | Environment-specific; not repo-verifiable. Windows/host assumption should be checked against current operator setup. |
| C3 | "A path, `0o600`, DPAPI without OS separation, or an "offline" directory on the same host is not a boundary." (L9) | authority/security | current | `docs/design/authority/c0-and-root.md`; root ceremony docs | — | pending | Restates the superseded model; verify no current doc describes a path/ACL as a boundary. |
| C4 | "inside the development workspace but outside the root and CI signing boundary" (L20) | authority/scope | current | ADR text; `docs/design/authority/c0-and-root.md` | — | pending | Core trust-boundary claim. |
| C5 | "The local agent may author code, tests, docs, PRs, reviews, and dry-run plans." (L22) | permission | current | Agent operating docs; `docs/design/authority/c0-and-root.md` | — | pending | — |
| C6 | "must not receive or read root, GitHub App, merger, evidence, permit, or agent-attestation private keys." (L23) | permission/authority | current | Agent/root custody docs; `scripts/bootstrap.py`; `.github/workflows/` | — | pending | Enumerate the six key classes and check each against current custody docs. |
| C7 | "`bootstrap.py` may be prepared by the agent but must be executed by the operator in a separate trusted terminal/session, not by the agent." (L24) | behavior/permission | current | `scripts/bootstrap.py`; bootstrap/root ceremony docs | — | pending | — |
| C8 | "Root operations require an offline principal: hardware token or a separate machine/account, not `D:\secure` on the agent host." (L25) | authority | current | Root ceremony docs; `docs/design/permits/permit-signing.md` | — | pending | — |
| C9 | "CI signing keys live in a protected GitHub Environment (or an external signer/KMS), with branch policy limited to `main`; repository-scoped copies are removed only after environment verification." (L26) | live control/config | current | `.github/workflows/`; repository environment settings; `root/gates.lock` | — | pending | Live-control claim. L42 says migration is still blocked, so current vs target state needs separate verification. |
| C10 | "the local orchestrator does not possess other agents' private keys" (L27) | authority | current | Agent-attestation docs; agent environments | — | pending | — |
| C11 | "`D:\secure` may be used for operator convenience, but it is **not** a security boundary and must not be described as one." (L28) | authority | current | Docs describing secret paths/custody | — | pending | Check current docs for contrary descriptions. |
| C12 | "Local Kilo agent ... trusted for code work; not a root/signing principal" (L34) | authority | current | Trust-model docs; ADR text | — | pending | — |
| C13 | "PR code in CI ... untrusted" (L35) | authority | current | `.github/workflows/`; trust-model docs | — | pending | — |
| C14 | "CI privileged jobs ... trusted, environment-scoped, main-only" (L36) | authority/live control | current | `.github/workflows/`; GitHub environment settings | — | pending | Verify branch policy and environment scoping live. |
| C15 | "Root operator ... constitutional authority, offline/hardware" (L37) | authority | current | Root ceremony docs | — | pending | — |
| C16 | "Agent reviewers ... independent principals with their own keys" (L38) | authority | current | Reviewer onboarding docs; attestation code | — | pending | — |
| C17 | "R1 remains blocked until environment migration, hidden-test oracle, and real agent attestations exist." (L42) | status/blocker | current | Audit ledger; roadmap; environment settings; attestation evidence | — | pending | Blocker status is point-in-time; check whether any prerequisite now exists. |
| C18 | "Do not run `bootstrap.py --delete-repo-secrets` from an agent session or before environment verification." (L43) | command/permission | current | `scripts/bootstrap.py`; bootstrap docs; `.github/workflows/` | — | pending | — |
| C19 | "move to a non-administrator agent account/VM or an external signer/KMS; this ADR must be superseded explicitly." (L45) | authority/process | target | ADR supersession record; custody design docs | — | pending | Conditional target; only applies if owner requires protection from the local agent. |
| C20 | "No local secret file is read by agent-run processes." (L49) | behavior/verification | current | Agent-run scripts; secret-loading code; audit logs | — | pending | Stated as a verification criterion; current state is not asserted. |
| C21 | "No workflow uses repository-scoped privileged secrets after migration." (L50) | live control/verification | target | `.github/workflows/`; repository secrets/environments | — | pending | Explicitly post-migration. |
| C22 | "Environment branch policy is `main` and live-verified." (L51) | live control/verification | current | GitHub environment settings; audit evidence | — | pending | "live-verified" needs a dated live query, not a doc claim. |
| C23 | "Root approval is hardware/offline and recorded." (L52) | authority/verification | current | Root approval records; ceremony docs | — | pending | — |

## Scope notes

- ADR status: Accepted (L5); no explicit amendment or supersession is recorded on this page. The page says it supersedes the assumption that a local path is a secret boundary.
- Lifecycle is mixed: the trust-boundary decision is presented as current/accepted, while environment migration, hidden-test oracle, and real agent attestations are still prerequisites (L42), and L50 is explicitly "after migration".
- C20-C23 are listed under "Verification", not under "Decision"; they read as acceptance criteria. Treated as current claims where the page asserts a state ("is", "is recorded") and target where the page says "after migration". The audit should not assume these are currently demonstrated.
- C2 is environment-specific (Windows Administrator, `D:\secure`) and cannot be verified from repository contents alone.
- C9 and C14 mix a current design rule with a live GitHub setting; both need a dated live check.

## Proposed disposition

- `drift_type`: unclassified pending code/live verification
- `design_disposition`: accepted trust boundary; owner authority
- `repair_target`: none pending verification
- `owner_decision`: yes (trust-boundary/status claims)
- Next action: code verifier to check import/secret-access claims and live-control checks for C9, C14, C17, C21-C23.
