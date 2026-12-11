# Page audit: docs/operations/r1/r1-ceremony.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current operational procedure (high-assurance/offline R1 ceremony; live R1 blocked)
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: the "runnable" status versus live R1, the CI rehearsal claim,
the signed-registry prerequisite, and whether scripts/tests/runbooks named by the
procedure exist.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: runnable. This is the high-assurance/offline root path ... Managed root custody (ADR 0010) is withdrawn ... (ADR 0042)." (L3-9) | status/lifecycle | current procedure | ADR 0010 is Withdrawn (`docs/adr/status.json:115-121`); ADR 0042 requires an offline root or external signer and keeps 0010 withdrawn (`docs/adr/0042-final-state-authority-and-rollout.md:51-58`). | verified | "Runnable" means the procedure can be run, not that R1 is live. |
| C02 | "R1 stays blocked until the signed registry is pinned." (L11-12) | status | current | `root/seat-registry.json` is absent at base; `docs/operations/r1/r1-readiness.md:5,19,33` says production root-signed registry/per-agent keys are missing and R1 live is blocked. | verified | Correctly states the blocker. |
| C03 | "The `ceremony-dryrun` CI job runs the same rehearsal with the pinned cosign on every pull request" (L26-31) | timing/control | current | `.github/workflows/ci.yml:391-424` has `ceremony-dryrun` with `if: github.event_name == 'push'`, not a pull-request trigger. | contradicted | Material timing claim: the job runs on push, not every PR. |
| C04 | Rehearsal command `python3 scripts/ceremony_dryrun.py` and script existence (L24-36) | command/path | current | `scripts/ceremony_dryrun.py` exists; the CI job invokes it with `--cosign` (`.github/workflows/ci.yml:424`). | verified | Script exists; trigger claim above is the drift. |
| C05 | Steps 1-5 use `scripts/agent_key_check.py`, `scripts/root_registry.py`, `root/seat-roster.example.json`, `scripts/root_sign_registry.py`, `root/trustees.public.pem` (L46-106) | command/path | current | All five paths exist at base. | verified | No broken dependency in the ceremony commands. |
| C06 | "`tests/test_r1_ceremony_end_to_end.py` exercises this whole path with injected signers" (L92) | test/dependency | current | The test exists at `tests/integration/r1/test_r1_ceremony_end_to_end.py`; the old `tests/test_r1_ceremony_end_to_end.py` path does not. | contradicted (stale path) | Fix the test path after the test-layout split. |
| C07 | "Add `seat_registry_digest` to `root/trust-policy.json` ... The gate refuses a registry whose digest is not pinned." (L110-118) | control | current | `root/trust-policy.json` has no seat-registry field; the current gate verifies a detached registry signature against a supplied public key/key digest (`scripts/trusted_evidence.py:1109-1145`) and binds `registry_digest` in the admission quorum (`scripts/trusted_evidence.py:680-710`). | contradicted | The page describes an older trust-policy pin; the current supply is a detached signature plus key digest. |
| C08 | "The registry contains reviewer seats only. It does not record author or fixer identity, and self-review prevention is not an admission property (ADR 0009)." (L120-125) | authority/scope | current | ADR 0009 is Proposed/partial and says author identity is outside the base admission contract (`docs/adr/README.md` 0009 entry); R1 target page says the same. | verified | Consistent with the author-agnostic target. |

## Findings

- The page is a current operational procedure, and its "runnable" status is
  appropriately scoped: it says the ceremony can be rehearsed and run, while R1
  remains blocked until a signed registry is pinned.
- `C03` is a concrete control/timing mismatch: the page says the rehearsal runs on
  every pull request, but the CI job is gated to `push`. Either the page or the
  workflow claim must be corrected.
- `C06` is a stale test path after the test-layout split. The test exists under
  `tests/integration/r1/`.
- `C02`: the live block is accurately described; the absence of
  `root/seat-registry.json` confirms R1 is not live. `C07` is stale: the current
  gate verifies a detached registry signature/key digest, not a
  `seat_registry_digest` field in `root/trust-policy.json`.
- The ceremony scripts and runbooks named in the page all exist.

## Proposed disposition

- `drift_type`: `stale-path-and-ci-trigger`
- `design_disposition`: `update-label`
- `repair_target`: doc (with a workflow check if the "every PR" behavior was
  intended)
- `owner_decision`: no
- Next action: correct `tests/test_r1_ceremony_end_to_end.py` to
  `tests/integration/r1/test_r1_ceremony_end_to_end.py`; change "on every pull
  request" to the actual push trigger, or add a PR trigger if that was the intent;
  rewrite step 6 to the current detached-signature/public-key-digest gate instead
  of a `seat_registry_digest` field in `root/trust-policy.json`.

## Repair applied 2026-12-11T02:20Z

push trigger, test path and registry pin wording corrected.
