# Page audit: docs/adr/0045-local-first-evidence-observation.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (Proposed target decision; explicitly not current enforcement)
Audit state: design-judged
Doc reader: Kilo (batch4-target-3)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: explicit. The header says "Status: Proposed, Target, 2026-12-10" (L3), and the
review record closes with "This is a design decision, not an implementation claim. It
does not enable R1+ or change the current v0.1 authority" (L145-148). The page does not
present the target objects or commands as current. A related page
(`design/architecture/runtime-contract.md` R15/R16/R18) does present `ch trace` as
current; that is a separate page defect, not this ADR.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: Proposed, Target, 2026-12-10 ... This is a design decision, not an implementation claim. It does not enable R1+ or change the current v0.1 authority." (L3, L145-148) | status | target | Same page L3, L135-148; `docs/adr/status.json` 0045 (Proposed, implementation `none`, scope `target`). | verified | Correctly labeled. No implementation is implied. |
| C02 | "The 2026-12-10 teardown found a consistent adoption pattern in the three closest projects: Chainloop `trace run --local` ... Skylos ... Microsoft AGT ..." (L13-22) | research/external | current research | `docs/reports/audits/2026-12-10-competitor-teardown.md`; `docs/design/research/competitor-design-adoption.md:1-12`; both exist and are dated 2026-12-10. The external product behavior itself is not independently re-verified here. | verified | The source documents exist and support the context. External claims remain teardown evidence, not repository facts. |
| C03 | "Change Harness has a stronger authority model ... but its first value requires Apps, secrets, and a root. It also has no agent-session evidence and no first-class decision receipt." (L24-29) | current gap | current | Enforce workflows use `environment: admission` with the 10 App/evidence/permit secrets (`verdict.yml:329,905`; `change-harness-enforce.yml:475,1368`); no agent-session trace or `DecisionReceipt` type exists (repository grep); `src/change_harness/verification/receipt.py` is a merge/landing receipt with different fields. | verified | The adoption gap is real. "Root" is a target/enforce dependency; the current reference is no-root. |
| C04 | "Two explicit modes with distinct evidence paths. `observe` produces local, unsigned evidence and an observation receipt ... it cannot allow a merge. `enforce` produces signed evidence and a permit bound to the landing object ... enforce ... never reads unsigned local artifacts, commit trailers, or hook events. A forged local PASS must be denied by test." (L33-40) | authority/behavior | target | No `trace` subcommand, no observation receipt, and no observe/enforce split in code; `ch observe` exists but is a read-only admission dry run (`src/change_harness/cli/main.py:1652-1661`), not a local evidence mode. No forged-PASS test exists. | not-applicable | Target only. The design is sound; the required negative test is a prerequisite, not a current claim. |
| C05 | "`ch trace init --local` writes an in-toto statement and an observation receipt under `.git/change-harness/` with no login, control plane, or root. It records agent identity, model, session ID, transcript digest, tool-trace digest, redaction metadata, and commit trailer. It is explicitly non-authoritative." (L41-45) | command/schema | target | `ch --help`/`main.py` parser list has no `trace` command; no `.git/change-harness/` writes, no observation-receipt schema, and no session/transcript fields were found in `src/` or `spec/`. | not-found | Target only. The related `design/architecture/runtime-contract.md` finding R15 already records the missing `ch trace`. |
| C06 | "INCOMPLETE never passes; coverage is first-class ... Receipts state `executed/observed/unobserved` for activity and `verified/claimed/unverified` for authority ... An empty or partial evidence set never becomes a silent pass." (L46-51) | coverage/schema | target | No occurrence of either enum set in `src/` or `spec/`; only design pages (`docs/adr/0045...:49-50`, `docs/design/verification/trusted-verifier.md:101-102`). | not-found | Target only. The fail-closed principle matches the existing verifier, but the receipt coverage fields do not exist. |
| C07 | "Split objects; a receipt is not authority. EvidenceEnvelope, ReviewAttestation, Permit, DecisionReceipt, LandingReceipt, and ACA are separate objects linked by digest ... only a gate/root-signed permit bound to the landing object and consumed against the authoritative ledger authorizes." (L52-59) | authority/schema | target | Current permit and merge receipt exist (`src/change_harness/verification/permit.py`, `verification/receipt.py`); no EvidenceEnvelope, DecisionReceipt, or ACA type exists. ADR 0020 and `design/permits/permit-signing.md` describe the split as target. | not-applicable | Target only, except the current permit+ledger authorization rule. The split is correctly not presented as current. |
| C08 | "Agent hooks are capture-only evidence producers. `ch hooks install` supports Claude Code, Codex, and Cursor ... Missing or failed hooks are a coverage gap (`INCOMPLETE`), never a pass. Hooks do not become a generic secret/package firewall." (L60-67) | command/behavior | target | No hooks installer or hook configuration code was found; the competitor adoption doc lists hook patterns as "port patterns" (`docs/design/research/competitor-design-adoption.md:82`). | not-found | Target only. Capture-only and fail-closed are good constraints; no implementation exists. |
| C09 | "Agent Change Attestation (ACA) is pre-merge observation; LandingReceipt is post-merge ... Use a Sigstore bundle v0.3 whose signature covers the DSSE PAE ... Adopt Git AI standard v3 ... Map to CycloneDX AIBOM and SPDX 3 AI profile. Publish schema, test vectors, and a conformance suite." (L68-80) | schema/standards | target | No ACA implementation or schema; `src/change_harness/verification/keyless.py:1-15` already targets Sigstore bundle v0.3 for keyless attestations; `src/change_harness/evidence/dsse.py` has DSSE PAE primitives; no AIBOM mapping. | not-applicable | Target only. The DSSE/Sigstore primitives reduce implementation risk, but the ACA object and conformance suite do not exist. |
| C10 | "Add `ch policy init|lint|eval|test` ... The simple YAML default policy is the first-run experience; OPA/CEL is the enforce authority; schema, validator, and runtime are generated from one source and parity-tested." (L81-84) | command/policy | target | No `policy` subcommand in the CLI; OPA parity/shadow support exists (`policies/parity/policy.rego`, `tests/integration/gate/test_opa_shadow.py`, `tests/integration/gate/test_opa_bundle.py`). | not-applicable | OPA is partially present for parity/shadow; the `ch policy` developer loop and single-source generation are target. |
| C11 | "Landing authority is a prerequisite for the enforce claim. A permit binds `(repo, base, head tree, candidate/landing-group tree, diff, policy, evidence, epoch, expiry)`; a provider-neutral LandingPort binds queue/train/submit candidates; the gate ledger is the single authoritative ledger ... Until that is real, the product must say 'merge-group gate outcome', not 'exact-tree queue binding'." (L85-92) | landing/authority | target | `docs/design/admission/landing-authority.md:1-12` (reviewed target design); base permit has no candidate tree (`git show 2420fd8:src/change_harness/verification/permit.py:143-174`); base ledger events are optionally signed, not a signed checkpoint chain (`git show 2420fd8:src/change_harness/verification/ledger.py:211-232`). Post-base 9ed5142 (#773) adds candidate-tree binding. | not-applicable | Target prerequisite, correctly not claimed. The candidate-tree half began landing after the audit base; the LandingPort, authoritative ledger, and queue/train model remain absent. |
| C12 | "Source reuse follows the upstream rules. Prefer pinned CLI/JSON adapters for Chainloop, Skylos, Bernstein, and git-ai. Port small, license-compatible primitives only with attribution, pin, manifest, conformance, and a documented exit. Cordum is BUSL-1.1: design-only, no code or close paraphrase. No copied code enters a C0 path without a root-approved ADR. No evidence vendor becomes the trust root." (L93-98) | licensing/reuse | target | `docs/design/research/competitor-design-adoption.md:110-115,386-402`; `docs/design/research/upstream-adoption.md`; no Chainloop/Skylos/Bernstein/git-ai adapter code exists. | not-applicable | Target reuse policy; no adapters are implemented. The Cordum BUSL constraint is documented but not exercised. |
| C13 | Consequences: "The first-minute experience no longer needs GitHub Apps, secrets, or a root ... Local evidence cannot be used by a merger ... Receipts no longer double as permits ... Agent hooks create a new trust boundary ... ACA, DecisionReceipt, Permit, and LandingReceipt become public, versioned contracts." (L102-119) | consequences | target | Same page L102-119; `docs/program-status.md:5-10`; no implementation of the target commands/objects. | verified | Accurate as target consequences. They are not current behavior. |
| C14 | "Six expert roles (vision, security, distributed systems, agent safety/standards, developer experience, product strategy) reviewed this ADR ... All returned APPROVE WITH CHANGES; this revision incorporates their required changes." (L135-143) | governance/review | review record | Same page L135-143; `docs/design/research/competitor-design-adoption.md:460-470` records the same role review. | not-applicable | Governance record; the review itself cannot be independently reconstructed from repository contents. |

## Findings

- The ADR is well labeled and internally disciplined: observe is non-authoritative,
  enforce needs a signed permit and ledger, receipts are split from permits, missing
  evidence is INCOMPLETE, and hooks are capture-only. Those are the right security
  constraints for a local-first adoption surface.
- The observe-mode slice is separable and high-value: it needs no root, App, or control
  plane, and it addresses the first-minute adoption gap identified on the page. The
  enforce half is not separable from landing authority, the root lifecycle, and the
  authoritative ledger.
- Nothing in the ADR is implemented. There is no `trace`, `hooks`, or `policy`
  subcommand; no observation receipt, ACA, DecisionReceipt, or coverage enums; no
  `.git/change-harness/` writer; and no forged-local-PASS test. The current `ch observe`
  is a read-only admission dry run, not the ADR's observe mode.
- The existing DSSE primitives and the keyless Sigstore bundle v0.3 support are useful
  building blocks (`src/change_harness/evidence/dsse.py`,
  `src/change_harness/verification/keyless.py`), but they are attestation/verification
  primitives, not the ACA/observation-receipt contracts.
- The page correctly defers enforce: C11 makes landing authority a prerequisite and
  warns against claiming exact-tree queue binding. The base permit lacks the candidate
  tree; the base ledger does not have the target signed-checkpoint chain. Post-base #773
  begins the candidate-tree binding.
- C09's standards claims (Git AI standard v3, CycloneDX AIBOM, SPDX 3 AI profile) are
  design mappings, not implemented formats. The "public word constitutional" gate is
  consistent with `docs/design/authority/c0-and-root.md:185-186`.
- C14 is a review record, not a testable claim. It should not be used as independent
  approval evidence by the Architecture Review Group.
- Target claims correctly not implemented (not stale): C04-C12 are all explicitly target
  and absent. No target claim is contradicted by a current implementation claim except
  the naming collision with `ch observe`, which this page does not mislabel.

## Dependencies and blockers

- Owner acceptance of ADR 0045 (Proposed) and a decision on the observation-receipt/ACA
  schema and versioning.
- Landing authority (`docs/design/admission/landing-authority.md` is reviewed target;
  LandingPort, queue/train binding, and authoritative ledger are absent).
- ADR 0046 root lifecycle and root ceremony for enforce identity/epoch binding.
- ADR 0047 verifier provenance and ADR 0048 evidence collection for the enforce evidence
  contract; both are Proposed.
- #672 and the live verdict/root check for any enforce claim.
- Hook allowlist/versioning and a forged-local-PASS negative test before hooks can ship.
- A storage/retention decision for local traces and receipts.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | The first-minute adoption gap is real, and local observation is a defensible answer without weakening the authority model. |
| Authority/security fit | strong | Observe/enforce separation, receipt-not-permit, coverage honesty, and capture-only hooks fit the existing trust model. |
| Advancedness | strong | Split signed objects, per-field trust, ACA/LandingReceipt separation, and conformance vectors are advanced. |
| Dependency readiness | weak | Enforce needs landing authority, root lifecycle, verifier provenance, and evidence collection; all are target/Proposed. Observe is much closer. |
| Operability | adequate for observe; weak for enforce | Observe can be local and simple; enforce needs a ledger, root, and collector/verifier infrastructure. |
| Alternatives | strong | "Enforce only", "receipt as permit", "copy Skylos/Chainloop", and "AGT parser as authority" are all rejected with clear reasons. |
| Cost/benefit | high | The observe slice is high value at moderate cost; the full ACA/enforce stack is large and should be staged. |

## Proposed disposition

- `recommendation`: **implement-later**, staged as observe-first. Do not implement the
  enforce-coupled ACA/landing/ledger work until the architecture packets accept the
  dependencies.
- `drift_type`: `valid-unimplemented` for the target objects/commands. No sync-drift on
  this page; its current/target labeling is correct.
- `repair_target`: implementation for the observe slice; no page repair required. The
  related `runtime-contract` page needs its own current/target repair (already reported).
- `owner_decision`: yes for accepting ADR 0045 (Proposed), the receipt/ACA schema, and
  the hook allowlist boundary.
- Prerequisites: (a) accept ADR 0045 and choose the observation-receipt schema; (b)
  implement `ch trace --local` + `.git/change-harness/` with redaction and coverage; (c)
  add the forged-local-PASS negative test; (d) keep `ch observe` and the new trace mode
  distinct in help/docs; (e) defer ACA/enforce until landing authority, root ceremony,
  #672, ADR 0047/0048, and the authoritative ledger exist.
- Next action: Architecture Review Group packet below. No source, design, workflow, root,
  ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-03.
- **Pages/claims**: `adr/0045` C04-C12; related `design/architecture/runtime-contract`
  R15/R16/R18, `design/admission/landing-authority`, `adr/0047`, `adr/0048`.
- **Decision requested**: Accept ADR 0045 and authorize an observe-only first
  implementation, or defer the whole ADR until the enforce dependencies exist?
- **Options**:
  - A. Accept observe-first: `ch trace --local`, observation receipt, coverage enums,
    forged-PASS test; defer ACA/enforce.
  - B. Accept the full ADR and implement enforce only after landing authority/root/
    evidence collection are live.
  - C. Defer ADR 0045 until the owner prioritizes adoption over admission enforcement.
- **Evidence**: target is explicitly labeled; no implementation; existing DSSE/keyless
  primitives; landing/root/provenance/collection dependencies; runtime-contract page
  already flags the `ch trace` mismatch.
- **Recommendation (proposed)**: A, with the enforce half explicitly deferred and the
  observation receipt marked non-authoritative in schema and tests.
- **Decision owner**: owner + architecture/security review; 2/3 quorum; no C0 change
  until a root exists.
