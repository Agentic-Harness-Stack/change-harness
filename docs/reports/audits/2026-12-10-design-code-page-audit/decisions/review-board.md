# Architecture Review Board — dispositions

Date: 2026-12-10. Reviewers: Architecture, Security/Authority,
Product/Operations. Input: independent opinions in `reviews/`. The board
recommends; C0/root/ruleset/ADR status/custody/live authority still require
owner sign-off.

| Group | Board disposition | Conditions | Owner sign-off | Page impact |
|---|---|---|---|---|
| D1 Authority/ruleset | **Owner-approved preview-only (2026-12-11); no live ruleset change yet.** Adopt the staged sequence only when authorized: verdict check, then root-approval when a root exists, remove `always` bypass last. | #672/root/key and rollback plan; live main currently lacks verdict/root-approval and ledger rules. | Required | authority/C0, trusted-verifier, ledger, required-check, repository-layout stay reviewed/blocked. |
| D2 Admission binding | **Owner-approved (2026-12-11): exact tree/policy/evidence/grant binding; author overlay opt-in.** | Bind tree/policy now; evidence/grant when producers exist; compensating control for author overlay. | Required (live admission/ADR 0009) | role-contract, author mapping, reviewer onboarding become review-recommended. |
| D3 Permit/ledger | **Owner-approved (2026-12-11): staged v0.1.** restore `check_run_id`, add `merge_style`, keep head-tree semantics; defer signed ledger/candidate-tree claims. | Ledger ruleset and signing remain target; no mixing. | Required | permit/ledger/merger/trusted pages reviewed; implementation gaps remain. |
| D4 C0 grants/root lifecycle | **Owner-approved (2026-12-11): C0 per-change root-only; grants/recovery deferred.** | Grant engine lacks live artifact/loader/quorum recompute; 0028/0034 stay Deferred. | Required | C0 grants/root pages remain blocked pending owner. |
| D5 Control-plane/custody | **Owner-approved (2026-12-11): quarantine; promotion deferred.** | No production publisher/merger/HSM/KMS/HA claim; missing-store must fail closed. | Required | control-plane/Remote UI/security/service pages remain blocked. |
| D6 Target roadmap | **Owner-approved (2026-12-11): 17/8/4 gated backlog, not funding.** | First slices: landing object and R1 port with named owners; dependencies shared with D1-D4. | Only for ADR status/C0/root/custody | Target pages get Architecture Review status; implementation stays gated. |
| D7 Adoption/status truth | **Owner-approved (2026-12-11): truth repair.** LegacyPilot R0 enforce, doc-harness shadow/R1, WorkBuddy community-only; refresh dated metrics. | Owner confirms adopter classes and default-seat boundary. | Required (default-seat/adoption) | program-status/roadmap/status/ADR 0007/host pages reviewed. |
| D8 Policy calibration | **Owner-approved (2026-12-11): fail-closed `--out`; redesign `--force` field preservation.** | Protect universal/self policy; preserve/refuse `packages`/tier fields; no hidden old-file merge. | Required (policy path/C0) | policy-calibration/pptforge pages reviewed; source change gated. |

## Quorum

- D2/D3/D4/D5/D6/D7/D8: at least 2 reviewers agree on the conditional disposition.
- D1: Architecture recommends staged adoption, Security recommends deferring live change; the board records **preview-only** and defers the live ruleset change. No quorum for an immediate live change.
- All dispositions are conditional recommendations, not owner approvals.

## Closure effect

- All 8 groups now have a review disposition; no group remains "unreviewed".
- The 66 blocked pages are triaged into these decisions. Pages needing only Architecture Review status can close after the group records the target disposition; C0/root/ruleset/custody/live changes remain `blocked-decision` until owner sign-off.
- Next implementation gates: D1/D2 first, then D3/D4/D8; D7 is documentation truth; D5/D6 remain quarantined/gated.
