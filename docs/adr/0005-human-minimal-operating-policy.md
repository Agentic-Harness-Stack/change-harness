# ADR 0005: Human-minimal operating policy

> **2026-12-12 amendment:** the canonical C0 model rejects C0 standing grants.
> R3 may use a root-signed standing grant; C0-Critical and C0-Scoped both
> require a per-change root threshold plus two C0-scoped seats. C0 is
> intentionally human-bound per change and is not an autonomous delegation
> path. The C0 lines below are amended accordingly.

## Status

Accepted by owner delegation on 2026-11-23 as the **target** default operating
policy. ADR 0040 (2026-12-09) is the **current v0.1 authority** and keeps current
containment R0-only; ADR 0041-0044 are the final-state target. Initial root-key
and environment provisioning are one-time operator actions outside the agent
session; this reference repository has no active root.

ADR 0006 constrains secret handling: the local agent shares the operator's user
and can read local secrets/root material. Its position outside the root/CI
signing path is a policy boundary, not an OS isolation boundary.

ADR 0009 (Proposed, 2026-11-25) proposes author/fixer-agnostic admission and
reviewer-only independence. The base contract is partially implemented, but
root/C0 acceptance is pending. Independence means distinct claimed seats, not
verified pairwise independence; self-review prevention is out of scope and
requires a separate deployment overlay.

## Principles

- Humans retain root/constitutional authority, not daily PR review.
- R0-R3 are agent-admitted with independent evidence and signed quorum; "independent reviewer" in this ADR means distinct claimed seats, not proven pairwise independence.
- C0 (C0-Critical and C0-Scoped) requires a per-change root threshold plus two C0-scoped seats; no C0 standing grant is allowed.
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

- Legacy proposal, amended by ADR 0040/0042: root custody is managed by auto-detecting the OS keychain (macOS Keychain/Windows DPAPI/Linux libsecret); TPM is optional. ADR 0010 is Withdrawn; a same-user keychain is a convenience seal, not a boundary, and production roots use offline/HSM or an external signer. If no separate principal/VM/external signer exists, the user explicitly chooses high-assurance custody or defers; there is no silent downgrade.
- Start 1-of-1; 2-of-3 threshold is an upgrade. Root appears for onboarding, registry/trust-policy signing, revocation/freeze, and C0-C/C0-S per-change approvals; it is not in the ordinary R1-R3 CI path.
- C0-critical: per-change root threshold + two C0-scoped seats (root, trust policy, signing keys, gate/verifier, agent permissions, required checks).
- C0-scoped: the same per-change root threshold + two C0-scoped seats; **no C0 standing grant**.
- R3: root-signed standing grant + reviewer quorum (independent means distinct claimed seats; verified only with supporting evidence).
- Grants carry paths, risk, seats, TTL, revocation epoch, and policy/evidence bindings; grants never cover C0.
- Root signs the seat registry; agents cannot self-register.

### Risk and quorum

| Risk | Admission |
|---|---|
| R0 docs | deterministic evidence; no reviewers |
| R1 tests-only | 1 registered signed reviewer + hidden/verification tests; strong independence is not claimed |
| R2 ordinary src | 2 independent signed reviewers + hidden tests + runtime evidence |
| R3 sensitive | 2 independent signed reviewers + root-signed standing grant |
| C0-scoped | per-change root threshold + 2 C0-scoped seats; no C0 standing grant |
| C0-critical | per-change root threshold + 2 C0-scoped seats; no C0 standing grant |

First target is R1 tests-only. R2/R3 remain closed until their prerequisites are proven in a live canary.

### Identity and attestation

- One content-signing key/identity per reviewer seat; no shared agent secret. Default connector mode is agent-runtime-held signing (B) or external KMS/HSM/external signer (C). Tool-held multi-seat keys (A) are not a default; only an explicit, single-seat, user-informed mode.
- Use DSSE + cosign key-based attestations for v0.1; keyless Fulcio/Rekor is deferred for offline/private deployments.
- GitHub tokens and GitHub App authentication keys are not content-signing keys. "No second key" is true only when the connector exposes an independent content signer (hosted or OIDC-fed), and that capability must be verified from the connector's real interface; it must not be assumed.
- Reviewer connector code is loaded only from a root-signed allowlist with digest/owner/version. Out-of-list connectors are rejected; connectors cannot merge, approve, or read another seat's key.
- Root-signed reviewer seat registry binds principal, seat, vendor, model family, framework, context, and public key; these are reviewer claims, not author claims.
- Attestations bind tree, base/head, policy digest, evidence digest, grant, verdict, and expiry.
- Reviewer independence is among reviewers only: distinct principal and seat. Credential and trust-domain dimensions matter only where the attestation schema carries verified fields; ADR 0009 supersedes the earlier claim that the current `Attestation` verifies them. Vendor/model/framework/context claims are provenance-aware.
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

- R1 scope: tests-only, one registered signed reviewer + hidden/verification; strong pairwise independence is not claimed.
- Hidden tests: main-controlled hidden test directory/runner, not PR-writable; hidden-test changes are C0.
- Reviewer roster: connector-selectable; one content-signing key per reviewer seat; root-signed registry. Kilo is a candidate only after its content-signing interface is verified; Workbuddy/Qwen/Doubao/OpenClaw remain candidates. Connectors are loaded from a root-signed allowlist.
- Merge queue: provider-neutral serial candidate first; GitHub/GitLab are adapters.
- C0-critical/C0-scoped: per-change root threshold + 2 C0-scoped seats; no C0 standing grant. R3 may use a root-signed grant.

## One-time human actions

1. Approve this ADR.
2. Create the protected environment and re-provision secrets.
3. Perform root signing for policy and grants.
4. Approve the C0-C/C0-S path list and seat registry.
5. Approve hidden-test ownership and the initial R1 tests-only scope.
6. Enable required checks/rulesets and the merge queue adapter.

After these, no human per-PR review or merge is part of the target path.

## Consequences

The R0 preview remains active until the one-time actions and R1 canary complete. Opening R1/R2 without these controls would violate the trust model and must not be treated as progress.
