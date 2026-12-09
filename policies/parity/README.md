# OPA shadow parity

`policy.rego` is a **shadow** implementation of the path classification in
`src/change_harness/policy/policy.py`. It is not the admission authority.

- `cases.json` is the pinned observable corpus.
- `tools/opa_shadow.py --opa <path>` runs every case through `opa eval` and
  compares `risk`, `c0`, and `matched_paths`.
- The Python classifier remains the gate. Switching authority requires a signed
  and pinned OPA bundle, a rollback path, and a conformance window; see the OPA authority task
  in `docs/design/research/oss-integration-backlog.md`.
- The shadow models the base policy (`c0`/`r0-r3`/`test_paths`/`source_paths`).
  It fails closed if the policy uses `packages` or `risk_overrides`, which are
  not modelled yet.
- `policy_test.rego` adds OPA unit tests (`opa test policies/parity`).
- `.regal/config.yaml` records the few Regal convention exceptions; `regal lint policies/parity` is clean.
- `conftest.rego` + `spec/admission/conformance/policy/conftest/*.json` expose the decision through Conftest: the C0 fixture must deny, the R0 fixture must pass.
- CI runs the shadow, the OPA tests, and a bundle build + bundle parity in the
  read-only `review-security` job with OPA pinned by SHA-256.
- `scripts/ops/opa_bundle.py` builds and (with a caller-supplied root/operator key)
  signs the bundle. The authority switch remains blocked until that signed
  bundle is reviewed and pinned.
