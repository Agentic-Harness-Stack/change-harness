# Page audit: docs/adr/0026-verdict-phase-supply-is-explicit.md

Base: `74b3f62` (current-main page; ledger `base_sha`)
Lifecycle: current (accepted ADR, with historical 92aba10/413b09e verification notes)
Audit state: code-verified
Doc reader: kilo (page-first audit)
Code verifier: kilo (page-first audit)

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| A01 | "this ADR was formerly `0024-rev-1` … renumbered to `0026` by ADR 0040" (L3-9) | history | current | `docs/adr/0040-v0-1-authority-decisions.md:59,140`; `docs/adr/0024-verdict-phase-supply-is-explicit.md:3-4` | verified | Alias already applied on disk. |
| A02 | Status: "partially implemented; D8.3/D8.4 open" (L7) | status | current | `docs/adr/0026-verdict-phase-supply-is-explicit.md:69-72` says "D8.3 practical coverage is covered by the #561 collection test"; `tests/contract/ci/test_externally_satisfied_is_supplied.py:1-46` parses `ci.yml` | contradicted | Header contradicts its own 2026-12-11 implementation status. |
| A03 | "D8.3 … **not implemented.** No test parses `ci.yml` …" (L53, L109) | test/behavior | current | `tests/contract/ci/test_externally_satisfied_is_supplied.py:66,340-465` parses the profile, Makefile and every `ci.yml` `unittest discover`; suite passes (41 tests together with `test_verification_externally_satisfied`) | contradicted | D8.3's exact "verbatim command" rule was not used, but its practical invariant (declared `docs` is actually collected by `ci`) is implemented. |
| A04 | Proposed D8.3 invariant: "assert the step's `run:` contains the profile's phase command verbatim" (L113) | design | target | No such string-containment assertion; the shipped test checks discover start/pattern/collection instead (`test_externally_satisfied_is_supplied.py:44-55,415-465`) | not-applicable | Superseded by a different, stronger collection check. |
| A05 | D8.4 "pre-publish `checks` gate … was **not implemented**"; "no step that reads the `ci` conclusion on the subject SHA" (L126,L133) | behavior/authority | current | `.github/workflows/verdict.yml` has `checks: write` (`:50,:336`) and reads `workflow_run.conclusion` (`:78,:132,:326`), but no `check-runs`/status read for `ci`; `grep` finds no such step | verified | Still open at current main. |
| A06 | Shipped profile: `externally_satisfied = ["docs"]`, `R0 = ["static","docs"]`, `autonomy_ceiling = "R3"` (L82,L148,L315-324) | fields | current | `profiles/change-harness.json:36-40,56-59`; probe prints `R0 ('static','docs')`, `ext ('docs',)`, ceiling `R3` | verified | Values unchanged. |
| A07 | Schema is "array of strings with `maxItems: 1`" (L88,L243,L353) | schema | current | `spec/admission/schemas/verification-profile.schema.json:35-50` | verified | Object `{job,step}` form did not ship. |
| A08 | "`authority = required − externally_satisfied`; `tests` can never be delegated; `evaluate()`/`validate_report` subtract the same set; `profile_digest` includes it" (L94,L105) | behavior/schema | current | `src/change_harness/verification/verification.py:103-143,288-320`; `src/change_harness/verification/verification_report.py:51,171`; tests in `tests/contract/ci/test_verification_externally_satisfied.py:284-344,495-523` | verified | Semantics shipped. |
| A09 | Tests now live in `tests/test_verification_externally_satisfied.py` (L104,L221,L280) | path | current | File is at `tests/contract/ci/test_verification_externally_satisfied.py`; source also moved to `src/change_harness/verification/verification.py` | contradicted | Paths are 413b09e-era; L69-72 acknowledges the tier move, but body claims remain. |
| A10 | `docs` delegation rests on `discover -s tests` being a superset of `make validate`; explicit `tests.test_schemas` step not added (L54,L64,L118,L352) | command | current | `.github/workflows/ci.yml:70-74` uses `unittest discover`; `Makefile:35-36` runs `tests.contract.schemas.test_schemas`; no explicit phase step; collection test asserts the discover collects the module | verified | Command path in prose (`tests.test_schemas`) is stale; mechanism verified. |
| A11 | Live ruleset requires `test` / `test-311` / `ledger-integrity`; no `evidence`/`shadow`; no verdict (L65,L123-125,L287) | live control | current | Corroborated by `docs/adr/0022-do-not-gate-the-ruler.md:3,50-52`, `docs/design/authority/c0-and-root.md:24`, `docs/design/architecture/repository-layout.md:111`; not re-measured here | unknown | External fact; page itself says re-measure and do not cite as current proof. |
| A12 | "`docs/adr/0025-verdict-bootstrap-path.md` does not exist"; action unfulfilled (L231,L239) | path/action | current | `ls docs/adr/0025*` → absent; ADR index records it as never written (`docs/adr/README.md:86`) | verified | Latent bootstrap gap remains future work. |
| A13 | "R0/R1/R2/R3 passable at R3, C0 blocked by root approval" (L327-343) | behavior | current | Probe: R0/R1/R2/R3 `blocked=False`; C0 `blocked=True, reason=C0 requires root approval`; `CEILINGS=('R0','R1','R2','R3','C0')` | verified | Matrix matches. |
| A14 | D8.6 R0 carve-out "NOT in the shipped loader — and is not needed" (L291) | behavior | current | Loader has no R0 carve-out (`verification.py:126-143`); shipped R0 keeps `static` local; tests assert R0 still needs static (`test_verification_externally_satisfied.py:145-166`) | verified | Moot, as stated. |
| A15 | "What did NOT ship" table lists D8.3 absent (L349) | status | current | D8.3 practical coverage exists via `tests/contract/ci/test_externally_satisfied_is_supplied.py` | contradicted | Same contradiction as A02/A03. |

