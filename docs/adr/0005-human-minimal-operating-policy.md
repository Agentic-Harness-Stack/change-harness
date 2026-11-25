# ADR 0005: Human-minimal operating policy

## Status

Accepted by owner delegation on 2026-11-23 as the default operating policy. Root-key and environment provisioning remain one-time root/admin actions. Secret handling is constrained by ADR 0006: the local agent is outside the root/CI signing boundary. Amended by ADR 0009 on 2026-11-25: author and fixer identity is outside admission, reviewer independence is among reviewers only, and self-review prevention is out of scope.

## Principles

- Humans retain root/constitutional authority, not daily PR review.
- R0-R3 are agent-admitted with independent evidence and signed quorum.
- C0-critical changes remain root-only.
- Provider neutrality and exact-tree evidence are mandatory.
- Missing, stale, unsigned, or ambiguous evidence fails closed.

## Decisions

### Secrets

- Use a protected GitHub Environment named `admission` with deployment restricted to `main`; the operator, not the local agent, performs secret upload.
- Move App/evidence/permit/merger secrets into the environment; delete repository-scoped copies.
- Do not require per-PR environment reviewers, because that reintroduces human gating.
- Long-term: replace static keys with an external signer/KMS over OIDC federation.
- No required environment reviewers; human approval must not be reintroduced per PR.

### Root and grants

- Root stays offline and threshold-capable (start 1-of-1, model 2-of-3).
- C0-critical: root per change (root, trust policy, signing keys, gate/verifier, agent permissions, required checks).
- C0-scoped/R3: root-signed standing grant + independent reviewer quorum.
- Grants carry paths, risk, seats, TTL, revocation epoch, and policy/evidence bindings.
- Root signs the seat registry; agents cannot self-register.

### Risk and quorum

| Risk | Admission |
|---|---|
| R0 docs | deterministic evidence; no reviewers |
| R1 tests-only | 1 independent signed reviewer + hidden tests |
| R2 ordinary src | 2 independent signed reviewers + hidden tests + runtime evidence |
| R3 sensitive | 2 independent signed reviewers + root-signed standing grant |
| C0-scoped | grant + quorum; no per-PR human |
| C0-critical | root only |

First target is R1 tests-only. R2/R3 remain closed until their prerequisites are proven in a live canary.

### Identity and attestation

- One key/identity per agent or service; no shared agent secret.
- Use DSSE + cosign key-based attestations for v0.1; keyless Fulcio/Rekor is deferred for offline/private deployments.
- Root-signed reviewer seat registry binds principal, seat, vendor, model family, framework, context, and public key; these are reviewer claims, not author claims.
- Attestations bind tree, base/head, policy digest, evidence digest, grant, verdict, and expiry.
- Reviewer independence is among reviewers only: distinct principal, seat, credential, and trust domain. Vendor/model/framework/context claims are provenance-aware.
- Author and fixer identity is outside admission; self-review prevention is out of scope and requires a separate org policy if desired (ADR 0009).

### Verification

- Public tests plus main-only hidden tests and expected IDs.
- Hidden tests and expected-ID changes are C0.
- Trusted tests run keyless; results are rejected on missing/unexpected IDs, skipped tests, timeout, or count mismatch.
- Verification report is a required verdict input before R1 is enabled.

### Merge

- Provider-neutral candidate-tree queue first; GitHub merge queue and GitLab merge trains are adapters.
- Permit binds candidate tree, queue entry/epoch/batch, authority set, verification, and artifact.
- Base advance, head change, queue reorder, freeze, or epoch bump invalidate the permit.
- Landed tree must equal the tested candidate tree.

### Failure and cost

- Verification failure returns actionable feedback to the change branch; any push-permitted principal may act on it.
- Daily failure freezes new auto-merge; weekly failure blocks release promotion.
- A budget breaker freezes automation before cost overrun.
- Emergency root break-glass is recorded in the ledger.

## Decided defaults

- R1 scope: tests-only, one independent signed reviewer.
- Hidden tests: main-controlled hidden test directory/runner, not PR-writable; hidden-test changes are C0.
- Reviewer roster: Kilo, Workbuddy, Qwen, Doubao, OpenClaw; one cosign key per agent; root-signed registry.
- Merge queue: provider-neutral serial candidate first; GitHub/GitLab are adapters.
- C0-critical: root, trust policy, keys, gate/verifier, agent permissions, workflows; C0-scoped: root-signed grant + quorum.

## One-time human actions

1. Approve this ADR.
2. Create the protected environment and re-provision secrets.
3. Perform root signing for policy and grants.
4. Approve the C0-critical path list and seat registry.
5. Approve hidden-test ownership and the initial R1 tests-only scope.
6. Enable required checks/rulesets and the merge queue adapter.

After these, no human per-PR review or merge is part of the target path.

## Consequences

The R0 preview remains active until the one-time actions and R1 canary complete. Opening R1/R2 without these controls would violate the trust model and must not be treated as progress.
