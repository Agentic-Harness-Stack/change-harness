# Policies

`policies/*.policy.json` are path-to-risk policy inputs consumed by
`src/change_harness/policy.py`. They are configuration, not a policy decision.
This directory is C0: edit it through the root/policy ceremony, not as ordinary
cleanup.

| File | What it is |
|---|---|
| `change-harness.policy.json` | This repository's **own** self-restraint. Not a base for consumers: an overlay that `extends` it inherits this tree's opinions (`.kilo/settings.json`, `Makefile` at R2). |
| `universal.policy.json` | The floor consumers `extends`. Additive C0 entries that a descendant cannot remove or demote; `default_risk: C0`. |
| `default.policy.json` | An adopter-oriented tiering (`src/**` R2, `tests/**` R1, `deploy/**` R3, agent configuration and build files C0, `autonomy: L5`). |
| `parity/cases.json` | Golden classification cases for Python and any future policy implementation. |

The nine enforcement-core modules under `src/change_harness/`
(`admission`, `attestation`, `merge_queue`, `permit`, `policy`, `receipt`,
`registry`, `signature`, `verify`) are C0 in this repository. The rating lives
in `change-harness.policy.json` -- this repo's own policy -- not in a constant in
a gate script, so `classify()`, `ch root policy draft` and `policy_parity` all
read the same answer.

That set is closed by intent, not by omission. Every other module under
`src/change_harness/**` is held to R2 by the same policy, and
`tests/test_policy.py` walks the tree rather than a typed list: a new module or
subpackage is graded the moment it appears, and a new glob that would put
mechanism source in an auto-allow tier (R0/R1) turns the test red without anyone
editing the test.

What the test does *not* catch is the reverse case: a new module that lands in
R2, or one that is explicitly added to the policy's `r2` list. That is a
deliberate, reviewable diff rather than a silent default, but it is a choice
someone makes, not a guarantee the test enforces. Moving one of the nine above
out of `c0` *and* adding it to `ENFORCEMENT_MODULES` would also pass -- keep
those two in step by review.

`default.policy.json` is the floor adopters inherit and does not rate
`src/change_harness/**` at all; each deployment rates the mechanism's source
under its own root (ADR 0014). See ADR 0024.

Which name an overlay should `extends`, and how a lowering value is held at the
floor, is documented for adopters in `../docs/operations/consumer-root.md`
("The risk-policy overlay"). The empty-`risk_policy` fallback in the reusable
workflows still points at this repository's own policy; see #573.

**`.github/**` is C0 in every policy here** (ADR 0034 §4). This repository's own
`change-harness.policy.json` used to rate `.github/**` at R2; it now carries it
in `c0`, because a pull request that can edit the pinned `uses:` line chooses
which code judges it. `tests/test_pin_line_policy.py` walks every
`policies/*.policy.json` (and every audited `universal.policy.json`) and fails
if either change-harness workflow ever classifies below C0. An overlay may not
lower `default_risk` or delete a `c0` entry its base declared - the merge is a
monotone meet (ADR 0034 §4, closing ADR 0030's known gap).

Profiles in `../profiles/` are **verification** profiles (phases and cadences),
not path-risk policies. Run the parity corpus with:

```bash
python scripts/policy_parity.py
```
