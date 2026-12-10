# Scripts

`scripts/` contains pinned CI, gate, and authority-bearing operator
entrypoints. `scripts/ops/` is the operator tree: merge, ruleset, release,
activation, signing, and root-key tooling. `tools/` is reserved for read-only
dev/evidence helpers; see [`ops/README.md`](ops/README.md) for the split.

`scripts/` is R2 by classification. A pinned entrypoint change moves
`root/gates.lock` and is C0 by composition: update `GATE_SCRIPT_FILES` in
`check_trust_policy.py`, regenerate the lock, and land it with the required root
review. Unpinned developer utilities belong in `tools/` or the explicit
`GATE_UNPINNED_DEV` list, not behind a broad `scripts/**` assumption.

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
- operator authority and release: `ops/` (merge, ruleset apply, public release,
  activation, OPA signing, gh-aw attestation, R1 registry/key tooling)
- operator and consumer: `bootstrap.py`, `doctor.py`, `consumer_init.py`,
  `r1_doctor.py`, `shadow*.py`

Production Node gates are in `gate/github/`; the hidden oracle is in
`gate/admission-tests/`.
