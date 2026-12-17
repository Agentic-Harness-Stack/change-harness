# Page audit: docs/adr/0049-upgrade-bootstrap-independent-of-the-gate.md

Base: `74b3f62`
Lifecycle: target (Proposed ADR; changes nothing in v0.1)
Audit state: design-judged
Doc reader: Kilo (coverage-2)
Code verifier: Kilo (coverage-2)
Evidence: full page read; ADR/status cross-checks at `74b3f62`; policy and
implementation searches on 2026-12-13.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: Proposed, **Target**, 2026-12-10. This ADR changes no v0.1 behaviour until the owner accepts it and the implementation ships." (L3-4) | status/authority | target | `docs/adr/README.md:79` lists 0049 as Proposed; `docs/adr/status.json:582` says the same and "Changes nothing in v0.1 until owner acceptance." | verified | Target label is correct. |
| C02 | Related ADRs 0007, 0013, 0028, 0031, 0033, 0034, 0037, 0040, 0041, 0043, 0045-0048. (L5-10) | dependency/reference | current | All named ADR files exist; their statuses are consistent with the cited roles (0033/0034 Deferred, implementation shipped; 0040 Accepted, partial; 0046 and 0049 Proposed, none). | verified | No invented dependency. |
| C03 | A consumer pins the workflows by commit; a pin edit changes `.github/workflows/**`, which is C0, and C0 requires the consumer's current root key. (L14-22) | classification/authority | current | `policies/default.policy.json:7-9` and `policies/change-harness.policy.json:8` classify `.github/workflows/**` as C0; `policies/README.md:70` states the C0 rule; ADR 0034 §4 records that a PR editing the pinned `uses:` line chooses the judging code. | verified | The problem statement rests on current policy. |
| C04 | The coupling makes a lost root or a broken gate deadlock an upgrade; rollback, release-key rotation, and re-onboarding have the same shape. (L22-29) | authority/behavior | target problem statement | `docs/operations/root/root-limitations.md:8-10` says a lost root requires re-onboarding and no establishment/pin-line record is audited in v0.1; ADR 0034:106-124 describes the pin/verification deadlock. | verified | `root-limitations` confirms the present deadlock; the new remedy is target. |
| C05 | ADR 0033/0034 recognised the pin deadlock, ADR 0040 quarantined the rescue/establishment path, and ADR 0046's versioned lifecycle assumes a valid root/checkpoint. (L31-37) | dependency/design history | current | ADR 0033:62 discusses the wrong-side-of-the-deadlock problem; ADR 0034:106-124 makes a pin move a principal action; ADR 0040 status lines and `root-limitations.md:4-10` quarantine establishment; ADR 0046:3 is Proposed/Target and assumes a valid root/checkpoint. | verified | Accurate account of prior ADRs. |
| C06 | "The product has no consumer data in its tree after the v0.1 quarantine; the fix must keep it that way." (L39-40) | status/scope | current | ADR 0035:3 says `establishments/` was removed and `root/apps.yaml` carries only the reference repo; `establishments/` is absent in the tree. | verified | No consumer name found. |
| C07 | Two authorities: root authority (root/policy/gate trust, C0, rotation/recovery) and deployment/upgrade authority (select product-audited release and move the pin), held by a consumer-stored deployment owner key. (L44-60) | authority | target | No `deployment owner key`, `release-manifest`, or `deployment-pin` implementation exists under `src/`, `tests/`, `spec/`, or `.github/` (searched 2026-12-13). | not-applicable | Correctly a target design; not implemented. |
| C08 | Product publishes a signed `change-harness/release-manifest/v0.1` with commit, workflow digest, minimum caller, version and expiry; the consumer stores the release public key/manifest; no consumer identities. (L62-84) | schema/protocol | target | No release-manifest schema or signer exists; only this ADR mentions the schema. | not-found | Target correctly not implemented. |
| C09 | The owner writes a signed `.change-harness/trust/pin-<from>-<to>.json` (`deployment-pin/v0.1`) with from/to, manifest digest, workflow digests, nonce, owner key id, reason and timestamp; it is single-use. (L86-110) | schema/protocol | target | No deployment-pin implementation or schema in `src/`, `spec/`, or tests. | not-found | Target correctly not implemented. |
| C10 | A product bootstrap verifier verifies the manifest, digests, pin record, nonce, diff, and target manifest/chains; emits fixed check `change-harness/bootstrap`; never issues a verdict or permit and is not a root authority. (L112-131) | command/control | target | No `change-harness/bootstrap` string outside this ADR; no bootstrap verifier code or test. | not-found | Target correctly not implemented. |
| C11 | The consumer ruleset requires `change-harness/bootstrap` for the pin-move shape; the owner enables it once at onboarding; later upgrades are owner-key actions. (L127-142) | live-control | target | The live `main protection` ruleset (id 27826412, queried 2026-12-13) requires only `test`, `test-311`, and `ledger-integrity`, with an `always` user bypass; no bootstrap check. | not-found | Target-only; live ruleset unchanged. |
| C12 | Flow: product releases manifest; owner writes record and opens pin-move PR; bootstrap verifier admits it; new harness resumes verdict/merge; a new record/manifest is required for another move. Direct edits, bypass, unmanifested commits, digest changes and record reuse are refused. (L133-145) | process/behavior | target | Design only; no implementation or acceptance tests. | not-applicable | Target flow; no source evidence. |
| C13 | Lost root after use: the owner key can move the pin to a harness supporting establishment/root lifecycle or re-onboard; root rotation still needs root authority; no automatic root recovery; a lost root no longer bricks upgrades. (L147-156) | authority/behavior | target | Current `root-limitations.md:4-10` says lost-root recovery is deferred and re-onboarding is required; no pin-move upgrade path is audited. | not-applicable | Design correctly separates upgrade from root recovery; current state remains re-onboarding. |
| C14 | Security analysis bounds the pin move to an audited manifest commit, exact workflow bytes, and a one-time owner record; root/policy/gate trust unchanged; residual risks are the two deployment trust roots and the product release key. (L158-172) | security/design | target | Design analysis; no implementation. | not-applicable | Owner must accept residual risk. |
| C15 | Implementation requires release manifest/key ceremony, bootstrap verifier/check, onboarding runbook, eight test classes, a migration path, and current-vs-target status; it does not grant root recovery. (L200-218) | implementation/acceptance | target | None of the named artifacts or tests exists; `docs/adr/status.json` still records no acceptance. | not-found | Owner acceptance and implementation are the open work. |

