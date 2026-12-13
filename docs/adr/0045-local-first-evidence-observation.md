# ADR 0045: Local-first evidence is observation, not authorization

- Status: Proposed, **Target**, 2026-12-10.
- Related: ADR 0002 (agent-native authority), ADR 0003 (reuse proven
  primitives), ADR 0011 (third-party integrations), ADR 0020 (receipt trust
  model), ADR 0038 (control-plane boundary), ADR 0040 (v0.1 authority),
  ADR 0041–0044 (final-state service target).
- Source: [2026-12-10 competitor teardown](../reports/audits/2026-12-10-competitor-teardown.md)
  and [competitor design adoption](../design/research/competitor-design-adoption.md).

## Context

The 2026-12-10 teardown found a consistent adoption pattern in the three closest
projects:

- Chainloop's `trace run --local` captures agent sessions with no login or
  control plane, and its `policy develop init/lint/eval` lets a policy author
  work offline.
- Skylos installs agent hooks and runs `done`/`risk-review` locally, with a
  stable receipt that distinguishes `pass`, `fail`, and `incomplete`.
- Microsoft AGT exposes policy, approval, identity, and audit vocabulary that
  fits an agent governance layer.

Change Harness has a stronger authority model (exact-tree permit, role
separation, human root, replayable ledger), but its first value requires Apps,
secrets, and a root. It also has no agent-session evidence and no first-class
decision receipt. The risk is not that the authority model is wrong; it is that
the adoption surface is missing, and that "local evidence" could be mistaken for
authorization if added without a boundary.

## Decision

1. **Two explicit modes with distinct evidence paths.** `observe` produces
   local, unsigned evidence and an observation receipt for the developer; it can
   say `PASS`, `BLOCKED`, or `INCOMPLETE`, but it cannot allow a merge. `enforce`
   produces signed evidence and a permit bound to the landing object; only
   enforce can authorize a merge. Observe and enforce may share check code, but
   not the evidence/trust path: enforce uses distinct schemas/predicates and
   never reads unsigned local artifacts, commit trailers, or hook events. A
   forged local PASS must be denied by test.
2. **Local trace is an observation source.** `ch trace init --local` writes an
   in-toto statement and an observation receipt under `.git/change-harness/`
   with no login, control plane, or root. It records agent identity, model,
   session ID, transcript digest, tool-trace digest, redaction metadata, and
   commit trailer. It is explicitly non-authoritative.
3. **INCOMPLETE never passes; coverage is first-class.** A missing transcript,
   failed session copy, unreadable material, missing test evidence, failed
   check, redaction failure, or unknown schema makes the result `INCOMPLETE`
   with a reason. Receipts state `executed/observed/unobserved` for activity,
   `raw/claimed/verified` for evidence trust, and `claimed/verified` for
   independence/identity. An empty or partial evidence set never becomes a
   silent pass.
4. **Split objects; a receipt is not authority.** EvidenceEnvelope,
   ReviewAttestation, Permit, DecisionReceipt, LandingReceipt, and ACA are
   separate objects linked by digest. A decision receipt records what was
   checked and never authorizes; only a gate/root-signed permit bound to the
   landing object and an active lease against the authoritative ledger authorizes; CONSUMED is recorded after forge confirmation.
   Receipts use a DSSE envelope in the target profile (ADR 0020 amendment); the v0.1 detached bundle is legacy
   and carry signer key id/identity, repo/change, policy digest, coverage,
   nonce, epoch, expiry, and "what this does not prove".
5. **Agent hooks are capture-only evidence producers.** `ch hooks install`
   supports Claude Code, Codex, and Cursor. Observe mode captures session
   provenance. Enforce mode may add one narrow C0 tripwire (root/spec/workflows/
   pinned inputs), but C0 is enforced server-side by rulesets, base-tree policy,
   and the gate; a hook is UX/defense-in-depth, not authority. Missing or failed
   hooks are a coverage gap (`INCOMPLETE`), never a pass. Hooks do not become a
   generic secret/package firewall; those checks are consumed from Skylos-like
   adapters.
