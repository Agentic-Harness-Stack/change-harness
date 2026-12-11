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
| **Landing object** | The canonical object a permit authorizes: repository, base/head, head tree, **candidate/result tree**, diff, policy, evidence collection + summary digests, verifier provenance digest, review attestations, seat-registry digest/version/epoch, root manifest/epoch, root/ledger checkpoint seqs, threshold proof, evidence/provenance expiry, landing group/members, nonce, and expiry. `landing_object_id` is its canonical digest; a PR head alone is not a landing authorization. |
| **Candidate / result tree** | The tree that would land after a merge-queue position, rebase, squash, or batch. In the live v0.1 gate path, `result_tree_sha` is the **PR head tree**; v0.2 permits can carry `candidate_tree_sha`. Candidate/landing-tree binding is target, not a live guarantee. |
| **Evidence Bundle** | Content-addressed, independently produced evidence of the checks that ran, bound so the subject tree matches the tested tree (implemented as an in-toto Statement). |
| **EvidenceEnvelope** | The signed container for evidence (DSSE or detached bundle). It is evidence, not authorization. |
| **EvidenceCollection** | An ordered, JCS-canonical, digest-bound set of **raw** evidence envelopes for one landing object, including the header and per-item subject/coverage/expiry/epoch. It excludes `collection_digest`, `trust`, and summary fields from its hash. |
| **EvidencePolicy** | A signed, expiring document declaring required evidence types, functionaries, Rego rules, and artifact bindings for a risk class. |
| **Functionary** | A key, certificate, or trust root authorized by an EvidencePolicy to sign a specific evidence type/step. A valid signature by an unlisted functionary is `raw`. |
| **Collector** | An untrusted port that collects evidence (Witness, Chainloop, Skylos, git-ai, OPA, cosign, SBOM, etc.). It produces evidence; the verifier derives trust. |
| **EvidenceSummary** | The verifier-signed assessment of an EvidenceCollection: per-item `raw|claimed|verified`/coverage and an aggregate PASS/BLOCKED/INCOMPLETE, referencing the collection digest. It is not collector-authored. |
| **Trust ladder** | `raw` = unsigned/unregistered (unverified, never satisfies a required type); `claimed` = signed with provenance but no functionary match (non-authoritative, never satisfies a required type); `verified` = signature + pinned functionary + freshness + per-item artifact consistency. Authority coverage uses `verified/claimed/unverified`; activity coverage uses `executed/observed/unobserved`. |
| **ACA (Agent Change Attestation)** | A pre-merge in-toto observation predicate for agent/session/provenance. It may carry line attribution, model, tool trace, redaction, and coverage. It is **never** a permit and never contains a permit or landed tree. |
| **LandingReceipt** | The post-merge record of what landed: permit id, `permit_bundle_digest`, candidate/result tree, landed tree/commit, ledger seq/anchor, and merger identity. It names a detached permit bundle; it carries no embedded signature (ADR 0020) and is not authority. |
| **SeatRegistry** | A root/policy-signed registry of reviewer/agent/service seats, keys, provenance claims, trust-domain/credential references, and revocations. It supplies the identity source for quorum/functionary mapping; it does not make author identity a base admission input. |
| **ReviewAttestation** | A signed claim by a reviewer principal in a seat, bound to repo/change, head_sha/head_tree, policy, nonce, and expiry; base is context, not a reuse key. Independence dimensions are **claimed** unless verified against a registry/credential trust domain; credential/trust-domain fields are not in the current `Attestation` schema. |
| **PolicyDecision** | The deterministic policy result (`allow`/`deny`/`escalate`) with risk and policy digest. It is replayable and default-deny. |
| **Verdict** | The gate outcome (`PASS`/`FAIL`/`INCOMPLETE`) published by the adjudicator. `BLOCKED` is target language for the fail-closed host result. `INCOMPLETE` never passes. The verdict is not a permit. Per-check status uses lowercase `pass/fail/incomplete`; the fail-closed meaning is identical. |
| **MergePermit** | A single-use, short-lived authorization for a landing object. It must be consumed against the authoritative ledger before merge. It is not a receipt. |
| **DecisionReceipt** | The gate's record of what was checked and the verdict. It names a **detached** signature bundle (`signature_bundle`) over the decision, carries `signatures: []`, and never authorizes a merge by itself. LandingReceipt separately names the permit bundle (`permit_bundle_digest`), per ADR 0020. |
| **Coverage** | Two machine-readable statements: `executed/observed/unobserved` for activity and `verified/claimed/unverified` for authority (independence, identity, policy, evidence). Missing required coverage is `INCOMPLETE` with reasons. |
| **Verifier provenance** | SLSA v1 provenance for a verifier run: builder id, inputs, run metadata, outputs/byproducts, signature. It proves who produced the evidence; it is not authority. |
| **Builder ID** | The pinned identity of the verifier/runner (workflow identity, deployment URI, or SPIFFE id) in verifier provenance. Unpinned builders are `claimed`, not `verified`. |
| **Resolved dependencies** | The immutable digests/commit SHAs (base/head/tree/policy/gates.lock/trust root/evidence inputs) that a verifier run used. Missing dependencies are INCOMPLETE. |
| **Invocation ID** | A unique id for one verifier run, recorded in provenance/receipt/ledger to prevent replay. |
| **Observe mode** | Local, zero-key feedback (`ch observe`, `ch trace --local`, shadow). It may say pass/block/incomplete but cannot authorize a merge; it is not runtime evidence. |
| **Enforce mode** | Signed evidence, exact landing object, permit, role separation, root/quorum, and authoritative ledger consumption. Only enforce can authorize a merge. |
| **LandingPort** | Provider-neutral adapter that supplies candidate trees, queue entries, landed results, and revert capability (GitHub merge queue, GitLab merge trains, Gerrit submit, serial queue). |
| **R0** | Lowest risk class: no reviewers; verifier + adjudicator + merger suffice — the only class auto-merged in the v0.1 preview. |
| **R1** | Tests-only scope requiring one registered reviewer plus hidden/verification evidence; a conditional risk acceptance that does not claim strong reviewer independence. |
| **R2** | Risk class requiring two reviewer attestations in distinct seats; independence is claimed, and verified only where registry/credential evidence supports it. |
| **R3** | Two distinct reviewer seats plus a root-signed standing grant; per-change root approval only for C0-critical. |
| **C0** | Authority class (internal "constitutional" framing; public language is gated by ADR 0045). By current classification: `root/**`, `spec/**`, and `.github/workflows/**`; gate code, policy, profiles, scripts, tools, build inputs, and test hooks are R2; pinned R2 changes are C0 by composition through `root/gates.lock`. ADR 0045 target terms: **C0-scoped** may proceed under a root-signed standing grant plus reviewer quorum; **C0-critical** always requires per-change root approval and is never auto-merged. |
| **gate** | The main-controlled decision point that verifies evidence/policy and issues permits; it never executes from the PR head. |
| **pin** | A machine-validated, digest-pinned upstream reference; unpinned upstream dependencies fail CI. |
| **gates.lock** | `root/gates.lock` pins gate scripts and epoch; its sha256 (`gate_digest`) is recorded in every permit. |
| **fail-closed** | Missing, stale, malformed, expired, downgraded, or ambiguous evidence denies the change; absence is never a pass. |
| **quorum** | Reviewer-only requirement per risk class (R0: 0, R1: 1, R2/R3: 2). Author and fixer identity are not quorum inputs. "Independent" means distinct claimed seats unless verified. |
| **attestation** | A signed claim by a principal occupying a seat, bound to change id, base/head, verdict, and expiry. Vendor/model/framework/context are self-reported unless provenance-signed; credential/trust-domain are not current fields. |
| **root approval** | The DSSE-signed approval by the offline root key for a C0 change, bound to C0 paths digest, policy digest, epoch, candidate/result tree, TTL, nonce, and root key id. |
| **RootManifest** | A signed, versioned, expiring statement of root/policy/spec/gate/verifier/merger/ledger/checkpoint keys and thresholds, with profile, `previous`, `epoch`, `activation_epoch`, revocations, successor, and `checkpoint_seq`. |
| **Deployment profile** | Basic (1-of-1 root/policy with risk acceptance), Standard (2-of-3 root/policy), or Regulated (3-of-5 root/separated custody). Thresholds vary by risk class; C0-critical is never a singleton. |
| **Threshold proof** | The manifest digest/epoch + key ids + signatures that meet the role threshold. A C0 approval/permit with a singleton root signature is refused. |
| **RootCheckpoint** | A separate signed object `(seq, issued_at, expires, state, manifest_digest, ledger_anchor)`. It is the freshness/anchor for the root manifest; `state` is `active|frozen|recovering`. The manifest references only `checkpoint_seq`, avoiding a circular digest. |
| **LedgerCheckpoint** | A separate signed object over `(ledger_seq, records_digest, issued_at, expires, root_manifest_digest, epoch)`. It has its own sequence space and is not compared to the RootCheckpoint sequence. |
| **Epoch** | A monotonic authority generation. Root/policy/spec/trust-root changes increment it; permits/approvals/grants with an old epoch are invalid. |
| **Root rotation** | A new RootManifest signed by a threshold of the old root and a threshold of the new root, with a version/epoch bump and re-signed policy/spec/gate artifacts. |
| **Freeze / rollback** | A frozen gate issues no new permits; older/expired root or evidence metadata is refused as INCOMPLETE. A signed checkpoint is the freshness anchor. |
| **profile** | The adopter-owned verification contract naming phases, cadences, risk requirements, and autonomy ceiling. |
| **externally_satisfied** | Profile field listing phases satisfied outside the gate (never `tests`); it shrinks the gate's authority set and changes the profile digest. |
| **author overlay** | Optional ADR 0009 deployment policy that supplies author aliases to exclude matching attestations. It is additional to reviewer quorum, not identity evidence or independence. |
