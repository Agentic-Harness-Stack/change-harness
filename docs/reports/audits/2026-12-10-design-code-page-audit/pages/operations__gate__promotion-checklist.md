# Page audit: docs/operations/gate/promotion-checklist.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current
Audit state: code-verified
Doc reader: batch3-doc-3 (Doc Reader)
Code verifier: independent (batch3-verify-3)

## Verification basis

- Read: `docs/operations/gate/promotion-checklist.md`, `Makefile`, `.github/workflows/ci.yml`, `tools/integration_readiness.py`, `tools/live_pins.py`, `upstream/pins.yaml`, `upstream/upstream_check.py`, `scripts/check_workflow_boundaries.py`, `scripts/check_trust_policy.py`, `tools/check_trust_policy.py`, `tools/check_docs_integrity.py`, `tools/check_encoding.py`, `scripts/check_plan.py`, `tools/supply_chain_audit.py`, `pyproject.toml`, `docs/operations/r1/r1-readiness.md`, `docs/reports/audits/2026-12-08-overnight-readiness.md`, `docs/program-status.md`.
- Checks run (read-only): `python3 tools/integration_readiness.py --root . --fail-on-p0` -> exit 0, "P0 gaps: 0"; `python3 tools/live_pins.py --root .` -> exit 0, "live pins: OK"; `python3 upstream/upstream_check.py` -> exit 0, "upstream registry ok: 15 entries"; `python3 scripts/check_workflow_boundaries.py --root .` -> exit 0, 16 workflow files PASS.
- Live control read on 2026-12-10: `main protection` ruleset required checks are `test`, `test-311`, `ledger-integrity`; no merge-queue rule; no dependency-review workflow in `.github/workflows/`.
- The page, Makefile, tools, and workflows cited here are unchanged between base `2420fd8a` and working tree `c632d80`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Run the local promotion gate before proposing an adopter rollout; CI runs the same target" L3 | timing/behavior | current | `Makefile:51-59` defines `promotion-check`; `.github/workflows/ci.yml:426-434` has a `promotion-check` job that runs `make promotion-check`. The job has no event filter, so it runs on PR and push like `ci.yml` (`:3-6`). | verified | None. |
| C2 | "make promotion-check" L6 | command | current | `Makefile:51` defines the target; `Makefile:52-59` lists its eight commands. | verified | None. |
| C3 | "OSS P0 integration gaps are zero (`tools/integration_readiness.py --fail-on-p0`)" L11 | behavior/command | current | `Makefile:52` invokes it; `tools/integration_readiness.py:409-413` defines `--fail-on-p0`; `:448-450` exits 1 on P0 gaps/blocking workflow findings. Local run exits 0 with "P0 gaps: 0". | verified | The page states the intended check, not a permanent live state; the command fails closed. |
| C4 | "`upstream/pins.yaml` is live/target-current (`tools/live_pins.py`)" L12 | path/status | current | `tools/live_pins.py:2` says it is a "Read-only preflight for the live pins in `root/gates.lock`"; `:55` sets `GATES = Path("root/gates.lock")`; the tool contains no `upstream/pins.yaml` reference. `Makefile:53` runs `live_pins.py`; `Makefile:54` separately runs `upstream/upstream_check.py`, which *is* the pins.yaml validator (`upstream/upstream_check.py:6-9,34,824`). | contradicted | Wrong file/tool pairing: `live_pins.py` checks `root/gates.lock` (gate-script/workflow/verifier digests), not `upstream/pins.yaml`; the upstream registry check is the next bullet. Fix the checklist wording. |
| C5 | "the upstream registry schema/license/expiry is valid (`upstream/upstream_check.py`)" L13 | schema/command | current | `Makefile:54`; `upstream/upstream_check.py:6-9` describes schema/pins/compatibility validation and fail-closed expiry/provenance/license checks; `:824` defines the CLI. Local run exits 0. | verified | None. |
| C6 | "workflow boundaries and privileged-trigger rules (`scripts/check_workflow_boundaries.py`)" L14 | command/permissions | current | `Makefile:55` runs `python3 scripts/check_workflow_boundaries.py --root .`; the checker implements `pull_request_target`, environment/secret, PR-head, and parse rules (`scripts/check_workflow_boundaries.py:18-27,698-752`); local run exits 0 over 16 workflows. | verified | None. |
| C7 | "root trust policy, gate scripts, and gate workflows (`scripts/check_trust_policy.py`)" L15 | command/authority | current | `Makefile:56` invokes `tools/check_trust_policy.py`, a thin 23-line wrapper that runs `scripts/check_trust_policy.py` with the source paths (`tools/check_trust_policy.py:1-23`). The trust policy, gate-script, and gate-workflow checks are in the wrapped script (`scripts/check_trust_policy.py:1-30` et seq.). | verified | The checklist names the wrapped gate script; the Makefile names the wrapper. Substantively correct. |
| C8 | "docs layout/integrity, encoding baseline, and plan references." L16 | behavior | current | `Makefile:57-59` runs `tools/check_docs_integrity.py`, `tools/check_encoding.py`, and `scripts/check_plan.py`; all three files exist. | verified | None. |
| C9 | "It is **not** the full promotion proof:" L18 | authority/status | current | `Makefile:28-29` keeps `test` as a separate target; CI runs `test` in `ci.yml:24-71`, `review-security` in `:436-543`, and other jobs; the promotion target does not install the package or run the suite. | verified | None. |
| C10 | "`make test` (Python 3.12, modern `git`, `jq`) is required separately." L20 | command/tooling | current | `Makefile:2-6` documents Python 3.12+; `pyproject.toml:10` sets `requires-python = ">=3.12"`; tests use `git` (e.g. `tests/test_merge_group_check.py:44-79`) and `jq`-dependent workflow excerpts (`tests/test_enforce_rejection_reason.py:404-415`). | verified | Nuance: when jq is absent, the jq-dependent tests run against a shim (`tests/test_enforce_rejection_reason.py:404-415`), so "required" is a recommendation for the production runner, not a hard local import. |
| C11 | "CI's `review-security` job covers actionlint, gitleaks, zizmor advisory, OPA shadow/tests/bundle parity, Regal, Conftest, and SBOM/CVE/license." L21 | count/CI coverage | current | `ci.yml:436-543` `review-security` job: actionlint `:449-459`, zizmor advisory `continue-on-error: true` `:460-469`, gitleaks `:475-482`, OPA shadow/parity `:483-499`, Regal `:500-507`, Conftest `:508-519`, SBOM/CVE/license `:520-538`; `tools/supply_chain_audit.py` has a license policy and `--fail-on high` (`:209-227`, Makefile/CI `:531-537`). | verified | None. |
| C12 | "Root-signed OPA bundle/seat registry, online transparency, merge-queue required-check/auto-revert, and private-repo attestation/dependency-review decisions remain external blockers." L22 | status/gap | current | OPA remains shadow: `docs/operations/r1/r1-readiness.md:8` says the authority switch/rollback are root-owned; root seat registry is only examples (`root/seat-registry.example.json`); online transparency remains open (`r1-readiness.md:7`); merge-queue required-check/auto-revert remain open (`r1-readiness.md:6,41`; live ruleset has no merge-queue rule); no `dependency-review` workflow exists in `.github/workflows/`; `2026-12-08-overnight-readiness.md:100,188` records the private-repo attestation/dependency-review decisions. | verified | Gaps are accurately stated as external; they are not page drift. |
| C13 | "See [`docs/reports/audits/2026-12-08-overnight-readiness.md`]... and [`docs/operations/root/root-handoff.md`]..." L24-25 | path | current | Both files exist (`test -f` on 2026-12-10). | verified | None. |

