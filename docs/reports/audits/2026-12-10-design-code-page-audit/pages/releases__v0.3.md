# Page audit: docs/releases/v0.3.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main; ledger base `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`)
Lifecycle: historical/release snapshot (v0.3.2 preview; not a true release)
Audit state: code-verified
Doc reader: Page Auditor (wave 2-1)
Code verifier: Page Auditor (wave 2-1)

This page is new since the ledger base. No ledger, source, or existing doc was edited.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **preview / release candidate. Not a true release.** ... published as a GitHub pre-release and must not be described as production-ready until the gate below is satisfied." (L3-L8) | status | current | GitHub release `v0.3.2`: `isPrerelease: true`, `isDraft: false`; `docs/releases/status.json`: `true_release: false` | verified | none |
| C02 | "`v0.3.2` ships the secret-free `ch setup` candidate generator and the Local Console setup form." (L5-L6) | content | current | `src/change_harness/setup.py:1-6,285-310`; Local Console setup form (#967); CHANGELOG 0.3.2; setup tests 13 OK, setup UI tests 34 OK | verified | none |
| C03 | "`v0.3.2` supersedes the published `v0.3.1` preview. The `v0.3.1` tag points at commit `4d7600ac`, whose `root/gates.lock` contains unresolved conflict markers and is not valid YAML." (L12-L15) | history | current | `git rev-parse v0.3.1^{}` -> `4d7600acaef78347e51577d2cd5090e7cb036693`; `git show v0.3.1:root/gates.lock` has `<<<<<<<`/`=======`/`>>>>>>>` at lines 35-50 | verified | Annotated tag object is `940060bc`; the tag points at commit `4d7600ac`. |
| C04 | "`v0.3.2` points at the corrected main tree, including the gates-lock repair (#965) and the reviewed setup-form security/accessibility fixes (#967)." (L17-L19) | history | current | `v0.3.2` tag -> `b00b2641`; `git merge-base --is-ancestor d0d8be6f b00b2641` (gates lock, #965) and `1a4d6c64` (#967) both true; `git show v0.3.2:root/gates.lock` has no conflict markers | verified | none |
| C05 | "It remains a preview and does not satisfy or lift the true-release gate." (L19) | status | current | `docs/releases/status.json`; release API | verified | none |
| C06 | True release requires PPTForge deployment without custom repository edits, using real root/reviewer/App materials, not candidate identities or fixture keys (L23-L26) | design/definition | target | `docs/operations/pilots/pptforge-true-release.md:9-12`; pilot status not live | verified | Definition only. |
| C07 | Install gate: "`ch version` from the released wheel/prerelease artifact reports `0.3.2`" -> pass (L30) | test | current | release run `49194776618` build job succeeded after installing the built wheel and running `ch version`; `pyproject.toml:7` and `src/change_harness/__init__.py` are `0.3.2` | verified | "Released wheel" is a GitHub release asset, not PyPI (PyPI returns 404; `publish-pypi` skipped). |
| C08 | Candidate generation gate: "`ch setup --plan ... --write` produces the R2 policy, profile, config, reviewer plan, caller, ruleset, and `SETUP.md` without secrets." -> pass (temporary clone) (L31) | test | current | `src/change_harness/setup.py:285-310` writes those files; setup tests pass; the exact temporary-clone transcript is not in the repo | verified | Capability verified; the historical "temporary clone" run is not independently reproducible. |
| C09 | Root gate -> "blocked: external ceremony" (L32) | status | current | root audit: historical root, no active signer, `c0.lock=false`, external anchor false | verified | none |
| C10 | Reviewers gate -> "blocked: external keys/runners" (L33) | status | current | root audit `solo/1-of-1`; no 2-of-3 registry/runners | verified | none |
| C11 | Apps gate -> "blocked: external App installation" (L34) | status | current | `root/apps.yaml` defines adjudicator/merger Apps but no PPTForge installation or live credentials | verified | none |
| C12 | Enforcement gate -> "blocked: caller/ruleset" (L35) | status | current | live main ruleset requires only `test`, `test-311`, `ledger-integrity`; `change-harness/verdict` absent; caller remains a template | verified | none |
| C13 | Protection evidence gate -> "blocked: live pilot" (L36) | status | current | no PPTForge deployment/protection snapshot | verified | none |
| C14 | "Until every row is pass, `docs/releases/status.json` keeps `true_release: false`. The release workflow reads that file and publishes new tags as pre-releases unless it is explicitly changed to `true`..." (L38-L42) | behavior | current | `docs/releases/status.json`; `.github/workflows/release.yml:561-580` | verified | none |
| C15 | Local validation: release CI build/preflight/image/SBOM/signing/native ZIP/deb/rpm/Helm/checksums/pre-release; setup tests; UI tests (130+); temporary PPTForge clone classification; no App/root/reviewer key/ruleset/live protection created (L46-L55) | test/history | current | release run jobs: build, native-linux, image, native-windows, native-evidence, publish-release all success; release assets present; 150 UI tests pass at HEAD; classifier probe returns source R2, tests R1, docs R0, workflow/root/unknown C0; no private key tracked | verified | Exact temporary clone and the negative "no external resource created" claim are not reproducible from the repo. |

## Findings

- The page's status and history are accurate. `v0.3.1` is an invalid tag artifact (conflict markers at `root/gates.lock:35-50`), `v0.3.2` points at `b00b2641` with the #965/#967 fixes, and the release is a GitHub pre-release with `true_release: false`.
- `C07`: the install gate says "released wheel/prerelease artifact", which is true for the GitHub release asset, but the package is not on PyPI. `pypi.org/pypi/change-harness/0.3.2/json` returns HTTP 404 and the release run's `publish-pypi`/`verify-pypi` jobs were skipped because `vars.PYPI_PUBLISH != 'true'`. Do not let this row be read as PyPI availability.
- `C08`: capability is verified (setup generator and tests), but the exact "temporary PPTForge clone" pass is a historical local run with no transcript in the repo. The gate status "pass (temporary clone)" is therefore evidence-limited.
- `C15`: release CI evidence is strong: the v0.3.2 release run succeeded across build, native, image, evidence, and publish jobs; assets include wheels, deb/rpm, Windows ZIP, Helm chart, SBOMs, and checksums. The "130+ UI tests" claim is supported by 150 passing UI tests at HEAD.
- `C15`: the negative claim that no GitHub App/root key/reviewer key/ruleset/live PPTForge protection was created is external-state dependent and cannot be proven from the repository; the release commit itself does not add such material.

## Proposed disposition

- `drift_type`: sync-drift (PyPI wording) with a historical evidence limitation.
- `design_disposition`: keep-current; qualify the install row.
- `repair_target`: doc (install row) and optionally implementation (PyPI publication).
- `owner_decision`: yes for the install path (PyPI vs GitHub release wheel) and for any true-release gate evidence; no code change is implied by the preview status itself.
- Next action: change "released wheel" to "GitHub release wheel asset" or enable PyPI publication; retain `true_release: false` until the PPTForge root/reviewer/App/ruleset/canary/rollback rows have linked evidence.

## Post-merge revalidation 2026-12-17

Basis: current main `5d98d0fd` in `/tmp/kilo/ch-wave3`; re-read
`docs/releases/v0.3.md`, `docs/releases/status.json`, `docs/status.md`,
`current-todo.md`, `.github/workflows/release.yml`, `root/trustees.yaml`, and
the root audit; checked tags `v0.3.2` -> `b00b2641` and `v0.3.1` -> `4d7600ac`;
queried PyPI JSON -> HTTP 404. No source/doc/ledger edits.

### Fixed claims

- No base contradiction is fixed; the page is unchanged since the audit base.
  C01-C06/C09-C14 remain verified: preview status and `true_release: false`
  (`status.json:1-9`); `v0.3.1` still has conflict markers in
  `root/gates.lock:35-50`; `v0.3.2` tag `b00b2641` has the repairs and a clean
  `gates.lock`; root/reviewer/App/enforcement/protection gates remain blocked
  (`docs/status.md:46`; `current-todo.md:65-88`); workflow reads `status.json`
  (`release.yml:561-570`).
- C08 capability remains verified with the historical evidence limitation (no
  temporary-clone transcript; setup tests now 15 OK); C15 release CI and
  negative external-state claims remain historical/external and not
  reproducible from the tree (130+ UI test claim still true; current tests
  exceed it).

### Remaining contradictions / limitations

- C07 install row (`releases/v0.3.md:30`) still says "released
  wheel/prerelease artifact" without explicitly naming the GitHub release asset
  rather than PyPI; PyPI returns HTTP 404 and `publish-pypi`/`verify-pypi`
  remain gated behind `vars.PYPI_PUBLISH == 'true'` (`release.yml:586-615`).
  This still matches the unresolved sync-drift in
  `pptforge-true-release.md:21`, which literally gives the PyPI command.
- C08 temporary-clone pass and C15 "no external resource created"/release CI
  run are historical/external claims with no committed transcript; keep the
  snapshot framing and note current code has moved past `v0.3.2` (setup/UI
  changes after the tag).

### Eligibility and owner decisions

- Move from `blocked-decision` to `design-judged`: **no** — remaining includes
  sync-drift install wording and the owner decision on PyPI vs release-wheel
  installation plus true-release gate evidence/authorization, not only
  target/deferred.
- Owner decisions: release owner chooses PyPI publication vs the GitHub release
  wheel and words C07/PPTForge row 1 consistently; root/App/repository/release
  owners supply true-release gate evidence before any reviewed
  `true_release: true` change.

### Close verdict

- `blocked-decision` (remains open): qualify the install row/choose install
  path; keep preview until gate evidence; not eligible for design-judged close.
