# Sync-drift implementation fixes — batch 1

Status: repair backlog, not applied. Base `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`.
No source or root file was changed by the audit.

## P0 — committed malformed root artifact

`root/gates.lock` contains unresolved conflict markers at lines 35-41
(`<<<<<<< HEAD`, `=======`, `>>>>>>> b59b856...`). `yaml.safe_load` fails.
`scripts/check_trust_policy.py` and `tools/live_pins.py` still return `ok: true`
because they parse digest lines, so the trust check cannot detect its own
malformed pin source.

Repair:
- regenerate `root/gates.lock` from a clean tree (both digest sides are currently
  identical, so no digest value needs inventing);
- add a strict YAML/format parse check to `check_trust_policy.py` and
  `live_pins.py`; the check must fail on conflict markers;
- treat this as C0/owner repair with a fresh pin review.

## P1 — authority/live admission

- Pass `--tree`, `--policy-digest`, `--evidence-digest`, and `--grant-id` to the
  live `check_admission_inputs.py` invocation, or stop claiming exact
  base/head/tree/policy binding (`change-harness-enforce.yml:916-929`,
  `verdict.yml:608-619`).
- Decide the author-overlay default: live workflows always pass
  `--author github:<login>`; base admission is author-agnostic.
- Enforce `ch reviewer test` independence and secret scanning, or remove those
  claims; add the five missing REV codes or delete them.
- Wire reviewer-seat revocation into quorum, or keep it target.
- Add candidate digest to `root_handoff`, or keep it target.

## P1 — permit/ledger/merger

- Restore `check_run_id` matching and ledger recording, or remove the guarantee
  from `permit-and-ledger.md`.
- Decide `result_tree_sha` semantics: current code uses the PR head tree; ADR
  0045 target uses a candidate/landing tree. Do not mix them.
- Add `merge_style` to the gate `MERGED` event or align `check_ledger.py`.
- Make `root/gates.lock` parseable; apply real ledger rules (no deletion, no
  force-push, narrow bypass) as owner action.
- Decide whether signed-report verification must be inside `merge_pr.mjs`, not
  only the workflow.
- Add immutable release tags/rollback, App Manifest flow, Gerrit auth parity, and
  the root-signed waiver only if the Architecture Review Group keeps them.

## P2 — verifier/compliance

- Decide whether online transparency mode/result recording is target or should
  be implemented; it is not admission-wired today.
- Enforce single-mode counting across an admission, or label it unenforced.
- Fix `ruleset_apply.py --check`: it currently drops protected branch/exclude
  conditions and can pass an unsafe intended change.
- Update the audited stale test module paths in the required-check audit.

## Batch 2 — ADR implementation gaps

- Explicitly tier `services/`, `deploy/`, `templates/` non-Markdown, and other known non-C0 paths; default C0 remains the backstop.
- Fix ADR 0013 root-approval implementation: signature scope, nonce reporting/replay, `c0_paths_digest`, schema reader, epoch source, sidecar naming.
- Restore live admission binding flags (`--tree`, `--policy-digest`, `--evidence-digest`, `--grant-id`) and decide the author overlay default.
- Fix ADR 0027 workflow copying all head `src/` into the base overlay; trust only pinned files.
- Keep ADR 0028/0034 Deferred unless owner re-approves; if approved, fix `last_seen_ref`, policy seal credentials, genesis signature check, pin ancestry, actor authentication and apply write-back.
- Fix path-like `extends` so it cannot raise the effective policy floor; add an audited-ref scenario test.
- Add production receipt producer/automated receipt checks only if ADR 0020 remains current.
- Repair `root/gates.lock` and add strict parse checks (repo-wide P0).

## Batch 3 — operations implementation gaps

- Remote UI: fail closed when the store is missing; validate OAuth/tenant/store in `ch server --check` or narrow the upgrade runbook.
- Final E2E: build the ruleset comparison from real current state, not `current=desired`; otherwise remove the "no weakening" guarantee.
- R1 root agent: fix node-key/cosign incompatibility and add author self-attestation rejection; the current key path cannot sign/verify as documented.
- Release quarantine: rescue/establishment modules still ship in the wheel and are pinned; complete ADR 0040 quarantine or label the exemption.
- Gate/runner: align live runner labels and evidence job placement; add required review control only if owner approves.
- Root artifacts: `root/gates.lock` conflict markers remain the repo-wide P0.

## Policy calibration findings (2026-12-10T15:10Z)

- `ch policy calibrate --write --force` now accepts `risk_ceiling`/`default_risk`/`c0`, but still rebuilds from the plan and can drop `packages`/tier fields. Preserve/narrow those fields or refuse overwrite; add a destructive-field test.
- Restrict `--out` so it cannot overwrite `policies/universal.policy.json` or `policies/change-harness.policy.json`.
- Correct C17/C18: the universal policy is an input; `--force` can remove fields the plan cannot express.
- Add tests for stdin, default output, write-failure cleanup, multi-demotion order, JSON error shape, and output-path protection.