## Findings

- `C4` is contradicted: the checklist pairs `upstream/pins.yaml` with `tools/live_pins.py`, but `live_pins.py` only inspects `root/gates.lock` gate/verifier digests (`tools/live_pins.py:2,55`). `upstream/pins.yaml` is validated by `upstream/upstream_check.py` (`:6-9,34,824`), which is the next bullet and the next Makefile command (`Makefile:54`). This is a doc-only misattribution; the actual promotion target runs both checks. The likely intended wording is "`root/gates.lock` is live/target-current (`tools/live_pins.py`)".
- `C7` is a naming nuance, not a contradiction: the Makefile runs the `tools/check_trust_policy.py` wrapper, which runs `scripts/check_trust_policy.py`; the page names the underlying gate script.
- `C10` is accurate as a tooling recommendation; when jq is absent the jq-dependent workflow excerpts run against a shim (`tests/test_enforce_rejection_reason.py:404-415`), so "required" describes the production runner, not a hard local import.
- `C12` is verified as a status/gap statement. The live ruleset still lacks the merge-queue required check and auto-revert; OPA is still shadow; online transparency and root-signed seat registry remain open; no dependency-review workflow exists. These are valid-unimplemented/external items, not contradictions of this page.
- Target claim that is correctly not implemented: none on this page; C12 describes gaps rather than claiming implementation.
- Unverifiable from this tree: whether the external root/attestation/dependency-review decisions have been made outside the repository; the page itself says they are external blockers.

## Proposed disposition

- `drift_type` (proposed): `sync-drift` for C4 (wrong tool/file attribution); `none` for C1-C3, C5-C13. C12 is an accurate gap statement, not drift.
- `design_disposition` (proposed): `update-doc` for C4—change it to `root/gates.lock` + `tools/live_pins.py`, and leave `upstream/pins.yaml` to the `upstream_check.py` bullet. Keep the rest current.
- `repair_target` (proposed): doc only.
- `owner_decision`: no for C4 wording; no for the rest.
- Next action: doc owner fixes the C4 bullet; optionally add a sentence that jq-dependent excerpts fall back to a shim when jq is absent (C10 nuance).

