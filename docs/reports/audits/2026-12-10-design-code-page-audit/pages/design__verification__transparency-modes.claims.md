# Page audit: docs/design/verification/transparency-modes.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (current offline mode + ADR 0045 target)
Audit state: claims-extracted
Doc reader: batch1-doc-5 (Doc Reader)
Code verifier: unassigned

## Scope notes

- Lines 6-30 describe current behavior plus one explicit target item (transparency result recording); lines 32-39 are normative design rules; lines 41-48 are the reviewed ADR 0045 target.
- IDs are page-local (`T` prefix).
- Ambiguities: line 8's "Current ... verification uses cosign with `--insecure-ignore-tlog=true`" does not say whether all three verifiers (evidence, permit, report) invoke cosign directly or via a wrapper. Lines 23-25 mix a target requirement with a current gap statement; split is noted in the claim. Rule claims are normative and presented as "current (normative)" rather than implementation status.
- No code agreement was assessed; Evidence entries list candidate implementation surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| T1 | "Change Harness has two evidence-trust modes. The mode is a trust statement, not a cosmetic flag." (L3-4) | count/architecture | current | candidate: verification mode handling | not-checked | Verify exactly two modes and that mode is semantically enforced |
| T2 | "Current evidence, permit, and report verification uses cosign with `--insecure-ignore-tlog=true`." (L8-9) | command/flag | current | candidate: cosign invocation(s) in verification paths | not-checked | Check flag appears on all three verification paths |
| T3 | "Trust comes from the pinned public key/trust root and the signed payload." (L10) | authority/crypto | current | candidate: trust-root/pinned-key config | not-checked | Check pinned key/trust root is the verification anchor |
| T4 | "This is acceptable only when the deployment explicitly accepts an offline trust root and records that choice. It does **not** provide a transparency-log inclusion proof or a trusted timestamp." (L11-13) | behavior/authority | current | candidate: deployment policy/recording | not-checked | Check whether offline acceptance is recorded; check no inclusion/timestamp guarantee |
| T5 | "`scripts/ops/opa_bundle.py` and the existing workflow evidence path use this mode." (L14) | path | current | candidate: `scripts/ops/opa_bundle.py`, workflow evidence path | not-checked | Confirm both use offline mode |
| T6 | "`tools/verify_sigstore_bundle.py --mode offline` makes the choice explicit." (L15) | command/flag | current | candidate: `tools/verify_sigstore_bundle.py` | not-checked | Check `--mode offline` support |
| T7 | "A Sigstore bundle carries a Rekor inclusion proof (and, when configured, an RFC3161 timestamp)." (L19-20) | behavior/schema | current | candidate: bundle parsing | not-checked | Check inclusion proof and optional RFC3161 handling |
| T8 | "Verification must check the inclusion proof against the configured trust root and reject a bundle that only has a signature." (L21-22) | behavior/authority | current (requirement) | candidate: `tools/verify_sigstore_bundle.py` online mode | not-checked | Check rejection of signature-only bundles |
| T9 | "**Target:** the verification result and mode must be recorded in the evidence/permit so a replay cannot silently downgrade to offline. Current schemas/verifier carry no transparency field, so this is not yet enforced." (L23-25) | schema/behavior | target (with current absence) | candidate: evidence/permit schemas, verifier | not-checked | Target requirement; verify no transparency field and no anti-downgrade enforcement today |
| T10 | "`tools/verify_sigstore_bundle.py --mode online` is a standalone verifier that requires the inclusion proof; it is not wired into admission." (L26-27) | command/behavior | current | candidate: `tools/verify_sigstore_bundle.py`, admission wiring | not-checked | Check online verifier exists and is not called by admission |
| T11 | "Online mode is not enabled by default; Rekor/timestamp wiring, result recording, anti-downgrade enforcement, and long-term trust-root handling remain OSS-033." (L28-30) | behavior/roadmap | current | candidate: mode defaults, OSS-033 scope | not-checked | Check default is offline/not online and list gaps |
| T12 | "Never describe an offline bundle as transparency-backed." (L34) | design rule | current (normative) | candidate: docs/receipts wording | not-checked | Normative rule; check claims/labels |
| T13 | "Never accept a mode downgrade without an explicit policy decision and a recorded reason." (L35-36) | design rule/behavior | current (normative) | candidate: verifier/admission policy | not-checked | Normative rule; check enforcement |
| T14 | "Do not add a second crypto verifier; use cosign/Sigstore bundle semantics." (L37) | design rule/architecture | current (normative) | candidate: crypto verification code | not-checked | Normative rule; check for duplicate verifier |
| T15 | "Keep the pinned trust root and timestamp material out of agent-writable paths; root/operator owns rotation." (L38-39) | permission/authority | current (normative) | candidate: trust-root/timestamp storage paths and rotation | not-checked | Check writability by agents and rotation ownership |
| T16 | "Offline mode must be recorded in the receipt/coverage, not inferred from a missing bundle. The receipt says \"transparency: offline, reason, policy digest\" and is `incomplete` for any claim that requires inclusion." (L43-45) | schema/behavior | target | candidate: receipt/coverage schema | not-checked | Target receipt fields and incomplete semantics |
| T17 | "Expired or unavailable evidence verifies as `incomplete`, never PASS." (L46) | behavior | target | candidate: evidence verification status mapping | not-checked | Target-only status rule |
| T18 | "A mode downgrade requires an explicit policy decision and a recorded reason; a silent fallback is a failure." (L47-48) | behavior/policy | target | candidate: admission/verifier policy | not-checked | Target anti-downgrade rule |

## Findings

- `T9` is the page's central current-vs-target gap: target requires recorded mode/result and anti-downgrade, while the page states current schemas/verifier have no transparency field.
- `T2` is ambiguous about whether each of evidence, permit, and report verification independently passes the flag or shares one helper.
- `T5` names `scripts/ops/opa_bundle.py` as production evidence-path behavior; that is a current-behavior claim despite living in an ops script.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: `T9`, `T16`-`T18` are target; `T9` and `T11` explicitly say enforcement/wiring is absent.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: yes
- Next action: Code Verifier to check cosign invocations, `scripts/ops/opa_bundle.py`, `tools/verify_sigstore_bundle.py` offline/online modes, admission wiring, and evidence/permit schemas against T2-T11.
