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

Profiles in `../profiles/` are **verification** profiles (phases and cadences),
not path-risk policies. Run the parity corpus with:

```bash
python scripts/policy_parity.py
```
