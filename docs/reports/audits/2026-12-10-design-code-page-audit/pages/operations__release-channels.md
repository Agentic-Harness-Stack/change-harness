# Structural audit: docs/operations/release-channels.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: governance (current release-channel and support-claim note)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: base page read with `git show 2420fd8:...`; working-tree HEAD
`bd0bf45` compared; tag existence and ADR statuses checked read-only.

Labeling: **stale at base, fixed at HEAD**. The page correctly labels ADR
0040 as current and ADR 0041-0044 as target/not live. But at the audit base the
release-freeze paragraph says no tag is authorized while the `v0.1.0.dev0` tag
already exists; the recorded-exception paragraph is a post-base fix (#784).

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Status: current governance note (2026-12-10). ADR 0040 remains the current v0.1 authority; ADR 0041-0044 are the target and are not live. Code and signed artifacts win over this page." (L3-5) | status/authority | current | ADR status registry: 0040 Accepted/current; 0041-0044 target. | verified | Correct current/target split. |
| C02 | "Release freeze: no tag, GitHub Release, PyPI publish, or production claim is authorized until PPTForge R3 is live and the Phase B canary/rollback gates pass." (base L7-10; HEAD L7-10) | governance/live-control | current | Tag `v0.1.0.dev0` exists; its tag object date is `2026-12-10T18:03:08+08:00` (10:03:08Z); the page reports publication at 10:05:51Z. At base the page records no exception. | **contradicted at base** | HEAD #784 adds a "Recorded exception" paragraph; at HEAD the label is accurate. |
| C03 | "Recorded exception: the v0.1.0.dev0 prerelease/tag was published on 2026-12-10T10:05:51Z before this freeze was recorded ... experimental preview; no R3 or production claim; PyPI was not published." (HEAD L12-15; absent at base) | status/exception | current | Tag exists; the 10:05:51Z time is a release-publication time (the tag object itself is 10:03:08Z); PyPI is not checked here. | verified (HEAD) | The exception resolves the base contradiction. |
| C04 | Owner direction: v0.1.0.dev0 may publish target service artifacts experimentally; a tag/artifact does not promote a target component to a supported production claim (L17-20). | status/policy | current | `docs/program-status.md` implementation/target-preview list; release assets exist. | verified | Experimental publication is not promotion. |
| C05 | Channel table: v0.1.0.dev0 bundle (five Python packages, native packages, control-plane image/Helm, signer assets); v0.1 core preview; native CLI; target service preview; target signer preview; publisher/merger packages not live-wired (L22-31). | status/scope | current | `docs/program-status.md:14-31` matches: target preview implemented, production claims absent, publisher/merger not live-wired. | verified | No production claim for target components. |
| C06 | Non-claims: no hosted multi-tenant control plane, multi-tenant Remote UI, or GitLab UI; no HA/Postgres/object-store/queue; no Managed HSM/KMS; no publisher/merger production behavior; no credentials/traffic before ADR 0043 §6.3 G1-G11 (L33-44). | non-claims | current | `docs/program-status.md` "still not implemented or claimed" list matches. | verified | Strong non-claims. |
| C07 | Release gates: manual `release.yml` dispatch is a non-publishing dry run; a tag is the only publishing path; target production needs ADR 0043 §9 and control-plane spec §6.3 evidence (L46-55). | process/authority | current | Page's governance rule; consistent with `program-status.md` and ADR 0043 target status. | verified as governance | Does not claim the gates have passed. |
| C08 | Related: ADR 0040, ADR 0041-0044, control-plane service spec, install/native packaging (L65-73). | dependency/reference | current | All four ADR links and both design/operation links resolve. | verified | No broken links. |

## Structural findings

- **Base inconsistency:** at `2420fd8`, the page says "no tag ... is authorized"
  without recording the already-published `v0.1.0.dev0` tag. The page is titled
  "current governance note", so this is a current-status contradiction, not a
  historical one. The post-base commit #784 (`c632d80`) adds the recorded
  exception and changes "no tag" to "no new tag".
- At HEAD `bd0bf45`, the exception paragraph makes the page internally
  consistent: the immutable tag is retained, the release is experimental, and
  further publication remains frozen.
- "PPTForge R3" is not an invented dependency: `docs/operations/README.md:63-66`
  documents the PPTForge pilot activation, sandbox, and first R3 PR as a real
  external gate. It is an external deployment dependency, not a repo status.
- No broken Markdown links; ADR 0041-0044 statuses match the target/not-live
  claim.

## Dependencies

- All linked ADRs and design/install pages exist.
- The `v0.1.0.dev0` tag exists; the page's 10:05:51Z is release-publication time,
  while the tag object itself is 10:03:08Z. That distinction is not stated but
  is not a status error once the exception is present.
- No broken links.

## Disposition

**update-label at base; keep-labeled at HEAD.** The audit base needs the
recorded-exception paragraph and "no new tag" wording; #784 already made that
change. If the audit is rebased to HEAD, keep the page as labeled.

---

## Current-main revalidation 2026-12-10T15:10Z

Scope: `origin/main` `91e32e7` in `/tmp/kilo/ch-audit-current`; current page includes #784 (recorded exception) and #807 (R2 consumer-policy wording). No source edit was made.

Evidence at `91e32e7`:

- `git for-each-ref refs/tags` shows `v0.1.0.dev0` (tagger time 2026-12-10T10:03:08Z) as the newest tag; earlier `v0.1.0-preview.6` and older tags remain.
- `gh release view v0.1.0.dev0` returns `publishedAt: 2026-12-10T10:05:51Z`, `isPrerelease: true`, `isDraft: false`, and the bundle assets (five wheels/sdists, native packages, control-plane image/Helm, signer assets), matching the page's exception and channel table.
- PyPI JSON endpoints for `change-harness`, `change-harness-control-plane`, `change-harness-signer`, `change-harness-publisher`, and `change-harness-merger` return HTTP 404 (2026-12-10T15:1xZ), consistent with "PyPI was not published" (this shows current absence, not historical proof).
- `.github/workflows/release.yml:1-10` still says a tag push is the only publishing path and a manual dispatch is a non-publishing dry run.
- All relative links in the page resolve.

| ID | Status at 91e32e7 | Evidence | Remaining gap |
|---|---|---|---|
| C01 | verified | ADR 0040 current; 0041-0044 target; page L3-L5 unchanged. | none |
| C02 | verified at current main | Page now says "no new tag" and records the exception; `v0.1.0.dev0` is the newest tag. | none |
| C03 | verified | Release `publishedAt` is exactly 2026-12-10T10:05:51Z and is a prerelease; tag object time is 10:03:08Z. | The page does not distinguish tag-object time from release-publication time; not a status error. |
| C04 | verified | Experimental owner direction and assets match the release; a tag does not promote target components. | none |
| C05 | verified | Release assets contain the five Python packages, Windows ZIP, deb/rpm, control-plane image/Helm, and signer assets described; `docs/program-status.md:30-38` still lists target previews/publisher-merger as not live-wired. | none |
| C06 | verified | Non-claims including the new "R2 Phase B deployment as R3 evidence" bullet (L46) match `docs/program-status.md:10-27`. | none |
| C07 | verified | `release.yml:1-10` tag-only/manual-dry-run rule unchanged; target production gates remain ADR 0043 §9/spec §6.3. | none |
| C08 | verified | All linked ADRs and install/control-plane pages exist; links resolve. | none |
| C09 (new: R2 freeze language) | verified (governance text) | Page L7-L13 says an R2 Phase B deployment is allowed as consumer policy but does not lift the freeze; this matches #807, `docs/operations/pilots/pptforge-pilot.md:4-16`, and `docs/program-status.md:10-27`. | Live R3 remains external; R2 is not an R3 claim. |
| C10 (new: changed runner/install facts) | verified | #799 added `templates/hosts/reviewers/workbuddy/README.md` and `workbuddy_bridge.py` as a template-only, findings-only reviewer runner (the runner still signs); both are pinned in `scripts/check_trust_policy.py` and `root/gates.lock`, and the validator passes. No install command, `scripts/install_ecs_runner.py`, or release workflow changed in this range. | None for release channels; WorkBuddy is not a release artifact. |

Remaining gaps: no material contradiction. Open precision/evidence limits: (1) tag-object vs release-publication time is unstated; (2) the PyPI non-publication claim is supported by current 404s, not a historical audit trail; (3) `docs/program-status.md` is stamped against an older `origin/main` (`2d54dc3`) but its release/status claims still match the current page.

## Repair applied 2026-12-11T02:44Z

revalidated; no material contradiction.
