# Glossary

> Current/target note: v0.1 is R0-only containment (ADR 0040); R1-R3 and the
> final hosted service are target (ADR 0041-0044), not live in this reference repo.

Quick reference for the terms used across the RFC, design docs, and gate output.
Definitions follow [RFC 0001](rfc/0001-change-harness.md), the [role contract](design/admission/role-contract.md),
[C0 and root](design/authority/c0-and-root.md), [permit and ledger semantics](operations/gate/permit-and-ledger.md),
and the [verification profile](design/verification/verification-profile.md); the code is authoritative.

| Term | Definition |
|---|---|
| **ChangeSet** | The exact change under admission; its base/head tree and patch digest are immutable once proposed. |
| **Evidence Bundle** | Content-addressed, independently produced evidence of the checks that ran, bound so the subject tree must equal the tested tree (implemented as an in-toto Statement). |
| **PolicyDecision** | The deterministic gate decision (allow/deny/escalate + risk + policy digest); replayable and default deny. |
| **MergePermit** | A single-use, short-lived authorization bound to the exact result tree, policy, evidence, and nonce; it must be consumed before merge. |
| **Receipt** | The tamper-evident ledger record of a landed result, including the actual landed tree, chained into the append-only `CONSUMED`/`MERGED`/`FAILED` event log. |
| **R0** | Lowest risk class: no reviewers; verifier + adjudicator + merger suffice — the only class auto-merged in the v0.1 preview. |
| **R1** | Tests-only scope requiring one registered reviewer plus hidden/verification evidence; a conditional risk acceptance that does not claim strong reviewer independence. |
| **R2** | Risk class requiring two independent reviewers occupying distinct seats before scope expands. |
| **R3** | Highest agent risk class: two independent reviewers plus a root-signed standing grant; per-change root approval only for C0-critical. |
| **C0** | Constitutional class (not a risk class). By classification: `root/**`, `spec/**`, and `.github/workflows/**`. Gate code, policy, profiles, scripts, tools, build inputs, and test hooks are R2; pinned R2 changes are C0 by composition through `root/gates.lock`. Requires root approval and is never auto-merged. |
| **gate** | The main-controlled decision point that verifies evidence and policy and issues permits; it never executes from the PR head. |
| **pin** | A machine-validated, digest-pinned upstream reference; unpinned upstream dependencies fail CI. |
| **gates.lock** | `root/gates.lock` pins the gate scripts and epoch; its sha256 (`gate_digest`) is recorded in every permit. |
| **fail-closed** | Missing, stale, malformed, or ambiguous evidence denies the change — an error or absence is never treated as a pass. |
| **quorum** | The reviewer-only requirement for independent registered reviewer attestations per risk class (R0: 0, R1: 1, R2/R3: 2); author and fixer identity are never inputs. |
| **attestation** | A signed claim by an agent principal occupying one seat, bound to the change id, base/head, seat, vendor/model/framework/context, verdict, and expiry. |
| **root approval** | The DSSE-signed approval by the offline root key required for any C0 change, bound to the C0 paths digest, policy digest, epoch, result tree, TTL, and a single-use nonce. |
| **profile** | The adopter-owned verification contract that names phases, cadences, risk requirements, and the autonomy ceiling. |
| **externally_satisfied** | Profile field listing verification phases satisfied by jobs outside the gate (never `tests`); it shrinks the gate's authority set and must change the profile digest. |
| **verdict** | The deterministic pass/blocked outcome computed from the verification report and risk ceiling, which the adjudicator publishes as the check run bound to the permit. |
