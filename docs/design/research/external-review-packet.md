# External review packet

Status: **review packet**, 2026-12-13. This prepares an independent review; it is
not a review result, certification, or claim of external validation.

Related: [design contract](../design-contract.md),
[design assurance plan](design-assurance-plan.md),
[public profile](../verification/public-profile.md),
[formal model](../verification/formal/landing-model.md),
[conformance vectors](../verification/conformance-vectors.md),
[standards claim register](standards-claim-register.md).

## 1. What to review

Independent reviewers should test the design, not the implementation claims:

1. **Product/authority** — exact-landing wedge, OSS/Enterprise boundary, R1–C0,
   role separation, author/agent seat independence.
2. **C0/root** — ADR 0053 profiles: `single-owner` owner-signed root approval
   via verdict and no separation claim; `multi-custodian` per-change root + two
   C0-scoped seats, verified independent/security seat, no C0 grant,
   threshold/epoch/freeze/reissue.
3. **Evidence** — subject binding, raw/claimed/verified, executed/observed/
   unobserved, required-type matrix, self-graded test isolation, incomplete
   never passes.
4. **Landing** — subject-only object ID, candidate-tree binding, LEASE_ACQUIRED
   authorization, CONSUMED after forge, replay/takeover/fencing, incident.
5. **Ledger/root** — checkpoint seq+digest/anchor, freeze record, truncation,
   receipt/ACA separation.
6. **Interoperability** — public profile, DSSE/JCS, required-type mapping,
   VerificationBundle, executable R2 corpus, external producer/consumer.

Output format: verdict per area, P0/P1 findings with exact file/section, attack
or failure trace, and a concrete fix. No generic praise; no code-only findings
unless they invalidate a design claim.

## 2. Evidence index

| Evidence | Path | Status |
|---|---|---|
| Design contract | `docs/design/design-contract.md` | target synthesis |
| C0 model | `docs/design/authority/c0-definition.md` | target, current route not live |
| Landing state model | `docs/design/admission/landing-authority.md` | target/current gap labels |
| Public profile | `docs/design/verification/public-profile.md` | draft target |
| R2 design corpus | `docs/design/verification/fixtures/public-profile/` | executable design fixtures |
| Fixture test | `tests/contract/docs/test_public_profile_fixtures.py` | passes locally |
| Formal bounded model | `tests/formal/landing_model.py` | bounded model; not TLA+ |
| Conformance vectors | `docs/design/verification/conformance-vectors.md` | illustrative + one executable corpus |
| Ledger signature vector | `tests/fixtures/ledger-event-signature.json` | cross-language Node/Python |
| Design decision register | `docs/design/research/design-decision-register.md` | 43 decided, 4 recommended, 0 open |
| C0 code blockers | `docs/design/design-contract.md` §16 | recorded, not fixed |

Reviewers must assume all target capabilities are **not live** unless a current
implementation test or root-owned artifact proves otherwise.

## 3. Conformance protocol

For an external producer/consumer:

1. implement or consume `EvidenceCollection` + `EvidencePolicy` + `EvidenceSummary`
   using the draft profile;
2. pass positive R2 fixture semantics and reject:
   missing required type, wrong candidate, forged signer, one-seat quorum,
   expired evidence, tampered collection, replay;
3. emit/consume a DSSE envelope with JCS payload and PAE signatures;
4. bind a `VerificationBundle` to root/checkpoint/freeze/ledger/seat registry;
5. publish test evidence and a reproducible command.

No interop claim is valid until an external producer and an independent consumer
both pass and reject the negative cases.

## 4. Benchmark protocol

Minimum corpus: forged check, self-graded test, wrong candidate, stale base,
replay, permit tampering, duplicate/non-independent seat, root freeze, key
rotation, prompt-injection-in-repo, partial landing.

Baselines: GitHub rulesets + merge queue, cosign/Sigstore, Chainloop/Witness,
Skylos PR gate, PR-Agent/OpenQodex review. Record versions and fixtures.

Metrics: false allow, false deny on a separate benign corpus, INCOMPLETE rate,
time-to-decision, evidence completeness, replay success, reviewer time,
operator intervention. Publish method and raw results, not only a headline
score. An external team must reproduce the verdicts.

## 5. Known external blockers

- D8: first external producer/consumer and independent consumer.
- D6: neutral namespace/home for ACA.
- `spec/public/profile.md` and versioned JSON Schema `$id` publication.
- C0Approval v2, lease/fencing, test isolation, root-pinned ledger key
  implementation.
- Formal TLA+/Alloy model, independent security/distributed review, benchmark.

Until these close, the design may be described as **target/internal**, not
“externally validated”, “industry-leading”, or “conforms”.