## Findings

- `A02`/`A03`/`A15`: the page is internally inconsistent. The 2026-12-11 implementation status (L69-72) says D8.3 practical coverage is covered by the #561 collection test, while the header and D8.3 body still say D8.3 is open/not implemented. Current main contains `tests/contract/ci/test_externally_satisfied_is_supplied.py`, which parses the profile, `Makefile`, and every `ci.yml` discover and fails if `docs` is not collected. D8.3's *literal* string-containment design did not ship, but its purpose does.
- `A05`: D8.4 remains a real implementation gap: the verdict still does not read the `ci` conclusion on the subject SHA before publishing green. The only `conclusion` reads are the triggering `workflow_run` and the root-approval upload selection, not `ci`.
- `A09`: current-main readers hit stale paths. `src/change_harness/verification.py` moved to `src/change_harness/verification/verification.py`, and the test module moved to `tests/contract/ci/`. L69-72 acknowledges the move but the body still presents the old paths as current.
- `A10`: `make validate` now runs `tests.contract.schemas.test_schemas`, not `tests.test_schemas`; the delegation mechanism is still discover-based and is now machine-checked.
- `A11`: the required-check set is an external repository fact, unverifiable from this clone; it is corroborated by several current docs but should be re-measured before reuse.
- `A12`: ADR 0025 is absent; the bootstrap-path action remains valid-unimplemented.
- No contradiction found in the shipped profile/schema/loader/evaluation semantics or the four-risk matrix.

## Proposed disposition

- `drift_type`: mixed `sync-drift`
- `design_disposition`: keep the accepted decision; correct the D8.3 status and moved paths; record D8.4 as the one remaining implementation gap; keep D9/0025 as future work.
- `repair_target`: doc (status/paths/D8.3 table); implementation only if D8.4 is still wanted.
- `owner_decision`: yes for D8.4 and the required-check premise; no for the verified shipped semantics.
- Next action: update L7/L53/L109/L349 to the shipped collection-test state, replace 413b09e paths with current paths, and record D8.4 as intentionally open or schedule it.

## Post-merge revalidation 2026-12-17

Target: `5d98d0fd4f0d5b743b99ffab51c8068ec54f6f98`. Page doc unchanged since base `74b3f62`.

### Fixed claims
- None: no previously contradicted claim in this report is fixed at current main.

### Remaining contradictions
- `A02`/`A03`/`A15` remain: `docs/adr/0026-verdict-phase-supply-is-explicit.md:7,53,109,349` still say D8.3 was not implemented/absent while `:69-72` says the #561 collection test covers it. `tests/contract/ci/test_externally_satisfied_is_supplied.py` exists and the two CI contract modules pass at HEAD (41 tests OK).
- `A09`/`A10` remain: old paths `tests/test_verification_externally_satisfied.py` and `src/change_harness/verification.py` are absent; current files are `tests/contract/ci/test_verification_externally_satisfied.py` and `src/change_harness/verification/verification.py`. `Makefile:36` runs `tests.contract.schemas.test_schemas`, not the prose's `tests.test_schemas`.
- `A05` remains open: `.github/workflows/verdict.yml` has no read of the `ci` conclusion on the subject SHA; its `conclusion` reads are `workflow_run` gating and the root-approval upload-run lookup (`:466`), not a `ci` gate.
- `A11` remains an external ruleset fact, not re-measured here; current docs still report only `test`/`test-311`/`ledger-integrity` required and no live verdict.

### Eligibility (`blocked-decision` -> `design-judged`)
- Not eligible: active doc contradictions remain and D8.4 still needs an owner implementation decision; remaining is not only target/deferred.

### Owner decisions
- Still open: whether to implement D8.4's pre-publish `ci` conclusion gate, and re-measure the required-check premise before relying on it. No owner decision is needed for the verified shipped profile/schema/loader semantics.

### Evidence
- `PYTHONPATH=src python3 -m unittest tests.contract.ci.test_externally_satisfied_is_supplied tests.contract.ci.test_verification_externally_satisfied -q` -> 41 tests OK.
- `grep -n "conclusion" .github/workflows/verdict.yml` -> workflow_run/upload-run reads only; no `ci` conclusion read.
- `profiles/change-harness.json:56-59` remains `externally_satisfied: ["docs"]`, `autonomy_ceiling: "R3"`; `spec/admission/schemas/verification-profile.schema.json` unchanged.
