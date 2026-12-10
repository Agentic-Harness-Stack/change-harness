# Design consistency audit — 2026-12-10

Status: point-in-time audit. Scope: `docs/glossary.md`, `docs/rfc/0001-change-harness.md`,
all active pages under `docs/design/**`, and the ADRs that define admission,
permits, receipts, root, merge, and the target service. Historical pages are
marked historical and were checked for misleading current claims, not rewritten.

Method: read every active design page and the relevant ADRs; extract normative
terms; cross-check the object model, status labels, authority claims, and
current/target state. Fixes are documentation-only; no code changed.

## Conflicts found and resolved

| # | Conflict | Resolution |
|---|---|---|
| 1 | **Receipt** meant both the landed-result record (ADR 0020) and a new gate decision record (ADR 0045); a "signed receipt" could look like authority. | Split **DecisionReceipt** (gate decision, names a detached signature bundle) and **LandingReceipt** (post-merge record, names `permit_bundle_digest`). Both carry `signatures: []` and neither authorizes; only a permit + ledger consumption does. Updated glossary, ADR 0045, role contract, permit-signing, runtime-contract, trusted-verifier, ADR 0020 note, ADR 0043. |
| 2 | Role contract said author identity is "never" an admission input, while the optional `author-principal-mapping` overlay consumes author aliases. | Base admission contract remains author-agnostic. The optional ADR 0009 overlay excludes matching attestations as additional deployment policy; it is not identity evidence, independence, or part of the base contract. Updated role contract, ADR 0009, c0-standing-grants, glossary. |
| 3 | Independence claims required credential/trust domain, but `Attestation` has no such fields (ADR 0005 vs ADR 0009, c0-standing-grants, RFC). | Standardized `claimed` vs `verified`; base contract checks distinct claimed principal/seat and self-reported vendor/model/framework/context. Credential/trust-domain verification is a target schema, never a current claim. Updated role contract, ADR 0005, ADR 0009, c0-standing-grants, upstream-adoption, RFC historical note, glossary. |
| 4 | `result_tree_sha` was used as if it were the PR head tree, while the target authorizes a candidate/landing tree. | Defined the **landing object** and candidate/result tree; `result_tree_sha` = candidate/landing tree, not PR head. Added notes to c0-and-root, ledger, merger-identity, ADR 0013, ADR 0018, ADR 0020, control-plane spec. |
| 5 | "A C0 change requires root approval" conflicted with C0-scoped standing grants. | Split **C0-scoped** (root-signed standing grant + reviewer quorum, no per-PR root) and **C0-critical** (per-change root approval, never auto-merge). Updated role contract, c0-and-root, c0-standing-grants, ADR 0005/0009, upstream-adoption, glossary. |
| 6 | Target references stopped at ADR 0041-0044; ADR 0045 was not in the target index. | Design index now distinguishes ADR 0041-0044 (final-state service) and ADR 0045 (reviewed local-first evidence/landing target). Updated design index, coverage matrix, architecture/adoption/hosts/research references. |
| 7 | Sigstore envelope wording said "DSSE inside bundle" while the implemented keyless mode signs PAE as `messageSignature`. | Standardized: Sigstore bundle v0.3 whose signature covers the DSSE PAE; current keyless mode uses `messageSignature`; an embedded `dsseEnvelope` is allowed only when the verifier enforces its type/PAE; no custom envelope. Updated ADR 0045, competitor-design-adoption, keyless-signing-mode note. |
| 8 | ADR 0009 was "Proposed/none" while the role contract says author inputs were retired in the current admission path. | ADR 0009 remains Proposed for root/C0 acceptance, but implementation is recorded as **partial**: author inputs retired, advisory self-review CLI remains outside admission. Updated ADR header, status.json, ADR index. |
| 9 | Historical pages use retired terms (independent reviewer, result tree, receipt) without a warning. | Added a history index note: historical pages are not current guidance; glossary/ADR 0040/0045 and current contracts win. |
| 10 | Verdict values mixed `allow/block/incomplete`, `PASS/BLOCKED/INCOMPLETE`, and lowercase check statuses. | Standardized: verdict `PASS/BLOCKED/INCOMPLETE`; per-check status `pass/fail/incomplete`; both are fail-closed. Policy decision remains `allow/deny/escalate`. Updated glossary and split-object schema. |

## ADR 0046-0048 addendum

The TUF/Tekton Chains/Witness contracts were added after the first audit and
reviewed by four roles (security/crypto, distributed systems, standards/agent
safety, product/strategy). Changes incorporated:

- RootManifest profiles (Basic/Standard/Regulated), content-derived key ids,
  per-side rotation verification, separate checkpoint object with freshness,
  activation/drain, threshold proofs, recovery/succession, and an explicit
  no-snapshot/targets scope limit.
- Observer-signed verifier provenance with no signing key in the test sandbox,
  immutable input snapshot, candidate tree in resolved dependencies,
  nonce/epoch/root/checkpoint binding, builder derivation, hosted-runner
  coverage, no circular decision digest, and a minimum v0.
- Enforce-only EvidenceCollection/EvidencePolicy, JCS full-collection digest,
  per-item subject binding, policy id/audience/epoch, registry reuse, raw
  exclusion, strict Rego, coverage/multiplicity, retention/offline staleness,
  and explicit non-goals (`artifactsFrom` not implemented).
- Canonical field names: `root_manifest_digest`, `epoch`, `checkpoint_seq`,
  `evidence_collection_digest`, `verifier_provenance_digest`.

Residual target risks: at/above-threshold root capture, observer/platform
compromise, offline trusted time/revocation, batch-tip evidence, and root
custody operations. These are stated in the contracts and remain target, not
live.

## Remaining open items (explicitly not "fixed" by prose)

- ADR 0045 is a **reviewed target**; observe/enforce separation, split objects,
  coverage, capture-only hooks, landing authority, and the authoritative ledger
  are not live. ADR 0040 remains the current authority.
- The live ruleset still lacks the verdict/root-approval check (#672); C0 is
  not exercised in the reference repository.
- Exact-tree queue binding is target; current direct/merge-group behavior must
  not be described as a full landing authorization.
- Some accepted ADRs (0005, 0013, 0020) carry inline amendment notes rather than
  rewritten decisions; the decision record is preserved.
- `docs/design/research/**` plans are reference/backlog, not authority; they may
  still use shorthand terms where the glossary disambiguates.

## Verification

- 46 docs/ADR/layout contract tests pass.
- `tools/check_docs_integrity.py` passes (no broken links, duplicate dirs, or
  missing plan refs).
- `tools/check_encoding.py` passes.
- No code, workflow, pin, or gate file changed by this audit.
