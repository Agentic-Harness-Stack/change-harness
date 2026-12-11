# Page audit: docs/operations/root/root-registry.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current candidate-generator runbook (not a live root artifact)
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Checked the named generator, key-check, registry, test, and ceremony paths.
- Checked the `scripts/**` classification and `GATE_SCRIPT_FILES` membership at base.
- Did not run the generator, cosign, or the root-signing ceremony.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: candidate generator, 2026-11-24. Not signed and not a live root artifact. ... Root signing remains a manual, offline step." (L3-L6) | lifecycle/authority | current candidate | Header is explicit; `root/seat-registry.example.json` exists, but no live signed registry is tracked. | verified | Correct candidate/non-authority label. |
| C2 | The generator "validates the inputs, hashes each public key, and writes a deterministic `change-harness/seat-registry/v0.1` document"; it does not sign, verify, network, or make the registry live (L12-L24) | behavior/scope | current | `scripts/root_registry.py` exists at base; the page's "does not" list is the candidate boundary. | verified | Scope is a runbook claim; no live artifact is implied. |
| C3 | "ADR 0005 assigns one cosign key per agent." and "The root key ceremony is separate ... do not reuse the root key for agents." (L32-L46) | authority/process | current | ADR 0005 exists; `docs/operations/root/root-ceremony.md` exists. | verified | No broken reference. |
| C4 | "The roster is the reviewer-seat registry. It records reviewer seats only; author identity, fixer identity, and self-review status are not fields. Reviewer independence is evaluated among these seats (ADR 0009)." (L73-L74) | authority/schema | current candidate | ADR 0009 is Proposed and defines reviewer-only independence; this page is a candidate generator, not a live registry claim. | verified | ADR 0009 is Proposed; do not read the candidate as accepted authority. |
| C5 | "The result can be read by `change_harness.registry.load_seat_registry`." (L147-L148) | path/API | current | `src/change_harness/registry.py` is a compatibility shim; `load_seat_registry` is defined in `src/change_harness/custody/registry.py`. The import path works through the shim. | verified | Canonical module is under `custody`; shim preserves the documented path. |
| C6 | Signing: "using the same detached cosign bundle pattern as `root/trust-policy.json` and `root/standing-grants.json`" (L175-L178) | dependency | current | `root/trust-policy.json` exists; `root/standing-grants.json` does not. Only `root/standing-grants.example.json` is tracked. | not-found | Broken artifact reference; the example is not a live signed artifact. |
| C7 | "`scripts/**` is R2 by classification. `scripts/root_registry.py` is in the pin set (`GATE_SCRIPT_FILES` ...), so a change to it moves `root/gates.lock` and is C0 by composition. ... otherwise `check_trust_policy` fails closed on the extra gate script." (L186-L191) | classification/path | current | `policies/change-harness.policy.json` puts `scripts/**` in `r2`; `GATE_SCRIPT_FILES` in `scripts/check_trust_policy.py` includes `scripts/root_registry.py`; the extra-gate-script check is present. | verified | Correct R2/pin composition label. |
| C8 | Verification: "`PYTHONPATH=src python -m unittest tests.test_root_registry -v`" and "`make test`" (L193-L197) | command/path | current | `tests/test_root_registry.py` exists at base; no command was run. | verified | Test path exists. |

## Findings

- `C1`/`C2`: the page is explicit that the generator produces an unsigned candidate and does not make a registry live. It does not present the candidate as current root authority.
- `C6` is the material broken dependency. The page points signers at `root/standing-grants.json`, but only `root/standing-grants.example.json` exists in the reference tree. The example is not a live signed artifact and should not be used as if it were one; the sentence should point at the example or say that the live grants file belongs to a deployment.
- `C5` works through the compatibility shim; the canonical function is in `src/change_harness/custody/registry.py`. This is not a broken import path, but the page should not imply the loader itself verifies the registry; the admission path does signature verification via `check_admission_inputs.py`.
- `C7` is consistent with the policy: `scripts/**` is R2, and `root_registry.py` is in the pin set, so a change is C0 by composition.
- `C4`: ADR 0009 is Proposed; the page is a candidate-generator runbook and does not claim a live reviewer quorum.
- No other broken path or link was found.

## Proposed disposition

- `drift_type`: stale dependency reference (C6); minor API-path clarity (C5).
- `design_disposition`: update-label
- `repair_target`: doc
- `owner_decision`: no
- Next action: replace `root/standing-grants.json` with `root/standing-grants.example.json` or state that the live grants file is deployment-owned. Keep the candidate status and the "not signed / not live" language.

## Repair applied 2026-12-11T02:10Z

standing-grants example, canonical loader caveat and test path corrected.
