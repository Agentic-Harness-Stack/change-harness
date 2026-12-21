# Architecture Review Group — packets from batch 1

Status: **pending**. The audit has not approved any design. The Architecture
Review Group (architecture, security/authority, product/ops; 2/3 quorum; owner
sign-off for C0/authority) must decide each packet.

| Packet | Pages/claims | Decision requested | Audit recommendation |
|---|---|---|---|
| AR-01 | `verification/transparency-modes.md` T9/T11/T16-T18 | Implement online transparency mode + recorded result/anti-downgrade, defer, or redesign? | Target is coherent but not admission-wired; defer until OSS-033 and schema support are funded. |
| AR-02 | `verification/keyless-signing-mode.md` C34/C43 | Enforce admission-wide single key mode and registry verifier selection, or keep target? | Implementation gap; design appears sound, but requires per-seat verifier selection and a both-provided negative test. |
| AR-03 | `permits/merger-identity.md` C22-C26; `admission/landing-authority` target | Keep landing object/LandingPort/lease/batch landing target, or narrow? | Design is advanced but adds a new authority object; require a staged implementation plan and owner sign-off. |
| AR-04 | `verification/trusted-verifier.md` D-19/G-07; `permits/ledger.md` target | Signed ledger events vs receipt chain; which is required for v0.1? | Keep target, but do not present ledger/receipt as complete; scope v0.1 to hash-chained unsigned events. |
| AR-05 | `architecture/factory-product-consumer.md` C12/C18/C22/C24 | Are immutable releases, App Manifest onboarding, five-decision config, and waiver still desired? | Treat as target unless owner re-approves; current docs must be corrected. |
| AR-06 | `admission/role-contract.md` C36/C49; `admission/reviewer-onboarding.md` C14/C154 | Should live admission require exact tree/policy/evidence binding and be author-agnostic by default? | Security view: yes for binding; author overlay should be explicit deployment opt-in. |
| AR-07 | `authority/c0-and-root.md` C58/C62-C66 | Is the workflow-held App key and empty ledger ruleset acceptable current state? | No: mark as implementation gap; repair the lock and rulesets before claiming gate readiness. |
| AR-08 | `operations/gate/permit-and-ledger.md` C09/C14 | Restore `check_run_id` matching/ledger recording or retire the guarantee? | Implementation regression; restore or remove the claim. |

## Batch 2 packets

- **AR-09**: ADR 0028 recovery and ADR 0034 establishment pin path are Deferred. Decide keep deferred, redesign, or activate; current code is not a v0.1 authority claim.
- **AR-10**: ADR 0024/0024-rev-1 coverage and alias/renumber to 0026. Decide whether to accept the revision as 0026 and close D8.3/D8.4.
- **AR-11**: ADR 0040 layout/Q3 conflict with landed #718/#735 moves. Decide ratify experimental moves or revert; owner decision.
- **AR-12**: ADR 0009 author-overlay default and exact binding. Security recommendation: opt-in overlay and require tree/policy/evidence/grant binding for R1+.
- **AR-13**: ADR 0038/0040 control-plane quarantine vs packaged experimental release. Decide quarantine boundary and file count claim.

## Batch 3 packets

- **AR-14**: Remote UI missing-store fail-closed and OAuth/tenant/store validation. Is this a v0.1 requirement or target hardening?
- **AR-15**: Final E2E ruleset weakening check is currently vacuous; decide whether to implement real diffing or drop the guarantee.
- **AR-16**: R1 canary/root-agent and C0 approval runbook live path remain blocked by absent root artifacts and external canary; decide activation conditions.
- **AR-17**: Security HSM/KMS custody is target; decide whether current local custody is acceptable for v0.1 preview.

## Batch 4 target packets

The 29 target pages now have Design Evaluator scorecards and proposed recommendations in `pages/`. The Architecture Review Group must decide:
- implement-later: ADR 0001/0002/0014/0041/0042/0043/0044/0045/0047, R1 live admission, C0 grants, landing authority, verifier provenance, gh-aw integration, provisioning/onboarding, GitLab self-hosted, PPTForge pilot.
- defer: ADR 0008/0033/0046/0048, root manifest lifecycle, evidence collection, product, service README.
- redesign: ADR 0005, competitor design adoption, upstream adoption, roadmap.
No target page was marked stale merely for missing code.

## Batch 5 note

The 46 historical/research/index/governance/report/transitional pages were structurally screened, not code-parity audited. 20 need label/path updates; 26 are correctly labeled. No design decision is requested beyond existing owner queues.

## Current-main packet AR-18

`ch policy calibrate --write --force` now accepts `risk_ceiling`/`default_risk`/`c0`, but can still drop `packages`/tier fields; `--out` is unrestricted. Decide whether to preserve/narrow existing fields, refuse destructive overwrite, or restrict output paths. This affects consumer R2/R3 policy ownership and needs owner/security sign-off.

## Current-main adoption packet AR-19

LegacyPilot and doc-harness are live adopters (LegacyPilot enforce/R0 with a required
`change-harness/verdict`; doc-harness shadow/R1), but program-status/roadmap and
ADR 0007 still describe them as historical/reference or not-yet-adopted. Decide
whether they are active adopters or historical references and update the
roadmap/status/metrics; this is an owner decision.

## Current-main WorkBuddy packet AR-20

WorkBuddy was moved to `examples/community/` and is described as community/
unsupported, while `root/authority.yaml`/roadmap still list it as a default seat
and `check_trust_policy.py` still claims it is pinned under `templates/`.
Decide the seat/default policy and fix the pin comment/links.
