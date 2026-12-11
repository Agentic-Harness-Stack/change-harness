# D8 Policy calibration — owner decision

Status: **owner-approved (2026-12-11)**.

Decision: adopt fail-closed `--out` protection; redesign `--force` so it either
preserves or refuses fields the plan cannot express (`packages`/tier lists), with
no hidden old-file merge.

Conditions: C0/policy-path review before source change. Affected pages:
policy-calibration, pptforge-pilot. Follow-up: implementation plan + tests.


Implementation: protected --out and force-loss refusal merged in #829.
