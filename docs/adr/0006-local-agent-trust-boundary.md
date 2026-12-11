# ADR 0006: Local agent trust boundary

 > **Current-state note (2026-12-11):** D-13 is partially closed; local custody/secret assumptions and live agent-trust controls remain target, not a current enforcement claim.

## Status

Accepted as a **policy boundary**; implementation is **partial**. In the reference
setup, the local Kilo agent runs as the same Windows Administrator user as the
operator and can read local key material. The rule generalizes to any local agent
that shares the operator's OS user/session: a path, `0o600`, an ACL, DPAPI without
OS separation, or a same-host "offline" directory is not a secret boundary.

The accepted policy is that the agent may author code, tests, docs, PRs, reviews,
and dry-run plans, but is not given root, GitHub App, merger, evidence, permit, or
agent-attestation private keys. Bootstrap/root operations are operator-run in a
separate trusted session; CI keys are environment-scoped with `main`-only policy;
agent attestation keys belong to each execution environment; `D:\secure` is
operator convenience, not a boundary.

This is **not yet a technical boundary**. D-13 (custody outside the agent account)
remains P0 open; bootstrap/root scripts still read/decrypt from the
agent-writable checkout; the reference repository has no active root; R1 remains
blocked until environment migration, the hidden-test oracle, and real agent
attestations exist. See `docs/reviews/README.md` D-13.

## Context

In the reference setup, the local Kilo agent runs as the same Windows
Administrator user as the operator. It can read `D:\secure`, the root key, and any
local secret file. The general rule is the same on other operating systems: any
local agent that shares the operator's user/session can read local key material.
A path, `0o600`, DPAPI without OS separation, or an "offline" directory on the
same host is not a boundary.

The repository previously mixed two models:

- untrusted local agent (offline root, protected secret path);
- trusted local agent (same-user key access).

That ambiguity produced security theater and false claims.

## Decision

The local agent is **inside the development workspace but outside the root and CI
signing authority**. This is a policy boundary, not an assertion that a same-user
agent is technically unable to read local material.

- The local agent may author code, tests, docs, PRs, reviews, and dry-run plans.
- The local agent must not be given or intentionally read root, GitHub App,
  merger, evidence, permit, or agent-attestation private keys. A same-user agent
  can still reach local files; D-13 tracks that residual risk.
- Local `bootstrap.py` may be prepared by the agent but must be executed by the
  operator in a separate trusted terminal/session, not by the agent.
- Root operations require an offline principal: hardware token or a separate
  machine/account, not `D:\secure` on the agent host.
- CI signing keys target a protected GitHub Environment (or an external
  signer/KMS), with branch policy limited to `main`; repository-scoped copies are
  removed only after environment verification.
- Agent attestation keys target each agent's execution environment; the local
  orchestrator does not possess other agents' private keys. R1 remains blocked
  until real agent attestations exist.
- `D:\secure` may be used for operator convenience, but it is **not** a security
  boundary and must not be described as one.

## Trust model

| Actor | Trust | Status |
|---|---|---|
| Local Kilo agent | trusted for code work; not a root/signing principal; same-user can read local key material | current |
| PR code in CI | untrusted | current |
| CI privileged jobs | trusted, environment-scoped, main-only | target / verify |
| Root operator | constitutional authority, offline/hardware | target; reference has no active root |
| Agent reviewers | independent principals with their own keys | target; R1 blocked |

## Consequences

- R1 remains blocked until environment migration, hidden-test oracle, and real
  agent attestations exist.
- Do not run `bootstrap.py --delete-repo-secrets` from an agent session or before
  environment verification.
- Do not claim that `D:\secure`, ACLs, DPAPI, or an "offline" folder protects
  against a same-user administrator agent.
- D-13 is the open P0 for custody outside the agent account.
- If the owner later requires technical protection against the local agent, move
  to a non-administrator agent account/VM or an external signer/KMS; this ADR
  must be superseded explicitly.

## Verification

| Requirement | Current status |
|---|---|
| No local secret is exposed to agent-run processes | **Not met — D-13**; bootstrap/root scripts still read/decrypt from the agent-writable checkout |
| No workflow uses repository-scoped privileged secrets after migration | **Verify / partial**; environment migration evidence required |
| Environment branch policy is `main` and live-verified | **Evidence required** |
| Root approval is hardware/offline and recorded | **N/A in the reference repository** (no active root); target |
| Agent attestation keys are per execution environment | **Target**; R1 blocked until real agent attestations exist |
