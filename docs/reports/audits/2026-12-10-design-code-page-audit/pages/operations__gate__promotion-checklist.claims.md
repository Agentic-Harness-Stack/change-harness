# Page audit: docs/operations/gate/promotion-checklist.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current
Audit state: claims-extracted
Doc reader: kilo (batch3-doc-3)
Code verifier: pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Run the local promotion gate before proposing an adopter rollout; CI runs the same target" L3 | timing/behavior | current | candidate: `Makefile`, CI workflows | pending | - |
| C2 | "make promotion-check" L6 | command | current | candidate: `Makefile` (`promotion-check`) | pending | - |
| C3 | "OSS P0 integration gaps are zero (`tools/integration_readiness.py --fail-on-p0`)" L11 | behavior/command | current | candidate: `tools/integration_readiness.py`, `Makefile` | pending | - |
| C4 | "`upstream/pins.yaml` is live/target-current (`tools/live_pins.py`)" L12 | path/status | current | candidate: `upstream/pins.yaml`, `tools/live_pins.py` | pending | - |
| C5 | "the upstream registry schema/license/expiry is valid (`upstream/upstream_check.py`)" L13 | schema/command | current | candidate: `upstream/upstream_check.py`, upstream registry | pending | - |
| C6 | "workflow boundaries and privileged-trigger rules (`scripts/check_workflow_boundaries.py`)" L14 | command/permissions | current | candidate: `scripts/check_workflow_boundaries.py` | pending | - |
| C7 | "root trust policy, gate scripts, and gate workflows (`scripts/check_trust_policy.py`)" L15 | command/authority | current | candidate: `scripts/check_trust_policy.py`, `root/`, `gate/` | pending | - |
| C8 | "docs layout/integrity, encoding baseline, and plan references." L16 | behavior | current | candidate: `docs/` checks invoked by `make promotion-check` | pending | - |
| C9 | "It is **not** the full promotion proof:" L18 | authority/status | current | candidate: `Makefile`, CI workflows | pending | - |
| C10 | "`make test` (Python 3.12, modern `git`, `jq`) is required separately." L20 | command/tooling | current | candidate: `Makefile`, `pyproject.toml` | pending | - |
| C11 | "CI's `review-security` job covers actionlint, gitleaks, zizmor advisory, OPA shadow/tests/bundle parity, Regal, Conftest, and SBOM/CVE/license." L21 | count/CI coverage | current | candidate: `.github/workflows/` `review-security` job | pending | - |
| C12 | "Root-signed OPA bundle/seat registry, online transparency, merge-queue required-check/auto-revert, and private-repo attestation/dependency-review decisions remain external blockers." L22 | status/gap | current | candidate: `root/`, `gate/`, merge-queue workflows | pending | - |
| C13 | "See [`docs/reports/audits/2026-12-08-overnight-readiness.md`]... and [`docs/operations/root/root-handoff.md`]..." L24-25 | path | current | candidate: `docs/reports/audits/2026-12-08-overnight-readiness.md`, `docs/operations/root/root-handoff.md` | pending | - |

## Scope notes

- Whole page is a current checklist: exact `make` target, per-check commands/paths, separate `make test` requirement, and named external blockers.
- C8 lists checks without naming the underlying scripts; candidate surface is the `promotion-check` Make target.
- No code verification performed; evidence column lists candidate surfaces only.
