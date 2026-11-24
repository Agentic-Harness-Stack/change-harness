# doc-harness adopter overlay

`doc-harness.policy.json` is an example overlay, not core policy. It extends
`policies/default.policy.json` and adds only project-specific rules:

- `packages/doc-harness-contracts/**` is C0 because that package is owned by the
  contract root; the rule is not hardcoded in the universal default.
- Workspace packages under `packages/*/src/**` and `packages/*/tests/**` are R1,
  package build config is R2, and package dependency locks stay C0.
- Process and governance documents are truth paths, which are add-only C0.

Load it with `change_harness.policy.load_policy`. `extends: "default"` resolves
to the built-in `policies/default.policy.json`; an overlay may also extend a
relative or absolute policy path.