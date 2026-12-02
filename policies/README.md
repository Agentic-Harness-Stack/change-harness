# Policies

`policies/*.policy.json` are path-to-risk policy inputs consumed by
`src/change_harness/policy.py`. They are configuration, not a policy decision.
This directory is C0: edit it through the root/policy ceremony, not as ordinary
cleanup.

| File | Owner |
|---|---|
| `change-harness.policy.json` | This repository's own admission policy. |
| `default.policy.json` | Baseline adopter policy. |
| `zeren.policy.json` | Zeren adopter example. |
| `parity/cases.json` | Golden classification cases for Python and any future policy implementation. |

The nine enforcement-core modules under `src/change_harness/`
(`admission`, `attestation`, `merge_queue`, `permit`, `policy`, `receipt`,
`registry`, `signature`, `verify`) are C0 in this repository. The rating lives
in `change-harness.policy.json` -- this repo's own policy -- not in a constant in
a gate script, so `classify()`, `ch root policy draft` and `policy_parity` all
read the same answer.

`default.policy.json` is the floor adopters inherit and does not rate
`src/change_harness/**` at all; each deployment rates the mechanism's source
under its own root (ADR 0014). See ADR 0024.

Profiles in `../profiles/` are **verification** profiles (phases and cadences),
not path-risk policies. Run the parity corpus with:

```bash
python scripts/policy_parity.py
```
