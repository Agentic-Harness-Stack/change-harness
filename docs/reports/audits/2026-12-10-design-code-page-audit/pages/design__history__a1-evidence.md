# Structural audit: docs/design/history/a1-evidence.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical (evidence-model snapshot)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; ADR status cross-check; release/status pages compared;
code paths referenced by the page inspected only where needed for labels.

Labeling: **mostly correct**. The banner (L3) says "Historical evidence-model
snapshot. Current v0.1 authority is ADR 0040; ADR 0042/0044 are the final-state
target." That prevents the body from being read as current enforcement, though
the body still uses present-tense "live" language.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Historical evidence-model snapshot. Current v0.1 authority is ADR 0040; ADR 0042/0044 are the final-state target." (L3) | lifecycle/status | historical | ADR status registry: 0040 Accepted/current; 0042/0044 target. ADR 0041/0043 are also target and are not mentioned. | verified | Label is adequate; 0041/0043 omission is incomplete but not misleading for evidence/custody. |
| C02 | "Use Sigstore/cosign with a CI evidence key. The root key certifies the evidence public key; the root key does not sign every PR." (L8) | design/authority | historical | Historical design choice; current v0.1 is no-root R0-only (ADR 0037/0040), so this is not a current reference-deployment claim. | historical-only | The banner supplies the required context. |
| C03 | Pinned cosign `v3.1.6`; Windows checksum; CI must install pinned cosign and verify checksum (L10-15). | dependency/version | historical | `docs/design/research/oss-integration-backlog.md:197` records cosign 3.1.4→3.1.6 and pin updates; version claim is consistent. Checksum was not re-run. | verified (version consistency) | This is a historical evidence model, not a current install contract. |
| C04 | EvidenceBundle is signed as a blob with `--insecure-ignore-tlog=true`; key-based signature without transparency-log audit; limitation explicit; A2 keyless later (L26-35). | security/limitation | historical | Page states the limitation; current transparency modes are documented separately. | verified as historical | Correctly does not claim transparency-log backing. |
| C05 | "OIDC provenance (live)": tokenless evidence; main-run verdict verifies JWKS/audience/repository/ref/workflow/run; PR #109 auto-merged at ledger seq 31/32 (L37-49). | status/control | historical snapshot | Current `docs/program-status.md:68-80` still describes main-run OIDC binding and key isolation; the exact PR/ledger history is a snapshot. | verified (current capability) / historical (event) | "live" means at snapshot time; current required-check status is separate. |
| C06 | "Production evidence/permit keys are generated, rotated, and stored in Actions secrets; ... signed permit issuance and pinned cosign are live in the verify/merge jobs. OIDC provenance is live as of PR #87." (L87-89) | status/security | historical current | `program-status.md` supports main-controlled evidence/OIDC, but the current ruleset does not require `change-harness/verdict` (#672). The secret claim is not verifiable from the repo. | partly verified / self-asserted | Should be read as an H1-era status, not a current enforcement claim. |
| C07 | Remaining work: independent signature over verify report; JUnit/log digests and hidden-test oracle; candidate-tree revalidation (L91-95). | gap/status | historical | Current review registry still tracks some related gaps (D-07 report signing, D-15 hidden oracle, D-06 merge queue). | consistent | The listed gaps remain directionally real; exact state has drifted. |

## Structural findings

- The banner correctly places the page in history and names the current authority
  and target ADRs. No target capability is presented as production now.
- The body's "live" claims are snapshot-relative. They are consistent with the
  main-run OIDC/key-isolation capability described in `program-status.md`, but
  they do not override the current ruleset fact that `change-harness/verdict` is
  not a required check. A reader should pair this page with `program-status.md`.
- The root-certifies-evidence-key model is historical: the reference repo is
  currently no-root/R0-only, and ADR 0037 records that it has no root private key.
  The banner's "current v0.1 authority is ADR 0040" is the correct control.
- No broken links or missing referenced pages.

## Dependencies

- ADR 0040/0042/0044 exist; the page does not link them, but the status registry
  confirms their statuses.
- The pinned cosign version is consistent with the OSS backlog.
- No repository dependency is claimed as current that would be broken.

## Disposition

**keep-labeled.** The historical banner is explicit. If the page is ever quoted
externally, add "not current required enforcement; see program-status" to the
banner and date the "live" claims, but no label change is required for this
batch.
