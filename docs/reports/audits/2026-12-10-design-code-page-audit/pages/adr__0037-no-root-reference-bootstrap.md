# Page audit: docs/adr/0037-no-root-reference-bootstrap.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current/transitional (accepted no-root bootstrap)
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: current-versus-transitional labeling, the #672 ruleset gap,
the root-approval claim, and consistency with ADR 0040/0042. This ADR is a
process record; no implementation parity is required.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Accepted (owner bootstrap), 2026-12-08; Current/transitional; expires at root ceremony/cutover per ADR 0042" (L3-5) | status/lifecycle | current/transitional | `docs/adr/status.json:334-342` has `status: Accepted`, `implementation: shipped`, `scope: transitional`, `amended_by: ["0042"]`; `docs/adr/README.md:63` matches; ADR 0042 says 0037 remains current until cutover (`docs/adr/0042-final-state-authority-and-rollout.md:42-46,80`). | verified | Correctly time-boxed; not a permanent authority. |
| C02 | "The reference repository currently has no active root private key. The public trustees bundle and `root/gates.lock` exist, but no holder can produce the offline signature." (L11-14) | state | current | `root/trustees.public.pem` and `root/gates.lock` exist; possession of a private key cannot be proven read-only. The claim is the owner's bootstrap record and is consistent with ADR 0040/0042. | partial | Unverifiable in the positive; the document itself is the record of the exception. |
| C03 | "The `main protection` ruleset is active, but #672's required verdict/root-approval check is absent ... #672 was closed without applying the control." (L13-16, L38-41) | live control | current | No live ruleset query was made for this structural audit; ADR 0040 and the ADR index repeat the same #672 closure (`docs/adr/README.md:63`; `docs/adr/0040-v0-1-authority-decisions.md:107`). | not-verified (live control) | Consistent across docs; live enforcement remains the open gap the page names. |
| C04 | "C0 changes ... are merged by the repository owner using the normal CI checks and review; the owner records the bootstrap in the PR." (L18-24) | process/authority | current | This is the ADR's explicit bootstrap process; no policy or test change is made (L42-43). | verified (process record) | An owner override, not a new auto-merge tier. |
| C05 | "`policies/change-harness.policy.json` keeps C0 as the intended model; `ch observe` may still report C0/BLOCKED." (L26-31) | policy behavior | current | `policies/change-harness.policy.json` exists; the page states the policy is unchanged. | verified | The override is explicit; the policy still reports the intended risk. |
| C06 | "This ADR is superseded when a root private key is installed and root approval is exercised" (L32-34) | expiry | target/current | ADR 0042 says at cutover 0037 becomes historical/superseded; ADR 0040 leaves the expiry to the owner. | verified | The expiry condition is explicit. |
| C07 | Consequences: "its own merge history is not proof of the root path" and "#672 ... remains target" (L36-41) | status | current | The page does not claim the root-approval path was exercised; the index records the same limitation. | verified | Honest about the non-claim. |

## Findings

- The lifecycle banner is explicit: accepted owner bootstrap, current/transitional,
  expires at root ceremony/cutover. It does not present the bootstrap as general
  C0 enforcement or as proof that the root path was exercised.
- `C03` is the only claim requiring live control evidence. The audit did not query
  the ruleset; the docs are internally consistent that #672's check is absent and
  advisory. That is a known open gap, not an invented status.
- No broken links. The related ADR 0036 and `root/authority.yaml` exist.
- The repeated #672 warning is deliberate, not contradictory.

## Proposed disposition

- `drift_type`: `current-transitional-bootstrap`
- `design_disposition`: `keep-labeled`
- `repair_target`: none
- `owner_decision`: no (the bootstrap itself was owner-approved; future expiry is
  an owner action, not an audit repair)
- Next action: none. Keep the current/transitional label until a root key is
  installed and the root-approval path is exercised, then update the ADR index and
  this page together.
