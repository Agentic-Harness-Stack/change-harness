# Verification profiles

`profiles/*.json` map verification cadences and risk classes to named phases
(commands, timeouts, optional JUnit paths). They are consumed by
`src/change_harness/verification/verification.py` and `scripts/verification_report.py`; they
do not classify file paths.

| File | Meaning |
|---|---|
| `change-harness.json` | This repository's self-verification profile. |
| `doc-harness.json` | doc-harness R0 adopter profile. |
| `doc-harness.r1.example.json` | R1 tests-only adopter profile; R2/R3 keep the full phase set. |
| `doc-harness.example.json` / `zeren.example.json` | Copyable adopter examples. |

The contract is `spec/admission/schemas/verification-profile.schema.json`. Path risk is
configured separately in `policies/`.

`external_tests` is an optional list of test modules or case ids that need an
external environment (database, broker, certificates, optional adapter) and are
therefore excluded from the trusted-tests gate and covered by a dedicated job.
Each entry must name a test that exists; the gate fails closed on an unknown
entry and on a core set that would become empty. See
[`docs/design/verification/verification-profile.md`](../docs/design/verification/verification-profile.md#tests-that-need-an-external-environment)
for when to use it and what it costs.
