# Decision brief for owner / Architecture Review Group

Status: **decision options only**. This brief does not approve any change. The
audit has 66 blocked pages; the groups below cover the decisions that unblock
them. Evidence and per-page dispositions are in `../pages/` and
`owner-queue.md`.

## D1. Live authority and ruleset control

- Decision: keep the current owner-bypass ruleset with only `test`,
  `test-311`, `ledger-integrity`, or apply the intended verdict/root-approval
  required checks and remove the `always` bypass?
- Why blocked: #672 is closed without the control; live `main protection`
  lacks `change-harness/verdict` and root approval; `ledger` has no effective
  rules.
- Recommended default: treat the current state as preview-only; do not claim
  gate readiness. Any ruleset change is C0/owner work with a recorded rollback.
- Affected: AR-07, AR-08, AR-12, authority/C0, trusted-verifier, ledger,
  required-check-audit, repository-layout.

## D2. Admission binding and author overlay

- Decision: require exact tree/policy/evidence/grant binding in live admission
  and make ADR 0009 author overlay opt-in, or accept the current weaker binding.
- Why blocked: live workflows always pass `--author` and omit
  `--tree`/`--policy-digest`/`--evidence-digest`/`--grant-id`.
- Recommended default: security requires binding for R1+; author overlay is a
  deployment opt-in, not a base-contract default.
- Affected: role-contract, author-principal-mapping, ADR 0009, reviewer-onboarding.

## D3. Permit, ledger, and merger semantics

- Decision: restore `check_run_id` matching and ledger recording; choose
  `result_tree_sha` = PR head vs candidate/landing; add `merge_style`; decide
  ledger event signing.
- Why blocked: live v0.1 writes head-tree permits; merger does not record
  `check_run_id`; shared ledger events are unsigned; `ch why` has no ledger view.
- Recommended default: keep v0.1 head-tree semantics until v0.2 candidate-tree
  is wired end-to-end; label unsigned events as a real gap; do not mix the two.
- Affected: permit-and-ledger, permits/ledger, permit-signing, merger-identity,
  trusted-verifier, landing-authority.

## D4. C0 grants and root lifecycle

- Decision: implement live C0 standing-grant loading/quorum verification, or
  keep C0 per-change root-only; keep ADR 0028/0034 Deferred.
- Why blocked: the grant engine exists, but no live grant artifact/loader and
  no quorum recomputation; root recovery/establishment are Deferred.
- Recommended default: keep C0 per-change root-only for v0.1; reject standing
  grants until their live path and quorum checks are tested.
- Affected: c0-standing-grants, C0 approval runbook, ADR 0028/0034.

## D5. Control plane, Remote UI, and custody

- Decision: quarantine the experimental service from release/gate claims, or
  promote it with HSM/KMS custody, tenancy, HA, fail-closed store, and live
  publisher/merger.
- Why blocked: service is experimental/target; Remote UI missing-store
  fail-closed and OAuth/tenant/store checks are incomplete; App key custody is
  local in v0.1.
- Recommended default: quarantine; no production verdict publication; keep
  HSM/KMS and HA as target with explicit prerequisites.
- Affected: final-control-plane-service, control-plane-remote-ui,
  security README, ADR 0041/0043/0044.

## D6. Valid-unimplemented design roadmap

- Decision: for each target packet, choose `implement-later`, `defer`,
  `redesign`, or `archive` (17/8/4 recommendations in `../plans/`).
- Recommended default: implement only designs with a named owner, dependency,
  test, and rollback; defer the rest.
- High-priority: landing authority, R1 live admission, verifier provenance,
  provisioning, evidence collection, ADR 0045 observation.
- Affected: 29 target pages and their AR packets.

## D7. Adoption and status truth

- Decision: classify LegacyPilot/doc-harness as active adopters or historical
  references; decide the WorkBuddy default-seat vs community-example boundary;
  refresh program-status/roadmap/status metrics.
- Why blocked: live adopters exist but roadmap/status call them historical;
  WorkBuddy is community/unsupported while authority/roadmap still list it as a
  default seat.
- Recommended default: current adopters are active; WorkBuddy is community-only
  and not a default seat; status pages must cite live rulesets, not intent.
- Affected: program-status, roadmap, status, ADR 0007, host/WorkBuddy pages.

## D8. Policy calibration safety

- Decision: preserve `packages`/tier fields on `--write --force`, refuse
  destructive overwrite, and restrict `--out` to non-policy paths.
- Why blocked: current `--force` rebuilds from the plan and can drop fields it
  cannot express; `--out` is unrestricted.
- Recommended default: fail closed on destructive overwrite and protect
  `policies/universal.policy.json` / `policies/change-harness.policy.json`.
- Affected: policy-calibration, pptforge pilot, AR-18.

## Suggested order

1. D1/D2 (authority and binding) — unblocks security-critical current claims.
2. D3/D4/D8 — permit/ledger/C0/policy correctness.
3. D7 — status truth.
4. D5/D6 — service and target roadmap.
