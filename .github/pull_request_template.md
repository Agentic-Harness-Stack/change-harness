## Why

<!-- Problem, risk, owner decision, issue, or ADR this addresses. Link it. -->

## What changed

<!-- Behavior/artifact changed, boundaries, and explicit non-goals. One logical change. -->

## Authority/Risk

- Risk class: <!-- R0 / R1 / R2 / R3 / C0, and why -->
- Pins, root, policy, or C0 paths: <!-- touched? owner approval link -->
- Base SHA: <!-- commit this branch is based on -->
- Stack: <!-- parent PR(s) and merge order, or "none" -->
- Docs describe: <!-- current behavior / target state; where the other is documented -->

## Validation

- [ ] Targeted tests: <!-- exact command or CI job -->
- [ ] Negative cases / fail-closed evidence: <!-- when applicable -->
- [ ] `git diff --check` clean
- [ ] gitleaks clean, or no secrets added
- [ ] Docs link/layout checks, when docs changed
- [ ] Lint, type, pin, and trust checks, when applicable

Commands/CI links:

## Rollback

<!-- Exact revert or recovery, and any state git revert does not restore. -->

## Follow-ups

<!-- Deferred work, open risks, and tracking issues. Write "None" if empty. -->
