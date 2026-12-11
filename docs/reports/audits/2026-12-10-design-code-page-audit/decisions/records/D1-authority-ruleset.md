# D1 Authority/ruleset — owner decision

Status: **owner-approved preview-only (2026-12-11)**.

Decision: keep the live ruleset in preview-only state; do **not** apply the
verdict/root-approval required checks or remove the `always` bypass yet. Approve
the staged sequence only as a future owner-authorized change:
verdict check → root-approval when a root exists → remove bypass last.

Conditions: #672/root/key and rollback plan; live main currently lacks
verdict/root-approval and ledger rules. C0/live change remains separate.

Affected pages: authority/c0-and-root, trusted-verifier, permits/ledger,
required-check-audit, repository-layout, ADR 0022, ADR 0036, ADR 0040.
