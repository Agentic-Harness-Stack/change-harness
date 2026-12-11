# Page audit: docs/design/permits/permit-signing.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (current implementation notes + reviewed target)
Audit state: claims-extracted
Doc reader: Kilo (batch1-doc-3, group 3)
Code verifier: unassigned

## Claims

| ID | Quote / line | Claim type | Presented as | Candidate implementation surface | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|---|
| C1 | "Current implementation notes for the local signing/consumption path. Production key custody, signed ledger events, and the required verdict check are target; see Residual limits." (L3-5) | status/scope | current + target | docs header; `src/change_harness/permit.py`, `src/change_harness/ledger.py` | — | pending | Page explicitly mixes current and target. |
| C2 | "Evidence and permits use separate signing keys" (L9) | behavior/authority | current | `src/change_harness/permit.py`, `src/change_harness/verification/permit.py` | — | pending | — |
| C3 | "evidence key ... EvidenceBundle" (L13) | authority/key role | current | evidence signing code | — | pending | — |
| C4 | "permit key ... MergePermit" (L14) | authority/key role | current | `scripts/permit_sign.py`, `src/change_harness/permit.py` | — | pending | — |
| C5 | "root key ... trust policy, revocation, C0" (L15) | authority/key role | current | root ceremony, `src/change_harness/root_approval.py` | — | pending | — |
| C6 | "The permit signature is **detached**: the permit JSON is signed as a blob, and the cosign bundle is stored next to it. `signatures` in the permit may be empty; the detached bundle is the signature." (L17) | schema/behavior | current | `src/change_harness/permit.py`, `scripts/permit_sign.py` | — | pending | — |
| C7 | "`ch verify`/`ch consume` require: `--public-key PATH --public-key-digest sha256:<pem-file-digest>` `--permit-public-key PATH --permit-public-key-digest sha256:<pem-file-digest>`" (L21-26) | command/fields | current | `src/change_harness/cli/main.py`, `src/change_harness/verification/permit.py` | — | pending | — |
| C8 | "The workflow path reads the digests from `root/gates.lock`." (L28) | behavior/path | current | `.github/workflows/`, `scripts/permit_verify.py` | — | pending | — |
| C9 | "The local CLI path accepts caller-supplied key files and digests and only checks that the key file matches the supplied digest; it does **not** compare the digest to `gates.lock`." (L28) | behavior/authority | current | `src/change_harness/cli/main.py` | — | pending | — |
| C10 | "Treat local CLI keys as operator-supplied trust, not root-pinned trust." (L28) | authority | current | CLI verification path | — | pending | — |
| C11 | "The CLI reads the bundle and permit bytes once, parses those bytes, and passes the same bytes to cosign via a temporary file. It does not re-read the files between structural verification and signature verification." (L32) | behavior/timing | current | `src/change_harness/permit.py`, `src/change_harness/verification/permit.py` | — | pending | TOCTOU guarantee. |
| C12 | "`ch consume` verifies before writing: bundle/permit structure and bindings; permit phase is `consumption`; evidence signature; permit signature; trusted key digests." (L36-42) | behavior/order | current | `src/change_harness/verification/permit.py`, `src/change_harness/ledger.py` | — | pending | Five verification classes claimed. |
| C13 | "Only then does it write the single-use ledger record. A forged or unsigned permit is refused and the ledger remains empty." (L44) | behavior/order/authority | current | `src/change_harness/ledger.py` | — | pending | Single-use property. |
| C14 | "permit issue -> sign evidence with evidence key -> sign permit with permit key -> ch consume (verifies both, then consumes) -> ch verify with ledger = verdict PASS / conclusion success / exit 0" (L48-55) | behavior/order | current | `scripts/permit_issue.py`, `scripts/permit_sign.py`, `src/change_harness/verification/permit.py` | — | pending | Order and exit code. |
| C15 | "forged/minimal permit -> REFUSED, no ledger write" (L59) | behavior | current | `src/change_harness/ledger.py` | — | pending | — |
| C16 | "tampered permit -> cosign failure" (L60) | behavior | current | cosign verification path | — | pending | — |
| C17 | "wrong key digest -> refusal" (L61) | behavior | current | `src/change_harness/verification/permit.py` | — | pending | — |
| C18 | "missing signature bundle -> non-success" (L62) | behavior | current | `src/change_harness/verification/permit.py` | — | pending | — |
| C19 | "replay/request mismatch -> rejected" (L63) | behavior | current | ledger consumption | — | pending | — |
| C20 | "Permit audit fields are only partly derived: `epoch`/`gate_digest` come from `root/gates.lock`, `revocation_digest` from `root/revocations.json`, and `app`/`installation` from CLI/workflow inputs" (L67) | schema/derivation | current | `scripts/permit_issue.py`, `src/change_harness/permit.py`, `root/gates.lock`, `root/revocations.json` | — | pending | — |
| C21 | "`authority_set_hash` is real for non-R0 and legacy/placeholder for R0, while issued-time `ledger_seq` remains advisory" (L67) | schema/behavior | current | `src/change_harness/permit.py` | — | pending | — |
| C22 | "Ledger events are hash-chained but unsigned; reports have no receipt and are not chained (D-07/G-07)." (L67) | behavior/security | current | `src/change_harness/ledger.py`, reporting | — | pending | — |
| C23 | "A1 uses `--insecure-ignore-tlog=true`; there is no transparency-log audit." (L68) | behavior/security | current | A1 workflow/signing path | — | pending | "A1" is not defined on this page; ambiguity. |
| C24 | "The reference repository carries committed preview evidence/permit public keys and a signed v0.1 trust policy, but it has no active root private key (ADR 0037/0040); production key custody and consumer root signing are target." (L69) | authority/custody | current + target | `root/`, `policies/`, root ceremony | — | pending | — |
| C25 | "The v0.1 preview reported a required verdict and signed-report auto-merge." (L70) | historical behavior | historical | release/ruleset history | — | pending | Historical claim; do not compare to current ruleset. |
| C26 | "The live ruleset now requires only `test`, `test-311`, and `ledger-integrity`" (L70) | live control/count | current | repository ruleset / branch protection | — | pending | "only" may hide other required contexts; verify exact live set. |
| C27 | "with an `always` bypass" (L70) | live control/authority | current | repository ruleset bypass | — | pending | — |
| C28 | "and no `change-harness/verdict`/root-approval check" (L70) | live control/authority | current | repository ruleset | — | pending | — |
| C29 | "(#672 closed without applying it); the required verdict remains target" (L70) | historical/status | historical + target | issue #672, ruleset | — | pending | Two claims in one quote: historical closure and target capability. |
| C30 | "A receipt is evidence; a permit is authorization. The reviewed target keeps them separate" (L74-75) | authority/schema | target | `src/change_harness/receipt.py`, `src/change_harness/permit.py` | — | pending | ADR 0045 target. |
| C31 | "EvidenceEnvelope ... collector/verifier ... No" (L79) | authority/schema | target | `src/change_harness/evidence/`, `src/change_harness/dsse.py` | — | pending | — |
| C32 | "ReviewAttestation ... reviewer seat ... No (quorum input)" (L80) | authority/schema | target | `src/change_harness/attestation.py` | — | pending | — |
| C33 | "ACA ... collector/agent adapter ... No (observation)" (L81) | authority/schema | target | `src/change_harness/attestation.py` | — | pending | — |
| C34 | "Permit ... gate/root-authorized signer ... **Yes**" (L82) | authority/schema | target | `src/change_harness/permit.py` | — | pending | — |
| C35 | "DecisionReceipt ... gate (detached bundle) ... No (records decision)" (L83) | authority/schema | target | `src/change_harness/receipt.py` | — | pending | — |
| C36 | "LandingReceipt ... merger/observer; names detached permit bundle (ADR 0020) ... No (records landing)" (L84) | authority/schema | target | `src/change_harness/receipt.py` | — | pending | — |
| C37 | "The permit references the evidence/ACA digest; ACA never references a permit (no circularity)." (L86-87) | schema/behavior | target | `src/change_harness/permit.py`, `src/change_harness/attestation.py` | — | pending | — |
| C38 | "The permit carries repo/change, base/head/candidate tree, policy digest, evidence-set digest, nonce, epoch, expiry, audience, and ledger anchor." (L88-89) | schema/fields | target | `src/change_harness/permit.py` | — | pending | — |
| C39 | "A decision receipt names a detached signature bundle; it carries no embedded signature (ADR 0020) and is not authority. A consumer must verify the separate permit and ledger consumption." (L90-92) | schema/authority | target | `src/change_harness/receipt.py`, ledger verification | — | pending | — |
| C40 | "Current detached signing/consumption remains a preview until the split objects, candidate tree, and authoritative ledger exist." (L93-94) | status/authority | current + target | `src/change_harness/permit.py`, ledger | — | pending | — |

## Scope notes

- Lifecycle is mixed. The page header and "Current implementation notes" describe the local path as current; the "Reviewed target: split objects (ADR 0045)" section is explicitly target. Historical claims C25 and C29 describe v0.1 preview and issue #672.
- Ambiguities flagged:
  - "A1" (C23, L68) is not defined on this page.
  - C26 says the live ruleset requires "only `test`, `test-311`, and `ledger-integrity`"; the word "only" should be checked against the exact live required-check set, including any contexts not listed.
  - C6 says `signatures` in the permit may be empty while C39 says a decision receipt carries no embedded signature; these are different objects and should not be conflated.
  - C29 combines a historical issue status and a target capability in one sentence.
  - The "preview" boundary at C40 is a current/target status claim, not a pure schema description.
- Candidate implementation surfaces are hypotheses for the Code Verifier, not verification results. No source or existing docs were modified.
