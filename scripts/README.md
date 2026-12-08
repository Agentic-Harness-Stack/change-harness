# Scripts

`scripts/` contains pinned CI, gate, and root entrypoints. The flat layout is
temporary; ADR 0001 targets `scripts/{ci,ops/root,dev}` after behavior is
extracted into `src/`.

Adding, removing, or materially changing a Python or Node entrypoint here is a
C0 change: update `GATE_SCRIPT_FILES` in `check_trust_policy.py`, regenerate
`root/gates.lock`, and land the change with the required root review. Do not put
ad-hoc experiments or developer utilities here; use `tools/`.

Groups currently present:

- admission and verification: `check_admission_inputs.py`,
  `verification_report.py`, `trusted_evidence.py`, `trusted_tests.py`
- policy: `check_plan.py`, `check_trust_policy.py`, `policy_parity.py`,
  `policy_report.py`, `policy_verify_report.py`
- root and registry: `root_registry.py`, `root_sign_registry.py`;
  offline ceremony in `ceremony/` (`root_sign_policy.ps1`, `root_sign_grants.ps1`,
  `root_ceremony.ps1`, `root_decrypt_key.mjs`, `root_keygen.mjs`)
- CI dependency setup: `ci/prepare_test_deps.sh`
- evidence and ledger: `ci_evidence.py`, `attach_oidc.py`, `ledger_record.py`,
  `check_ledger.py`, `reconcile_ledger.py`
- merge and gates: `merge_tree_check.py`, `permit_issue.py`, `permit_sign.py`,
  `permit_verify.py`
- operator and consumer: `bootstrap.py`, `doctor.py`, `consumer_init.py`,
  `r1_doctor.py`, `shadow*.py`

Production Node gates are in `gate/github/`; the hidden oracle is in
`gate/admission-tests/`.
