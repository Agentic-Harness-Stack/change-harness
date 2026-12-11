# Structural audit: docs/adr/0016-structural-skips-are-not-failures.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical (rejected ADR; retained for decision value)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; ADR registry/status cross-check; current policy and
zero-skip code inspected read-only.

Labeling: **correct and explicit**. L3 says "Rejected by ADR 0040 ...; the
premise-false correction stands; ADR 0018 adopted the partition invariant."
The page does not present the rejected classification as current enforcement;
the measured-correction section (L323-404) records why it was not adopted.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Status: Rejected by ADR 0040 (2026-12-09); the premise-false correction stands; ADR 0018 adopted the partition invariant." (L3) | status/authority | historical | `docs/adr/status.json` 0016 = Rejected/none; `docs/adr/README.md:45`; ADR 0018 L519, L658 records the partition invariant. | verified | ADR 0018 is itself Deferred by ADR 0040; "adopted" is an ADR relationship, not live enforcement. |
| C02 | Classification R0 docs-only; the mechanism is specified here and implemented by later C0/R3 PRs (L4-7). | authority/lifecycle | historical | No `src/`, `scripts/`, `policies/`, or `root/` change in the ADR; later classification claims are explicitly conditional. | verified | Correctly distinguishes design text from implementation authority. |
| C03 | Baseline `main` at `8c8ff3d`, synced 2026-11-29; line numbers refer to that tree (L8-10). | evidence baseline | historical | `git cat-file -t 8c8ff3d` = commit; page repeatedly frames facts as measured at that baseline. | verified | Historical baseline is honest; it is not a current code map. |
| C04 | Proposed `structural_skips` list in the base-tree policy; `policies/**` is C0; a PR's copy is not consulted (L139-147). | authority/design | rejected proposal | Current `policies/change-harness.policy.json` has no `structural_skips` key; no matcher implementation was found. | not-implemented | Correctly a rejected proposal, not current policy. |
| C05 | "Measured correction ... the premise is false, so the classification is not needed" (L323-331); both skips were environment-wiring failures fixed by the deps-bin `PATH` change. | evidence/correction | historical | Page's measured run record; current `scripts/ci_evidence.py:252` still requires `counts["skipped"] == 0`. | verified | The zero-skip rule remains as the page says. |
| C06 | Decision: classification mechanism not adopted; zero-skip rule unchanged; fix is the environment (#414), and a future structural skip needs a new ADR with a measured demonstration (L377-391). | decision/status | historical | No structural-skip policy/consumer; `scripts/ci_evidence.py:252` and `scripts/trusted_evidence.py` still use skip counts/IDs. | verified | The rejected channel is absent, matching the decision. |
| C07 | "#415 should land as this document ... not as a specification for locking down a skip list" (L395-397). | process/consequence | historical | The page is the retained rejected ADR; this is a self-recorded process outcome. | self-asserted | No separate #415 artifact is needed for this structural check. |
| C08 | Related ADRs 0004, 0012, 0013 and scripts `prepare_test_deps.sh`, `trusted_tests.py`, `trusted_evidence.py` (L11-14). | dependency/reference | historical | ADR 0004/0013 and all three scripts exist; ADR 0012 exists as `0012-cli-c0-boundary.md` and is Superseded by ADR 0036. | verified (with stale references) | No broken Markdown links; the ADR 0012 title differs from the inline description and is historical. |

## Structural findings

- The rejected status is unmistakable at the top and repeated by the measured
  correction. The "Decision" section is a record of what was rejected, not a
  current control; a skimming reader could still mistake the long decision text
  for an adopted mechanism, but the page's status and correction resolve it.
- The cited test files have drifted from the page's baseline:
  `tests/test_cli_help_exit.py` is absent at the audit base (the launcher help
  assertion was subsequently dropped/renamed into
  `tests/package/test_packaging.py`), and `tests/test_tooling_baseline.py` exists
  at the audit base but has since moved to `tests/contract/tooling/`. This is
  acceptable for an ADR whose baseline is `8c8ff3d`, but the page should not be
  used as a current test map.
- ADR 0012 is now titled "The CLI is C0 only where it carries gate authority"
  and is Superseded by ADR 0036. The inline parenthetical "C0 names gate
  authority" is historical shorthand, not a current status claim.

## Dependencies

- Markdown links: none broken.
- Stale historical code/test references only (the CLI-help suite is gone; the
  tooling test moved after the audit base). No current policy or runtime
  dependency is broken.

## Disposition

**keep-labeled.** The Rejected label and the premise-false correction are
correct and retain decision value. No status change is needed; only the usual
caution that a rejected ADR's baseline line numbers are not current pointers.
