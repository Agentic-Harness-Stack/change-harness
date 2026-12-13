# Glossary

> Current/target note: v0.1 is R0-only containment (ADR 0040). ADR 0041-0044 are
> the final-state service/authority target. ADR 0045 is a **reviewed target** for
> local-first evidence, split receipt/permit objects, coverage honesty, and
> landing authority; it is not live. The code and live ruleset are authoritative.

Quick reference for terms used across the RFC, design docs, and gate output.
Definitions follow [RFC 0001](rfc/0001-change-harness.md), the
[role contract](design/admission/role-contract.md),
[C0 and root](design/authority/c0-and-root.md),
[landing authority](design/admission/landing-authority.md),
[permit and ledger semantics](operations/gate/permit-and-ledger.md), and the
[verification profile](design/verification/verification-profile.md).

| Term | Definition |
|---|---|
| **ChangeSet** | The change under consideration: repository, base/head, head tree, and diff digest. The author is not part of the admission object. |
| **Landing object** | The subject a permit authorizes: repository, base/head, base tree, head tree, **candidate/result tree**, diff, changed paths, policy, evidence collection + summary digests, verifier provenance digest, review attestations, landing group/members. `landing_object_id` is the canonical digest of **only these subject fields** (including `base_tree`, `changed_paths`); permit envelope, nonce/timestamps/expiry, root/ledger checkpoints, seat/root epoch, threshold/C0 proofs, slot, and attempt are authorization/freshness bindings and are excluded. A PR head alone is not a landing authorization. |
| **Candidate / result tree** | The tree that would land after a merge-queue position, rebase, squash, or batch. In the live v0.1 gate path, `result_tree_sha` is the **PR head tree**; v0.2 permits can carry `candidate_tree_sha`. Candidate/landing-tree binding is target, not a live guarantee. |
| **Evidence Bundle** | Content-addressed, independently produced evidence of the checks that ran, bound so the subject tree matches the tested tree (implemented as an in-toto Statement). |
| **EvidenceEnvelope** | The signed container for evidence (DSSE or detached bundle). It is evidence, not authorization. |
| **EvidenceCollection** | An ordered, JCS-canonical, digest-bound set of **raw** evidence envelopes for one landing object, including the header and per-item subject/coverage/expiry/epoch. It excludes `collection_digest`, `trust`, and summary fields from its hash. |
| **EvidencePolicy** | A signed, expiring document declaring required evidence types, functionaries, Rego rules, and artifact bindings for a risk class. |
| **Functionary** | A key, certificate, or trust root authorized by an EvidencePolicy to sign a specific evidence type/step. A valid signature by an unlisted functionary is `claimed`, not `verified`. |
| **Collector** | An untrusted port that collects evidence (Witness, Chainloop, Skylos, git-ai, OPA, cosign, SBOM, etc.). It produces evidence; the verifier derives trust. |
| **EvidenceSummary** | The verifier-signed assessment of an EvidenceCollection: per-item `raw|claimed|verified`/coverage and an aggregate PASS/BLOCKED/INCOMPLETE, referencing the collection digest. It is not collector-authored. |
| **Trust ladder** | `raw < claimed < verified` for evidence: `raw` = unsigned/unregistered; `claimed` = signed with provenance but no functionary/subject/coverage match; `verified` = signature + pinned functionary + freshness + per-item artifact consistency. Required evidence must be `verified`. Independence/identity uses `claimed|verified`; activity uses `executed/observed/unobserved`. |
| **ACA (Agent Change Attestation)** | A pre-merge in-toto observation predicate for agent/session/provenance. It may carry line attribution, model, tool trace, redaction, and coverage. It is **never** a permit and never contains a permit or landed tree. |
| **LandingReceipt** | Post-landing proof record: decision-receipt digest, landed tree/members, consumption seq, ledger checkpoint, DSSE signature. |
| **SeatRegistry** | A root/policy-signed registry of reviewer/agent/service seats, keys, provenance claims, trust-domain/credential references, and revocations. It supplies the identity source for quorum/functionary mapping; it does not make author identity a base admission input. |
| **ReviewAttestation** | A signed claim by a reviewer principal in a seat, bound to repo/change, head_sha/head_tree, policy, nonce, and expiry; base is context, not a reuse key. Independence dimensions are **claimed** unless verified against a registry/credential trust domain; credential/trust-domain fields are not in the current `Attestation` schema. |
| **PolicyDecision** | The deterministic policy result (`allow`/`deny`/`escalate`) with risk and policy digest. It is replayable and default-deny. |
| **Verdict** | The gate outcome (`ALLOW`/`DENY`/`INCOMPLETE`) published by the adjudicator. EvidenceSummary uses `PASS`/`BLOCKED`/`INCOMPLETE` as its result, mapped to the gate verdict; `INCOMPLETE` never passes. The verdict is not a permit. Per-check status uses lowercase `pass/fail/incomplete`. |
| **MergePermit** | A single-use, short-lived authorization for a landing object. It is authorized by an active lease against the authoritative ledger before merge; CONSUMED is written after confirmation. It is not a receipt. |
| **DecisionReceipt** | Pre-landing proof record after adjudication, before permit: landing object/evidence/root/checkpoint/freeze bindings, verdict, coverage, DSSE signature; no permit digest, landed tree, or consumption. The permit binds its digest. |
| **Coverage** | Machine-readable statements: `executed/observed/unobserved` for activity, `raw/claimed/verified` for evidence trust, and `claimed/verified` for independence/identity. Missing required coverage is `INCOMPLETE` with reasons. |
| **Verifier provenance** | SLSA v1 provenance for a verifier run: builder id, inputs, run metadata, outputs/byproducts, signature. It proves who produced the evidence; it is not authority. |
| **Builder ID** | The pinned identity of the verifier/runner (workflow identity, deployment URI, or SPIFFE id) in verifier provenance. Unpinned builders are `claimed`, not `verified`. |
| **Resolved dependencies** | The immutable digests/commit SHAs (base/head/tree/policy/gates.lock/trust root/evidence inputs) that a verifier run used. Missing dependencies are INCOMPLETE. |
| **Invocation ID** | A unique id for one verifier run, recorded in provenance/receipt/ledger to prevent replay. |
| **Observe mode** | Local, zero-key feedback (`ch observe`, `ch trace --local`, shadow). It may say pass/block/incomplete but cannot authorize a merge; it is not runtime evidence. |
| **Enforce mode** | Signed evidence, exact landing object, permit, role separation, root/quorum, and authoritative ledger consumption. Only enforce can authorize a merge. |
| **LandingPort** | Provider-neutral adapter that supplies candidate trees, queue entries, landed results, and revert capability (GitHub merge queue, GitLab merge trains, Gerrit submit, serial queue). |
| **R0-preview** | Current v0.1 preview path: no reviewers; verifier + adjudicator + merger suffice. Not a target risk class or general authority class. |
| **R1** | Tests-only scope requiring one registered reviewer plus hidden/verification evidence; a conditional risk acceptance that does not claim strong reviewer independence. |
| **R2** | Risk class requiring two reviewer attestations in distinct seats; independence is claimed, and verified only where registry/credential evidence supports it. |
| **R3** | Owner/domain + independent/security seats; the latter must be `verified` (claimed ⇒ INCOMPLETE). A root-signed R3 standing grant, otherwise per-change root or block. |
| **C0** | Authority class (public "constitutional" language gated by ADR 0045). Protected scope: `root/**`, `spec/**`, `.github/workflows/**`; gate/policy/profiles/scripts/tools/build inputs/test hooks are R2 and can become C0 by pin composition. Every C0 scope requires per-change root threshold approval + two C0-scoped seats; C0 standing grants are rejected. |
| **gate** | The main-controlled decision point that verifies evidence/policy and issues permits; it never executes from the PR head. |
| **pin** | A machine-validated, digest-pinned upstream reference; unpinned upstream dependencies fail CI. |
| **gates.lock** | `root/gates.lock` pins gate scripts and epoch; its sha256 (`gate_digest`) is recorded in every permit. |
| **fail-closed** | Missing, stale, malformed, expired, downgraded, or ambiguous evidence denies the change; absence is never a pass. |
| **quorum** | Reviewer-only requirement: R0-preview 0, R1 1, R2 2 distinct, R3 owner + independent/security (independent/security `verified`), C0 two C0-scoped distinct principal/key seats (at least one verified independent/security) + per-change root. Author and fixer identity are not quorum inputs; R2+ target excludes the author/same operator. |
| **attestation** | A signed claim by a principal occupying a seat, bound to change id, base/head, verdict, and expiry. Vendor/model/framework/context are self-reported unless provenance-signed; credential/trust-domain are not current fields. |
| **root approval** | The C0Approval bundle: offline root threshold proof + two C0-scoped seat proofs, bound to candidate/result tree, policy/epoch, C0-paths, evidence digests, TTL, and nonce. Singleton/root-only/one-seat approvals are invalid. |
| **RootManifest** | A signed, versioned, expiring statement of root/policy/spec/gate/verifier/merger/ledger/checkpoint keys and thresholds, with profile, `previous`, `epoch`, `activation_epoch`, revocations, successor, and `checkpoint_seq`. |
| **Deployment profile** | Basic (1-of-1 root/policy with risk acceptance), Standard (2-of-3 root/policy), or Regulated (3-of-5 root/separated custody). Basic does not process C0; R2+ needs at least Standard. |
| **Threshold proof** | `{role, payload_digest, key_ids, signatures}` meeting the role threshold. C0 requires a root threshold proof + two C0-scoped seat threshold proofs over the same canonical payload; singleton/root-only/one-seat is refused. |
| **RootCheckpoint** | A separate signed object `(seq, issued_at, expires, state, manifest_digest, ledger_anchor)`. It is the freshness/anchor for the root manifest; `state` is `active|frozen|recovering`. The manifest references only `checkpoint_seq`, avoiding a circular digest. |
| **LedgerCheckpoint** | A separate signed object over `(ledger_seq, records_digest, prev_checkpoint_digest, records_root, issued_at, expires, root_manifest_digest, epoch)`. It has its own sequence space; anchor consistency uses prev/root/inclusion proof, not direct sequence comparison. |
| **Epoch** | A monotonic authority generation. Root/policy/spec/trust-root changes increment it; permits/approvals/grants with an old epoch are invalid. |
| **Root rotation** | A new RootManifest signed by a threshold of the old root and a threshold of the new root, with a version/epoch bump and re-signed policy/spec/gate artifacts. |
| **Freeze / rollback** | A frozen gate issues no new permits; older/expired root or evidence metadata is refused as INCOMPLETE. A signed checkpoint is the freshness anchor. |
| **profile** | The adopter-owned verification contract naming phases, cadences, risk requirements, and autonomy ceiling. |
| **externally_satisfied** | Profile field listing phases satisfied outside the gate (never `tests`); it shrinks the gate's authority set and changes the profile digest. |
| **author overlay** | Optional ADR 0009 deployment policy that supplies author aliases to exclude matching attestations. It is additional to reviewer quorum, not identity evidence or independence. |
