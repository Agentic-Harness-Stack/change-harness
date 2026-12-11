# Risk-policy calibration: `ch policy calibrate`

> **Implementation status (2026-12-11):** D8 is merged in #829. `--out` refuses the protected universal/self policy paths; `--force` refuses to replace an overlay containing `packages`/tier fields the plan cannot express. No automatic field merge.


Status: current (2026-12-10). Scope: turning a reviewable JSON plan into a
consumer overlay at `policies/consumer.policy.json`. It is non-interactive and
never reads key material or signs a root document.

Background: [ADR 0014](../adr/0014-consumer-risk-policy-ownership.md) (the
consumer owns its path classification) and
[Consumer root onboarding](start/consumer-root.md#the-risk-policy-overlay-which-policy-your-extends-names)
(the overlay contract). The universal floor is `policies/universal.policy.json`.

## Why

`ch bootstrap` writes a minimal overlay (`extends: universal`, empty
`demotions`). A consumer whose layout differs can edit the overlay by hand, but
a hand-edited file is hard to review and easy to make misleading: an override
the engine silently holds at the floor looks applied, and a syntax mistake in
`demotions` does nothing.

`ch policy calibrate` makes the plan explicit and shows the consequence before
anything is written.

## Command

```bash
ch policy calibrate --plan calibration.json
ch policy calibrate --plan calibration.json --write
ch policy calibrate --plan calibration.json --write --force
```

| Flag | Default | What it changes |
|---|---|---|
| `--plan PATH` | required | JSON plan; `-` reads stdin |
| `--out PATH` | `policies/consumer.policy.json` | where `--write` writes |
| `--write` | off | write the overlay; without it only the preview prints |
| `--force` | off | replace an existing overlay |
| `--json` | off | print the result as JSON instead of the table |

The command is deterministic: overrides and demotions are sorted, the JSON key
order is fixed, and the result carries no timestamp.

## Plan format

```json
{
  "profile": "payments",
  "risk_overrides": {
    "src/**": "R2",
    "tests/**": "R1",
    "docs/**": "R0"
  },
  "demotions": ["risk_overrides[docs/**]"],
  "risk_ceiling": "R2",
  "default_risk": "C0",
  "c0": ["ops/**", "policies/**"]
}
```

`profile`, `risk_overrides`, and `demotions` are optional. `risk_ceiling` may
be `R0`-`R3`; `default_risk` may only be `C0`; `c0` is a list of additive C0
path families. Unknown keys and catch-all `c0` patterns are refused.

`risk_overrides` values are exactly `R0`, `R1`, `R2`, or `R3`. `C0` is not an
override value: it is the fail-closed floor and the unknown-path default.

## Rules the calibrator enforces

1. **Unknown paths stay C0.** The merged policy must retain the universal
   `C0` fallback; the command refuses to finish otherwise. `default_risk` is
   only accepted as `C0`.
2. **The universal C0 floor cannot be overridden or demoted.** `root/**`,
   `.github/**`, `gate/**`, `spec/**`, and the listed enforcement modules are
   rejected as override patterns. A broad `src/**` remains available because
   the classifier still holds any C0 path it covers at C0.
3. **An undeclared lowering is refused, not silently held.** If the universal
   floor names a path above the requested value, the plan fails and names the
   demotion key to add. The written overlay therefore always says what the
   preview shows.
4. **A demotion must name a plan override.** Use the bare spelling
   `risk_overrides[<pattern>]`; a quoted pattern or a field this plan cannot
   write is refused. Catch-all demotions (`risk_overrides[**]`) are refused so
   the reviewed exception names a path family.
5. **Additive C0 is explicit.** `c0` patterns are written and verified in the
   merged policy; catch-all `c0` patterns are refused.
6. **Malformed plans fail closed.** Unknown keys, non-string patterns, bad
   risk values, bad ceiling/default values, and an existing output without
   `--force` are errors and write nothing. The existing file is left
   byte-for-byte untouched.

An inert demotion (one whose removal would not change the merged value) is
reported as a warning; it is not a failure. Remove it to keep the overlay
small.

## Preview

Every run prints the same representative paths against the universal floor and
the merged overlay:

```
policy calibration preview
output: policies/consumer.policy.json
extends: universal
profile: payments
default_risk: C0 (unknown paths)
risk_overrides: 3; demotions: 1

path                               before  after
  README.md                        R3      R3
  docs/guide.md                    R0      R0
* src/app.py                       C0      R2
  tests/test_app.py                R1      R1
  .github/workflows/ci.yml         C0      C0
  policies/consumer.policy.json    C0      C0
  unknown/area/file.xyz            C0      C0

changed:
  src/app.py: C0 -> R2

plan only; nothing written. --write would write policies/consumer.policy.json
```

The `*` column marks a changed row. `--json` returns the same information as
`preview`, `changes`, `warnings`, and the exact `overlay` document.

## What `--write` emits

```json
{
  "schema": "change-harness/policy-overlay/v0.1",
  "profile": "payments",
  "extends": "universal",
  "demotions": ["risk_overrides[docs/**]"],
  "risk_overrides": {
    "docs/**": "R0",
    "src/**": "R2",
    "tests/**": "R1"
  }
}
```

The write is atomic (temporary file plus rename) and refuses to replace an
existing overlay without `--force`. Review the file and the preview like any
other R2 change; the gate discovers it as the single policy file.

`ch policy calibrate` writes `profile`, `risk_overrides`, `demotions`, optional
`risk_ceiling`, optional `default_risk: C0`, and additive `c0`. The R2 Phase B
overlay is the reviewed example; a calibration preview alone does not activate
a policy.

## Safety boundary

- The plan is the only input file. The command has no key-file flag, opens no
  private key, and never signs or mints a root document.
- It never contacts the network and never prompts. There is no TUI in this
  slice; the plan, the preview, and the exit code are the interface.
- The existing policy engine remains the source of truth. The merged candidate
  is loaded through `load_policy()` in a temporary directory before any write,
  and unknown-path classification is checked to remain `C0`.

## Limits

- The plan cannot edit `packages` or the tier lists; those remain direct
  overlay fields. It can set `default_risk` only to the safe `C0` value.
- It does not replace `ch root policy` (which drafts a full policy from a
  directory listing) or the C0 root ceremony.
