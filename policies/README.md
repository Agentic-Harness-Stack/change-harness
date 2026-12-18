# Policies

`policies/*.policy.json` are path-to-risk policy inputs consumed by
`src/change_harness/policy/policy.py`. They are configuration, not a policy decision.
This directory is R2, but the policy JSON, parity corpus, and rego files are
pinned in `GATE_SCRIPT_FILES`; changing one moves `root/gates.lock`, which is
C0, so it is a pin-coupled C0 change, not ordinary cleanup.


## Canonical C0 authority model

[The canonical C0 definition](../docs/design/authority/c0-definition.md) is
normative. It separates:

- **C0-Critical**: root-only trust anchor, verifier kernel, merge actuator,
  hidden oracle and C0 invariants; never delegated.
- **C0-Scoped**: policy values, additive schemas and verifier configuration
  under a root-signed grant plus independent quorum.
- **R2/R3**: the product/gate surface and truth documents.

The current policy files and the monolithic `root/gates.lock` are the
conservative implementation: the self-policy classifies root/spec/workflow
paths plus import/test startup hooks and test configuration as C0, while pin
coupling makes many R2 gate/policy/build files effective C0. Do not infer the
canonical C0-C range from the current `c0` list or from a pin. The migration is
tracked in the canonical page. Use
`PYTHONPATH=src python3 tests/contract/authority/c0_effective_map.py --check` to see the current
effective C0/hidden-C0/pin-gap map; it is read-only.

| File | What it is |
|---|---|
| `change-harness.policy.json` | This repository's **own** self-restraint. Not a base for consumers: an overlay that `extends` it inherits this tree's opinions (`.kilo/settings.json`, `Makefile` at R2). |
| `universal.policy.json` | The floor consumers `extends`. Additive C0 entries that a descendant cannot remove or demote; `default_risk: C0`. |
| `default.policy.json` | An adopter-oriented tiering (`src/**` R2, `tests/**` R1, `deploy/**` R3, agent configuration and build files C0, `autonomy: L5`). |
| `parity/cases.json` | Golden classification cases for Python and any future policy implementation. |

The policy file, not this README, lists the tiers. The enforcement-core modules
(`admission`, `attestation`, `merge_queue`, `permit`, `policy`, `receipt`,
`registry`, `signature`, `verify`) are R2 in this repository's self-policy but
pinned in `GATE_SCRIPT_FILES`; a change moves `root/gates.lock` (C0). The
trusted CLI/evidence closure is only partially pinned: the evidence package
initializer, its eager `intoto`/`junit` imports, and the review/hosts closure
reached by `check_admission_inputs.py` are outside the pin set. Authority-bearing
operator tools live under `scripts/ops/` and are pinned; read-only `tools/`
helpers and non-closure `scripts/` utilities are listed in `GATE_UNPINNED_DEV`.
The registration rule covers only `GATE_SCRIPT_PATTERNS`. Test/import startup
hooks and configuration (root `setup.py`, `setup.cfg`/`conftest.py`, `.pth`,
`sitecustomize`/`usercustomize`, `pytest.ini`, `tox.ini`, `pyproject.toml`) are
now classified C0 in the self-policy; dependency lockfiles remain R2 in the
self-policy and are pinned where registered. See [ADR 0036 §Implementation
status](../docs/adr/0036-minimal-c0-trust-base.md#implementation-status-2026-12-10).
A path matching an explicit lower-tier rule does not fall to
`default_risk: C0`; the backstop is for unclassified paths.
`tests/contract/policy/test_policy.py` walks the tree.

`universal.policy.json` is the floor adopters inherit; `default.policy.json` is
an adopter-oriented template and does not rate `src/change_harness/**` (ADR
0035). Each deployment rates the mechanism's source under its own root (ADR
0014). See ADR 0024.

Which name an overlay should `extends`, and how a lowering value is held at the
floor, is documented for adopters in `../docs/operations/start/consumer-root.md`
("The risk-policy overlay"). The empty-`risk_policy` fallback in the reusable
workflows now fall back to `universal.policy.json`; see #573.

`ch policy calibrate --plan <plan.json> [--write]` turns a small plan
(`profile`, `risk_overrides`, `demotions`) into a reviewed consumer overlay. It
previews representative paths against `universal`, refuses to override or
demote universal C0 paths, and writes only with `--write`. See
`../docs/operations/policy-calibration.md`.

**`.github/workflows/**` is C0 in every policy here** (ADR 0034 §4). Other
`.github/` metadata is R2. This repository's own `change-harness.policy.json`
carries the workflows in `c0`, because a pull request that can edit the pinned
`uses:` line chooses which code judges it. `tests/test_pin_line_policy.py`
walks every `policies/*.policy.json` (and every audited
`universal.policy.json`) and fails if either change-harness workflow ever
classifies below C0. An overlay may not lower `default_risk` or delete a `c0`
entry its base declared - the merge is a monotone meet (ADR 0034 §4, closing
ADR 0030's known gap).

Profiles in `../profiles/` are **verification** profiles (phases and cadences),
not path-risk policies. Run the parity corpus with:

```bash
python scripts/policy_parity.py
```
