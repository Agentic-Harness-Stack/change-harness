# ADR 0006: Local agent trust boundary

## Status

Accepted. Supersedes any assumption that a local file path is a secret boundary.

## Context

The local Kilo agent runs as the same Windows Administrator user as the operator. It can read `D:\secure`, the root key, and any local secret file. A path, `0o600`, DPAPI without OS separation, or an "offline" directory on the same host is not a boundary.

The repository previously mixed two models:

- untrusted local agent (offline root, protected secret path);
- trusted local agent (same-user key access).

That ambiguity produced security theater and false claims.

## Decision

The local agent is **inside the development workspace but outside the root and CI signing boundary**.

- The local agent may author code, tests, docs, PRs, reviews, and dry-run plans.
- The local agent must not receive or read root, GitHub App, merger, evidence, permit, or agent-attestation private keys.
- Local `bootstrap.py` may be prepared by the agent but must be executed by the operator in a separate trusted terminal/session, not by the agent.
- Root operations require an offline principal: hardware token or a separate machine/account, not `D:\secure` on the agent host.
- CI signing keys live in a protected GitHub Environment (or an external signer/KMS), with branch policy limited to `main`; repository-scoped copies are removed only after environment verification.
- Agent attestation keys belong to each agent's execution environment; the local orchestrator does not possess other agents' private keys.
- `D:\secure` may be used for operator convenience, but it is **not** a security boundary and must not be described as one.

## Trust model

| Actor | Trust |
|---|---|
| Local Kilo agent | trusted for code work; not a root/signing principal |
| PR code in CI | untrusted |
| CI privileged jobs | trusted, environment-scoped, main-only |
| Root operator | constitutional authority, offline/hardware |
| Agent reviewers | independent principals with their own keys |

## Consequences

- R1 remains blocked until environment migration, hidden-test oracle, and real agent attestations exist.
- Do not run `bootstrap.py --delete-repo-secrets` from an agent session or before environment verification.
- Do not claim that `D:\secure`, ACLs, DPAPI, or an "offline" folder protects against a same-user administrator agent.
- If the owner later requires protection against the local agent, move to a non-administrator agent account/VM or an external signer/KMS; this ADR must be superseded explicitly.

## Verification

- No local secret file is read by agent-run processes.
- No workflow uses repository-scoped privileged secrets after migration.
- Environment branch policy is `main` and live-verified.
- Root approval is hardware/offline and recorded.
