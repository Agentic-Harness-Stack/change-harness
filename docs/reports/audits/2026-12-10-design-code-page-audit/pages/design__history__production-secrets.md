# Structural audit: docs/design/history/production-secrets.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical (pre-R0 credential checklist)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; current ruleset/status pages compared; named public
artifacts checked for existence.

Labeling: **correct and explicit**. The banner (L3) says this is a historical
pre-R0 checklist, that R0 is not a live required check today, that the live
ruleset requires only `test`, `test-311`, and `ledger-integrity`, and that the
page is "not current enforcement."

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Historical pre-R0 checklist. R0 is not a live required check today; the live ruleset requires only test, test-311, and ledger-integrity. This page records the pre-R0 credential checklist, not current enforcement." (L3) | lifecycle/live-control | historical | `docs/program-status.md:7-10`; `docs/operations/r1/r1-readiness.md:42`; `docs/operations/gate/required-check-audit.md:62` all name the same required set. | verified | Banner is a model of the required label. |
| C02 | "R0 was planned as the first required check. It must not be enabled until the gate can use production credentials without exposing them to agents." (L5) | design/status | historical | Pre-R0 plan; current R0-only preview with no required R0 check. | verified as historical | No current enforcement claim. |
| C03 | Required repository secrets for `change-harness-bot`: App ID `5871655`, installation ID `184585264`, App private key, evidence key/password, permit key/password (L7-19). | secret checklist | historical | `root/apps.yaml` contains the same App/installation IDs; private values are not in the tree. | verified (identifiers) | The page states private keys/passphrases must never be printed/committed; no secret values are exposed. |
| C04 | Required public artifacts: `root/trusted-evidence.pub`, `root/trusted-permit.pub` and digests, root-signed policy, `root/gates.lock` updated with public-key digests (L21-26). | artifact checklist | historical | All three named files exist in `root/`. | verified | Historical checklist; current trust-policy/gates state may have evolved. |
| C05 | Required workflow: `pull_request` (merge_group post-v0.1), read permissions, pinned cosign with checksum, one App-owned verdict check, signed report before merge, dry-run first (L28-35). | control checklist | historical | The repository now also has a `merge_group` workflow (`docs/design/research/oss-integration-backlog.md:190`), so the "post-v0.1" timing is historical. | historical / partly overtaken | Banner prevents reading the checklist as the current workflow inventory. |
| C06 | "Original blocker (resolved): R0 changes the merge gate ... would either keep publishing action_required and block every PR, or tempt a fake success path." (L37-39) | risk/status | historical | Self-recorded resolution; consistent with the pre-R0 checklist framing. | historical | No current enforcement claim. |

## Structural findings

- This is the cleanest historical label in the batch: it explicitly separates
  the pre-R0 checklist from current enforcement and names the current required
  checks.
- Named public artifacts exist; named App identifiers match `root/apps.yaml`.
  No secret material is exposed.
- The "merge_group is post-v0.1" statement has since been overtaken by an
  actual merge-group workflow, but the page is versioned as a pre-R0 snapshot
  and does not present that timing as current.
- No broken links or missing page dependencies.

## Dependencies

- `root/trusted-evidence.pub`, `root/trusted-permit.pub`, and `root/gates.lock`
  exist.
- The current ruleset description is corroborated by `program-status.md`,
  `r1-readiness.md`, and the required-check audit.
- No Markdown links to break.

## Disposition

**keep-labeled.** The page is correctly historical and explicitly not current
enforcement. No label change is needed; the only stale detail is the historical
"merge_group post-v0.1" timing, which the banner already frames as a snapshot.
