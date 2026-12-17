# Page audit: docs/operations/root/new-deployment-root.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main)
Audit bundle base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`; this page entered after that base (ledger triage base `3de7b8bb`)
Lifecycle: current owner runbook (selected path B), not executed
Audit state: code-verified
Doc reader: Kilo (wave2-2)
Code verifier: Kilo (wave2-2, same session; commands re-run read-only)

## Verification basis

- Read: `docs/operations/root/new-deployment-root.md`, `docs/design/authority/root-continuity.md`, `docs/design/authority/root-manifest-lifecycle.md`, `tests/contract/authority/root_2of3_setup.py`, `tests/contract/authority/root_trustees_validator.py`, `tests/contract/authority/test_root_2of3_setup.py`, `tests/contract/authority/root_state_audit.py`, `scripts/ceremony/root_ceremony.ps1`, `scripts/ceremony/root_sign_policy.ps1`, `src/change_harness/verification/trust_policy.py`, `root/trustees.yaml`, `root/trust-policy.json`, `root/trust-policy.bundle`.
- Commands run (read-only): `PYTHONPATH=src python3 tests/contract/authority/root_state_audit.py`; `PYTHONPATH=src python3 -m unittest tests.contract.authority.test_root_2of3_setup tests.contract.authority.test_root_trustees_validator` (4 OK).
- Current root state: `mode: solo`, `threshold: 1`, one trustee `root-2026-01`; audit output `state: historical-root-no-active-signer`, `c0.lock: False`, `external-anchor: False`, `signer-available: False`.
- Checked helper output naming (`root_2of3_setup.py:89`), validator requirements (`root_trustees_validator.py:38-43`), and trust-policy signature handling (`trust_policy.py:2479-2493,2786-2790`).

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **owner runbook**, selected path B, 2026-12-13. Not executed. The old 1-of-1 root is treated as retired; the new root is a **new deployment root**, not a recovery of the old identity." (L3-5) | status/authority | current | `root-continuity.md:115-117` records owner decision path B: old 1-of-1 root retired, new Standard 2-of-3 deployment root, not provisioned. Current `root/trustees.yaml:2-3` is still solo/1. | verified | The "not executed" label is accurate. |
| C02 | Old root `root-2026-01`, fingerprint `c6:6f:...:a3:75`; old private threshold unavailable. (L9-12) | identity/custody | current | `root/trustees.yaml:7,9` matches the id/fingerprint; `root_state_audit.py` reports `signer-available: False` and `state: historical-root-no-active-signer`. | verified | — |
| C03 | New root: new deployment identity, 2-of-3 offline, Standard profile; continuity none claimed; consumers must explicitly re-adopt the new fingerprint. (L12-17) | authority/profile | target | `root-continuity.md:115-117` and `root-manifest-lifecycle.md:43-56` (Standard 2-of-3, C0 requires at least Standard); continuity/re-adoption rules at `root-continuity.md:100-113`. | verified | Target design is consistent; not executed. |
| C04 | ADR 0037 bootstrap remains until the new root is provisioned and C0 root approval is exercised. (L16-17) | authority/status | current/target | `root-continuity.md:135,152` says ADR 0037 bootstrap is current and remains until root approval is exercised; current audit shows no active signer. | verified | — |
| C05 | Trustees/custody: three trustees with separate custody, at least two able to act for C0; no key on the agent's Windows account, repository, CI, or a shared `D:\secure` reachable by the agent. (L21-30) | custody/security | target | Operational policy; consistent with `docs/adr/0006-local-agent-trust-boundary.md` and `root-manifest-lifecycle.md` profile rules. No current 2-of-3 ceremony exists. | not-applicable | Target instruction; not yet exercised. |
| C06 | The interactive helper prompts for three passphrases, writes `root/trustees.a/b/c.pub` and `root/trustees.2of3.yaml`, then runs the trustees validator; it refuses to overwrite an existing candidate/public key and does not replace `root/trustees.yaml`. (L34-47) | command/behavior | current | `root_2of3_setup.py:72-75,89-92,107,112,133-154` implements the helper, candidate path, passphrase prompts, validator run, overwrite refusal, and no `root/trustees.yaml` replacement. **But** `public_names = [f"trustees.{name}.pub" ...]` at `:89`: the shown `--trustee alice` command writes `root/trustees.alice.pub`, `root/trustees.bob.pub`, and `root/trustees.carol.pub`, not `a/b/c`. | contradicted | The `a/b/c` file names are wrong for the shown alice/bob/carol command; the rest of the behavior is verified. |
| C07 | Manual custody command: `scripts/ceremony/root_ceremony.ps1 -Repo <checkout> -KeyOut D:\offline\root-2026-a.key -PublicOut D:\offline\public\root-2026-a.pub`. (L52-57) | command | current | `root_ceremony.ps1:1-5` defines `-Repo`, `-KeyOut`, `-PublicOut`, `-Cosign`; `:18-19` refuses a private key inside the repository; `:56-60` generates via `root_keygen.mjs`. | verified | Command parameters are correct. |
| C08 | Collect only the three `.pub` files and fingerprints; never copy private keys/passphrases into the repository or agent context; do not overwrite `root/trustees.public.pem` with a single trustee key. (L59-63) | custody/security | target | Operational policy; consistent with the helper's key-dir-outside-repo check (`root_2of3_setup.py:86`) and validator's public-key-only reads. | verified | — |
| C09 | Use `trustees-2of3.example.yaml`; it must have three trustees, `mode: threshold`, `threshold: 2`, three distinct `public_key_file` paths, no placeholder; validate before committing with `python tests/contract/authority/root_trustees_validator.py --trustees root/trustees.yaml --repo .` (L67-79) | command/schema | current | The example has the required shape (`docs/operations/root/trustees-2of3.example.yaml`); validator enforces threshold/mode/3 distinct trustees/keys/fingerprints (`root_trustees_validator.py:38-43,52-84`). **But** current `root/trustees.yaml` is solo/1 (`root/trustees.yaml:2-3`), so the printed command fails; the candidate produced by the helper is `root/trustees.2of3.yaml` (`root_2of3_setup.py:74`). | contradicted | Validate the candidate (`root/trustees.2of3.yaml`) before replacement, or copy it to `root/trustees.yaml` only at the C0 change; the current command path is wrong for the pre-commit step. |
| C10 | Replace `root/trustees.yaml` in one C0 change only after the three public keys and fingerprints are independently verified. (L78-79) | process | target | Target instruction; consistent with C0 classification (`policies/change-harness.policy.json` `root/**` C0) and the helper's "replace ... in one C0 change" output. | verified | Correct process; not executed. |
| C11 | Build/sign the RootManifest as a new deployment (`previous: null`, Standard, three keys threshold 2, roles, expiry/checkpoint, successor, revocation); "The C0-C manifest/root manifest signing tooling is a **P2 implementation prerequisite**. Do not fake a 2-of-3 signature." (L83-94) | implementation/status | target | No RootManifest implementation or signing tool exists (`grep` finds no `RootManifest` code in `src/`/`scripts/`); `root_manifest-lifecycle.md` is design. `root_sign.py` signs documents, not a RootManifest. | verified | Correctly target; the tooling gap is real. |
| C12 | "Sign `root/trust-policy.json` with two distinct root trustees and verify both signatures." (L98-99) | behavior/authority | target | `scripts/ceremony/root_sign_policy.ps1` signs with one key and verifies with one public key (`:15,54-57`). `trust_policy.py:2479-2493` rejects multiple top-level root signature fields, and `:2786-2790` accepts if **any** signature in a DSSE envelope verifies; there is no 2-of-3 threshold check. Manual verification of both signatures is possible with cosign but is not provided by this script or the `ch` verifier. | contradicted | The runbook step is not supported by current tooling as a threshold verification; either add a prerequisite/manual cosign step or implement threshold verification. |
| C13 | Retire the old root: publish a retirement notice, publish the new fingerprint/external establishment record, require explicit consumer re-adoption, fail closed on a root change without re-adoption, invalidate/re-verify in-flight permits/approvals. (L108-115) | process/authority | target | `root-continuity.md:100-113,115-117` defines the same re-adoption and fail-closed rules; no external anchor exists (`root_state_audit.py`). | verified | Target process is design-consistent; not executed. |
| C14 | Enable C0 root approval in five steps: required verdict including docs-only coverage; per-change root threshold + two C0-scoped seat proofs; C0-C manifest/lock split; rotation/loss drill; remove ADR 0037 bootstrap. Until all five are done, the new root is provisioned but C0 enforcement is not live. (L119-128) | process/status | target | `design-contract.md:1062-1065` lists C0Approval v2/schema blockers; `root/c0_approval.py:3` says the new verifier is not wired; `root-continuity.md:135` keeps ADR 0037 current. | verified | Correctly target; all five remain open. |
| C15 | Acceptance: three distinct root public keys, threshold 2, no key reused; no private key/passphrase in repository/CI/logs/agent context; new fingerprint externally pinned and consumers require re-adoption; old fingerprint retired; new root without old threshold/external establishment rejected; 1-of-1 cannot process C0-critical; required verdict and per-change C0 approval exercised before any "live root" claim. (L132-140) | acceptance | target | Consistent with `root-manifest-lifecycle.md:43-56` (C0 requires Standard, Basic cannot process C0), `root-continuity.md:166` (1-of-1 cannot process C0-C), and `design-contract.md:1062-1065` blockers. | verified | Acceptance criteria are design-consistent; not current behavior. |

## Findings

- `C06` — concrete command/output mismatch. The page says the helper writes `root/trustees.a/b/c.pub`, but the code uses `trustees.{trustee}.pub` (`root_2of3_setup.py:89`). With the shown `--trustee alice --trustee bob --trustee carol`, the outputs are `root/trustees.alice.pub`, `root/trustees.bob.pub`, and `root/trustees.carol.pub`. The contract test confirms `root/trustees.alice.pub` (`test_root_2of3_setup.py:43-49`). Fix the page text or change the helper naming.
- `C09` — validator path is wrong for the pre-commit step. The page tells the owner to validate `root/trustees.yaml` before committing, but the helper writes `root/trustees.2of3.yaml` and the current `root/trustees.yaml` is solo/1, which the validator rejects (`root_trustees_validator.py:38-43`). The runbook should validate the candidate file (as the helper does) and replace `root/trustees.yaml` only in the C0 change.
- `C12` — unstated prerequisite. The page calls for two distinct root signatures and verification of both, but `root_sign_policy.ps1` signs/verifies with one key and `trust_policy.py` has no threshold semantics: it rejects multiple top-level root signature fields and accepts any valid signature in a DSSE envelope. A 2-of-3 trust policy cannot be treated as verified by the current `ch` path. This should be added to §4's implementation prerequisites (like the RootManifest signing tool) or the step must explicitly require a manual cosign verification procedure.
- `C11` — the RootManifest signing tooling gap is correctly labeled a P2 prerequisite; no implementation exists. The page does not overclaim.
- `C01`/`C02`/`C04` — current state claims match `root/trustees.yaml`, `root/trust-policy.json`, and the root audit. The page correctly says not executed.
- `C15` — 1-of-1 cannot process C0 is a design rule, not current enforcement; the current root is solo and C0 is not live, so the acceptance criterion is correctly target.

## Proposed disposition

- `drift_type`: `doc-drift` for the helper file names and validator path (`C06`, `C09`); `implementation-gap`/`valid-unimplemented` for threshold trust-policy signing/verification (`C12`) and RootManifest tooling (`C11`).
- `design_disposition`: `update-doc` for the runbook commands; `fix-implementation` for threshold trust-policy verification or an explicit manual procedure; keep the target status.
- `repair_target`: both (doc commands; root/trust-policy signing/verification tooling).
- `owner_decision`: yes for the root owner: decide whether the 2-of-3 trust-policy step requires a new threshold verifier or a documented manual cosign procedure, and approve the C0 ceremony only after that and the RootManifest tooling are ready.
- Next action: doc owner changes `root/trustees.a/b/c.pub` to the actual `trustees.<name>.pub` outputs and changes the validation command to `root/trustees.2of3.yaml` (with the candidate-first workflow); implementation/root owner adds threshold trust-policy verification or a manual two-signature procedure to §4/§5. No source or ledger edits from this report.

## Post-merge revalidation 2026-12-17

Basis: current main `5d98d0fd` in `/tmp/kilo/ch-wave3`; re-read the page,
`root-continuity.md`, `root/trustees.yaml`, `root/trust-policy.json`,
`root_2of3_setup.py`, `root_trustees_validator.py`, `root_sign_policy.ps1`,
`trust_policy.py`, `c0_approval.py`, and `verify.py`; ran `root_state_audit.py`
(`historical-root-no-active-signer`, solo/1-of-1, `R0-only-preview / R0`,
`c0.lock: False`, `signer-available: False`), ran the validator on current
`root/trustees.yaml` (exit 1: mode, threshold, exactly-3 errors), and ran
targeted unit tests (helper/validator/C0 approval/setup/demo: 34 OK). No
source/doc/ledger edits.

### Fixed claims

- No base contradiction is fixed; the page is unchanged since the audit base.
  C01-C05, C07, C08, C10, C11, C13, and C15 remain verified/target as reported.
- C11 RootManifest gap remains real: grep finds no RootManifest implementation in
  `src/` or `scripts/`; `root_sign.py` signs documents, not a RootManifest.

### Remaining contradictions

- `C06` still contradicted: `root_2of3_setup.py:89` uses
  `public_names = [f"trustees.{name}.pub" ...]`; the shown
  `--trustee alice --trustee bob --trustee carol` writes
  `root/trustees.alice.pub` etc., not `root/trustees.a/b/c.pub`
  (`new-deployment-root.md:44-47`). The contract test confirms
  `root/trustees.alice.pub` (`test_root_2of3_setup.py:54`).
- `C09` still contradicted: the doc's pre-commit command
  `root_trustees_validator.py --trustees root/trustees.yaml --repo .`
  (`new-deployment-root.md:71-74`) fails on the current solo/1
  `root/trustees.yaml:2-3` (observed errors: mode, threshold, exactly 3); the
  helper writes candidate `root/trustees.2of3.yaml`
  (`root_2of3_setup.py:74,133`). Validate the candidate/copy to
  `root/trustees.yaml` only in the C0 change.
- `C12` still contradicted: the doc requires signing `root/trust-policy.json`
  with two distinct trustees and verifying both (`:98-99`), but
  `root_sign_policy.ps1:54-57` signs/verifies with one key;
  `trust_policy.py:2492-2494` rejects multiple top-level signatures and
  `:2778-2789` accepts any valid DSSE signature, with no 2-of-3 threshold. No
  manual two-signature cosign procedure is stated as the required path.
- C14 status: `verify.py:1618` has the target `c0_approval` policy branch and
  durable `FileNonceStore` exists (`c0_approval.py:51-71`), but no shipped policy
  enables `c0_approval`, `c0_delegation` remains (`verify.py:1630,1999`),
  `root-approval.schema.json` is still v0.1 root-only, and the root is solo with
  no active signer; all five C0-enable steps (`new-deployment-root.md:119-128`)
  remain open.

### Eligibility and owner decisions

- Move from `blocked-decision` to `design-judged`: **no** — remaining includes
  doc command contradictions, implementation gaps (threshold verification and
  RootManifest), and root-owner decisions/authorization, not only
  target/deferred.
- Owner decisions: root owner chooses the threshold trust-policy verification
  route (new threshold verifier vs documented manual two-signature cosign
  procedure), approves the RootManifest tooling prerequisite, and authorizes the
  C0 ceremony only after prerequisites; doc owner fixes helper filenames and the
  validator candidate path.

### Close verdict

- `blocked-decision` (remains open): fix C06/C09, resolve C12/root-policy
  verification, then root-owner decision; not eligible for design-judged close.