## Current-main revalidation 2026-12-10T15:10Z

Revalidated at `origin/main` `91e32e7` in clean worktree `/tmp/kilo/ch-audit-current`
(base `2420fd8`, audit working tree `c632d80`). The page is unchanged; `Makefile`
changed only the unrelated `validate` test path, and `ci.yml` changed only test
paths in this range. Live main moved to `dd7ea5e3` (#812), which changes
`root/gates.lock` and removes the WorkBuddy template from the pinned set; the page
file is byte-identical at both revisions. No source/page edit was made; only this
addendum was appended.

Evidence at `91e32e7`:

- `make promotion-check` -> exit 0; `integration_readiness --fail-on-p0` -> "P0 gaps:
  0"; `live_pins.py` -> "live pins: OK"; upstream registry 15 entries; 16 workflow
  files PASS; `check_trust_policy.py` -> `ok: true`, `code_pins_checked: true`;
  docs integrity OK; encoding baseline ok; plan ok.
- `tools/live_pins.py:2,55` still reads `root/gates.lock` only;
  `upstream/upstream_check.py:6-9` is the `upstream/pins.yaml` validator.
  `Makefile:53-54` runs them separately.
- `ci.yml:426-434` still runs `make promotion-check`; `ci.yml:436-543` still has the
  `review-security` job with actionlint, gitleaks, zizmor advisory
  (`continue-on-error: true`), OPA shadow/tests/bundle parity, Regal, Conftest,
  and SBOM/CVE/license.
- Live `main protection` (27826412, read 2026-12-10T15:25Z) still requires only
  `test`, `test-311`, `ledger-integrity`; no merge-queue rule; no
  dependency-review workflow exists in `.github/workflows/`. The pull-request rule
  has `required_approving_review_count: 0`, `require_extra_approval_for_unattributed_changes: true`,
  and the `always` bypass actor `User 206904126` remains.

| ID | Status at 91e32e7 | Evidence | Remaining gap |
|---|---|---|---|
| C1-C3 | verified (unchanged) | `Makefile:51-59`; `ci.yml:426-434`; the promotion run above exits 0 with P0 gaps 0. | None. |
| C4 | contradicted (remaining) | Page L12 still pairs `upstream/pins.yaml` with `tools/live_pins.py`; `live_pins.py` reads `root/gates.lock`, and `upstream_check.py` validates the registry. | Fix the bullet as in the base report. |
| C5-C8 | verified (unchanged) | The promotion run above: upstream 15 entries, 16 workflows PASS, trust policy `ok: true`, docs/encoding/plan OK. | None. |
| C9-C10 | verified (unchanged) | The promotion target does not install/run the suite; `pyproject.toml` requires >=3.12; jq-dependent excerpts still use a shim when jq is absent (`tests/integration/gate/test_enforce_rejection_reason.py:409-416`). | Only the base report's test-path pointer moved. |
| C11 | verified (unchanged) | `ci.yml:436-543` still covers the named tools; zizmor remains advisory. | None. |
| C12 | verified (unchanged) | Live ruleset has no merge queue; no dependency-review workflow; OPA remains shadow and no live seat registry exists (`root/seat-registry.example.json` only; `r1-readiness.md:6,8,32,41-42`). | External blockers remain accurately stated. |
| C13 | verified (unchanged) | Both linked files exist. | None. |

### Fixed

- None. The C4 misattribution is still present.

### Remaining

- C4 doc wording. C12 remains a correct external-blocker statement, not drift.
- Live ruleset still has no merge-queue required check; `change-harness/verdict`
  and root-approval are not required; `strict_required_status_checks_policy` is
  false; the `always` bypass actor remains (see the required-check audit).

### New issues

- The base report's C10 evidence pointer is stale after the test-tier move:
  `tests/test_enforce_rejection_reason.py:404-415` is now
  `tests/integration/gate/test_enforce_rejection_reason.py:409-416`. Claim unchanged.
- Live main `dd7ea5e3` changes `root/gates.lock` `gate_scripts_digest` to
  `sha256:d74cafc5...` and removes the WorkBuddy template paths from
  `GATE_SCRIPT_FILES`; the promotion check/pin mechanism is unchanged, and the
  page does not reference WorkBuddy.
- Cross-page observation, not a page contradiction: the live review/verdict
  controls remain the ones recorded in the required-check audit (verdict not
  required, `always` bypass, zero required approvals); the promotion page's
  C12 external-blocker list does not enumerate the bypass, which is covered
  there rather than here.

## Repair applied 2026-12-10T17:30Z

doc-only repair applied: live pin source is root/gates.lock; upstream/pins.yaml is metadata.