6. **Agent Change Attestation (ACA) is pre-merge observation; LandingReceipt is
   post-merge.** ACA subjects are the result tree and a canonical diff manifest;
   base/head are materials. ACA never contains a permit or a landed tree; the
   permit may carry an optional ACA digest for observation; enforce does not require ACA. ACA carries
   agent/model/provider provenance with a trust ladder, session/tool/redaction
   digests, test/review references, policy reference, coverage, and per-field
   trust. v1 interoperability uses a DSSE **`dsseEnvelope`** with a unique
   `payloadType` and a signature over the PAE, carried in a Sigstore bundle v0.3
   when a certificate/tlog exists. A detached `messageSignature` over PAE is a
   compatibility profile only: label it non-interoperable and never describe it
   as standard Sigstore/DSSE interoperability. Adopt Git AI
   standard v3 (`refs/notes/ai`) as optional line-attribution material. Map to
   CycloneDX AIBOM and SPDX 3 AI profile. Publish schema, test vectors, and a
   conformance suite.
7. **Policy developer loop.** Add `ch policy init|lint|eval|test`. The simple
   YAML default policy is the first-run experience; OPA/CEL is the enforce
   authority; schema, validator, and runtime are generated from one source and
   parity-tested.
8. **Landing authority is a prerequisite for the enforce claim.** A permit binds
   `(repo, base, head tree, candidate/landing-group tree, diff, policy, evidence,
   epoch, expiry)`; a provider-neutral LandingPort binds queue/train/submit
   candidates; the gate ledger is the single authoritative ledger with signed
   events, slot/attempt leases, checkpoints, and landed-tree verification. See
   [landing authority](../design/admission/landing-authority.md). Until that is
   real, the product must say "merge-group gate outcome", not "exact-tree queue
   binding".
9. **Source reuse follows the upstream rules.** Prefer pinned CLI/JSON adapters
   for Chainloop, Skylos, Bernstein, and git-ai. Port small, license-compatible
   primitives only with attribution, pin, manifest, conformance, and a
   documented exit. Cordum is BUSL-1.1: design-only, no code or close
   paraphrase. No copied code enters a C0 path without a root-approved ADR. No
   evidence vendor becomes the trust root.

## Consequences

- The first-minute experience no longer needs GitHub Apps, secrets, or a root;
  observe mode can produce useful evidence and an observation receipt locally.
- Local evidence cannot be used by a merger; the upgrade to enforce is explicit,
  requiring identity, signing, exact-tree landing binding, reviewer/root quorum,
  and an authoritative ledger.
- Missing evidence and authority coverage fail closed and are visible, instead
  of looking like a pass.
- Receipts no longer double as permits; consumers must verify a separate permit
  and ledger consumption.
- Agent hooks create a new trust boundary. They must be versioned, pinned,
  conformance-tested, and treated as untrusted input to the gate.
- ACA, DecisionReceipt, and LandingReceipt become public, versioned
  contracts; Permit/Root objects remain internal authorization contracts.
  Changes to any of them are C0/evidence-schema changes.
- Chainloop, Skylos, Bernstein, and git-ai can be integrated first as evidence
  adapters; porting their internals is a later, scoped decision, not a
  prerequisite.
- The public word "constitutional" remains gated on the root ceremony, #672's
  verdict/root check, a C0 drill, and an amendment/succession story.

## Alternatives

- **Ship only enforce mode and require Apps/root first.** Rejected: it repeats
  the enterprise-first adoption problem and delays the first value.
- **Treat local receipts as permits.** Rejected: unsigned local evidence is
  forgeable and has no identity or exact-tree authority.
- **Copy Skylos' analyzer or Chainloop's control plane.** Rejected: scope and
  maintenance cost; both are moving targets and would make Change Harness a
  different product.
- **Use AGT's policy parser as authority.** Rejected: OPA/CEL is the standard;
  AGT's YAML vocabulary is useful, its hand-rolled parser is not the authority.
- **Make the receipt the permit.** Rejected: keep receipt (evidence) and permit
  (authorization) separate, linked by digest.

## Review record

Six expert roles (vision, security, distributed systems, agent safety/standards,
developer experience, product strategy) reviewed this ADR and the companion
design documents on 2026-12-10. All returned **APPROVE WITH CHANGES**; this
revision incorporates their required changes: hard observe/enforce separation,
split signed objects, coverage honesty including authority, real landing-object
binding, capture-only hooks, verifier-derived trust, standards claim register,
and the Cordum BUSL design-only rule.

This is a design decision, not an implementation claim. It does not enable R1+
or change the current v0.1 authority. The object schemas, landing authority,
ledger, root ceremony, and any source reuse still need the C0/root path and the
upstream adoption gates before they can affect a merge.