## Findings

- `C01`/`C02`: the ADR is correctly labeled Proposed/Target; every related ADR
  exists and its status matches the role the ADR gives it.
- `C03`-`C06`: the current problem statement is verified. `.github/workflows/**`
  is C0 in both shipped policies, and `root-limitations.md` confirms that a lost
  root currently requires re-onboarding. The tree carries no `establishments/`
  records and `root/apps.yaml` holds only the reference repo.
- `C07`-`C15`: no release manifest, deployment pin record, bootstrap verifier,
  fixed `change-harness/bootstrap` check, onboarding changes, or acceptance
  tests exist. This is the expected target state, not missing documentation.
- Design/implementation conflict: none in this ADR. The only conflict is the
  deliberate one the ADR proposes to remove: current C0 policy makes a pin move
  a root approval.
- Target claim correctly not implemented: the entire remedy (manifest, owner
  key, pin record, verifier/check, tests, migration). The ADR's own acceptance
  paragraph says this explicitly.
- Blocker: owner acceptance of the Proposed ADR and a product release-key
  ceremony; no source or live control can be audited until then.

## Dependencies

- All ADR and Markdown links resolve.
- Current C0 policy, root limitations, and the live ruleset are the only
  current-state dependencies; each is present and consistent with the premise.

## Proposed disposition

- `drift_type`: none
- `design_disposition`: evaluate-design
- `repair_target`: none
- `owner_decision`: yes
- Next action: owner accepts or rejects ADR 0049. If accepted, open an
  implementation plan for the manifest/key ceremony, bootstrap verifier,
  onboarding/runbook, fixed check, eight named test classes, migration, and the
  v0.1/ADR 0040/0046 wording change; do not treat the target check as live
  until those artifacts exist.

## Post-merge revalidation 2026-12-17

Target: `5d98d0fd4f0d5b743b99ffab51c8068ec54f6f98`. Page doc unchanged since base `74b3f62`.

### Fixed claims
- None in the page text. Dependency status refresh: ADR 0046 is now Accepted (design, implementation none) in `docs/adr/status.json` and `docs/adr/0046-root-lifecycle.md:3`; the report's C02/C05 "0046 and 0049 Proposed" evidence is stale, and the page's "ADR 0046 proposes" wording (`:32-33`) is mildly stale. ADR 0049 remains Proposed.

### Remaining contradictions
- No material target-design contradiction found. Target artifacts remain absent: grep over `src/`, `tests/`, `spec/`, `.github/`, `policies/`, and `scripts/` finds no `release-manifest`, `deployment-pin`, `change-harness/bootstrap`, or deployment-owner-key implementation, and no bootstrap check is live.
- All other related-ADR status dependencies hold (0033/0028 Deferred, 0040 Accepted, 0037 Accepted bootstrap).

### Eligibility (`blocked-decision` -> `design-judged`)
- Not eligible: Proposed ADR 0049 requires owner acceptance (and a release-key ceremony); this is owner approval, not target/deferred work.

### Owner decisions
- Still open: owner accepts or rejects ADR 0049; if accepted, release-manifest/key ceremony, bootstrap verifier and `change-harness/bootstrap` check, onboarding runbook, eight named test classes, migration path, and ADR 0040/0046 wording update.

### Evidence
- `docs/adr/status.json` rows 0046 (`Accepted`, implementation `none`) and 0049 (`Proposed`, implementation `none`).
- Repo-wide grep for the ADR 0049 artifacts returns no implementation; live ruleset/bootstrap check remains target per current docs.
