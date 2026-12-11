# D2 Admission binding — owner decision

Status: **owner-approved (2026-12-11)**.

Decision: adopt exact tree/policy/evidence/grant binding as the target; make the
ADR 0009 author overlay opt-in with a compensating control. Bind tree/policy
now; bind evidence/grant when producers exist.

Conditions: live admission must pass the binding flags or explicitly retain a
weaker-preview label; no source change is made by this decision record.

Affected pages: admission/role-contract, admission/reviewer-onboarding,
ADR 0009. Follow-up: implementation plan for live flags and opt-in overlay.


Implementation: tree/policy binding merged in #836. Still deferred: evidence-digest and grant-id producers, and author-overlay opt-in configuration.
