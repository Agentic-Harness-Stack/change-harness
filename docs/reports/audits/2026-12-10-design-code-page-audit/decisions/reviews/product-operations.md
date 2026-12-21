# Product/operations review — D5-D8

Status: independent reviewer opinion. Not an approval. Owner-only changes remain
owner decisions. Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`; current main:
`dd7ea5e3d7a1f0a8fa4ae17d8db1d29ce3d45c14`.

Reviewed: `decisions/decision-brief.md`, `decisions/owner-queue.md`,
`decisions/architecture-review.md`, `plans/valid-unimplemented-roadmap.md`,
`plans/sync-drift-implementation-fixes.md`, the D5-D8 page reports, and the
current status/operations docs. No source or design page was edited.

## Summary

| Group | Product/ops recommendation | Owner sign-off | Page impact (status) |
|---|---|---|---|
| D5 control plane / Remote UI / custody | **adopt** (quarantine; defer promotion) | **required** (service publication, custody, release scope) | final-control-plane-service (`valid-unimplemented`/implement-later), control-plane-remote-ui (`sync-drift`/fix-implementation), security README (`valid-unimplemented`/implement-later), ADR 0041/0043/0044 (`valid-unimplemented`/implement-later), service README (`valid-unimplemented`/defer), ADR 0038/0040 (`sync-drift`/update-doc) |
| D6 target design roadmap | **adopt** (17 implement-later / 8 defer / 4 redesign as a gated backlog, not an approval) | **required** (target direction, #672/root, custody) | 29 target pages, all `valid-unimplemented`; roadmap is also `redesign`; ADR 0005 and research pages `redesign` |
| D7 adopters and status truth | **adopt** (truth repair; owner classification still required) | **required** (adopter classification, authority default seat, public support claim) | program-status (`update-doc`), roadmap (`redesign`), status.md (`update-label`), ADR 0007 (`sync-drift`/update-doc), reviewer-onboarding (`sync-drift`/fix-implementation), r1-root-agent (`sync-drift`/fix-implementation), WorkBuddy/community and R1 seat pages |
| D8 policy calibration safety | **adopt** (fail-closed overwrite/output guards) + **redesign** (`--force` field preservation) | **required** (AR-18; policy/C0 ownership; consumer R2/R3 contract) | policy-calibration (`sync-drift`/fix-implementation), pptforge-pilot (`valid-unimplemented`/implement-later), ADR 0014 (`valid-unimplemented`/implement-later), consumer overlays and AR-18 |

Owner sign-off in every row is because these groups touch C0/root/ruleset,
custody, ADR status, public support claims, or consumer policy authority. This
review does not exercise any of those decisions.

## D5. Control plane, Remote UI, and custody

**Recommendation: adopt quarantine; defer promotion.** Keep the experimental
control plane out of release, gate, and production claims. Treat HSM/KMS,
tenancy, HA, and managed custody as target prerequisites, not as latent
properties of the shipped artifacts.

**Operational conditions**

1. No production credentials, consumer traffic, Remote UI traffic, or verdict
   publication before the ADR 0043/service-spec production gates G1-G11, the
   #672/live ruleset control, and the root ceremony have evidence; G12 and a
   real R3 change are additionally required before any R3/PPTForge claim. The
   release freeze and the `v0.1.0.dev0` experimental-only exception stay in
   force.
2. Remote UI: either make startup fail closed when the UI is enabled without a
   durable store, or document the in-memory fallback and its loss of durable
   OAuth/session revocation. The current report found the store is optional at
   startup while the page describes it as mandatory
   (`pages/operations__control-plane-remote-ui.md`, C08/C13/C15). `ch server
   --check` does not validate OAuth/tenant/store; the upgrade runbook must say
   so or the check must be extended.
3. Custody: a mounted PEM signer is self-hosted/private only. A public Managed
   App requires HSM/KMS custody, rotation/revocation, break-glass, audit, and
   per-installation isolation (ADR 0044; `deploy/signer/README.md`).
4. HA/tenancy: SQLite is single-writer; one instance per tenant; no HA, SLO,
   shared revocation, multi-tenant authorization, or GitLab UI. Keep these as
   explicit non-claims.
5. The experimental package/image may remain in the tree and in the prerelease
   as experimental, but artifact presence is not a support claim.

**Rollout and reversibility.** Quarantine is a release/claim control and is
reversible without code. Promotion is not easily reversible: once production
traffic, credentials, or consumer verdicts depend on the service, rollback
requires key rotation, session revocation, data restore, and consumer
notification. The service is optional and outside the gate import closure, so
quarantine carries no gate availability risk.

**Support cost.** Medium-high even in quarantine: the service is shipped as an
experimental artifact, so users can deploy it; support must cover the
single-tenant OAuth/TLS drill, SQLite backup/upgrade/rollback, and a security
boundary that is not yet production-reviewed. Promotion would add on-call,
multi-tenant isolation, HA, HSM/KMS operations, and a vendor trust review; that
cost is not funded or staffed by the current evidence.

**Owner sign-off.** Required: custody, production publication, release scope,
and any promotion are owner/C0 decisions.

**Affected pages/status.** `docs/design/control-plane/final-control-plane-service.md`
(`valid-unimplemented`/implement-later), `docs/operations/control-plane-remote-ui.md`
(`sync-drift`/fix-implementation), `docs/security/README.md`
(`valid-unimplemented`/implement-later), `docs/adr/0041-final-state-managed-control-plane.md`,
`docs/adr/0043-hosted-service-contract-and-security.md`,
`docs/adr/0044-managed-app-key-custody-and-merge-authority.md` (all
`valid-unimplemented`/implement-later), `docs/service/README.md`
(`valid-unimplemented`/defer), and the `sync-drift` control-plane boundary
updates in ADR 0038/0040. `docs/operations/control-plane-upgrade.md` is current
guidance with a `sync-drift` validation-scope repair.

**Strongest reason against adoption (quarantine-only).** Quarantine is mostly a
labeling control. It does not remove the shipped experimental surface or the
missing-store fail-open path; a user can still deploy a single-tenant service
with local custody and mistake the artifact for a supported product. If the
choice is read as promotion, the reason against is decisive: there is no
HSM/KMS custody, HA, tenancy, live publisher/merger, or #672 control.

## D6. Valid-unimplemented design roadmap

**Recommendation: adopt the triage portfolio as a gated backlog.** Accept the
17 implement-later / 8 defer / 4 redesign classification as planning advice, but
only fund an implement-later packet when it has a named owner, dependency, test,
rollback, and support budget. Do not read the classification as approval of the
targets or as a release promise.

**Operational conditions**

1. Implement-later is conditional on the shared prerequisites: repaired root
   pins, #672/live ruleset control, root ceremony, C0/quorum supply, and (for
   service items) HSM/KMS and the ADR 0043 security review. The priority order
   in the brief is sound: landing authority, R1 live admission, verifier
   provenance, provisioning, evidence collection, ADR 0045 observation.
2. Defer the 8 pages that lack an owner/design resolution: ADR 0008, 0033,
   0046, 0048, root manifest lifecycle, evidence collection, product README,
   service README. Deferral is not archive; keep the target labels but remove
   them from delivery claims.
3. Redesign the 4 conflicting pages before implementation: ADR 0005 (R1-first
   versus the owner-accepted R2/R3 consumer track), roadmap (two-track rewrite),
   competitor design adoption, and upstream adoption. The roadmap currently
   contradicts both its own header and live adopter state.
4. Every implement-later page needs an explicit "not implemented" evidence
   note and a dependency on the relevant AR/owner packet. Target pages must not
   become implicit support commitments or requirement documents for consumers.

**Rollout and reversibility.** This is a documentation/planning disposition; it
is reversible per packet. Implementation is staged behind experimental gates
and can be paused at packet boundaries. Deferral is fully reversible; redesign
changes public planning text and should be communicated as a plan reset, not as
a delivered capability.

**Support cost.** High. Seventeen implement-later packets span admission,
root, landing, provenance, provisioning, evidence, GitLab, gh-aw, and the
PPTForge pilot. Several are mutually dependent, so parallel staffing would
multiply review and support load. Current evidence shows no named owners or
funding for this portfolio; the main cost risk is that "implement-later"
becomes an unbounded promise.

**Owner sign-off.** Required for target acceptance, #672/root/ruleset changes,
custody, and any roadmap reset. Doc-only label repairs can proceed without
waiting, but must not pre-empt the owner's target decision.

**Affected pages/status.** All 29 target pages in
`plans/valid-unimplemented-roadmap.md`: implement-later (ADR 0001, 0002, 0014,
0041, 0042, 0043, 0044, 0045, 0047; c0-standing-grants; landing-authority;
r1-live-admission; verifier-provenance; provisioning-and-onboarding;
gh-aw-integration; gitlab-self-hosted; pptforge-pilot); defer (ADR 0008, 0033,
0046, 0048; root-manifest-lifecycle; evidence-collection; product README;
service README); redesign (ADR 0005; competitor-design-adoption;
upstream-adoption; roadmap). All are `valid-unimplemented` in the owner queue
except the roadmap, whose recommendation is redesign.

**Strongest reason against adoption.** The portfolio is too large and too
interdependent to adopt as a committed roadmap on current evidence. R1 live
admission, verifier provenance, landing authority, provisioning, and evidence
collection all depend on the same absent root/#672/quorum/HSM supplies. Calling
17 pages "implement-later" risks converting design intent into a support and
delivery obligation before an owner funds it; a stricter "defer until an
adopter demand and owner exist" rule is safer.

## D7. Adoption and status truth

**Recommendation: adopt truth repair, subject to owner classification.** Record
LegacyPilot as an active R0 enforce adopter, doc-harness as an active R1 shadow
deployment, and neither as L5. Treat WorkBuddy as a community/unsupported
example, not a default seat. Make status pages cite live rulesets and observed
evidence, not intent.

This recommendation is deliberately not an approval: adopter naming, public
support scope, and the authority default seat are owner decisions.

**Operational conditions**

1. Define "active adopter" before publishing it: enforce versus shadow, whether
   the verdict check is required, and whether a post-ruleset-change merge
   succeeded. Current evidence: LegacyPilot is enforce/R0 with a required
   `change-harness/verdict` and PR #307 passed, but PR #308 merged with a failing
   verdict immediately before the ruleset update and no post-update successful
   merge was observed. doc-harness is shadow/R1 and its ruleset requires only
   `CI gate`. Neither is L5; do not imply full adoption health.
2. WorkBuddy: remove `agent:workbuddy` from the default adversarial seat in
   `root/authority.yaml` and from the roadmap default-seat list, or change its
   write scope to advisory/none so it is consistent with `r1-ceremony.md`
   (a chat-only reviewer cannot hold a key or sign on demand, so an attestation
   seat is not truthful). Update the reviewer-onboarding recipe, R1 registry
   examples, and the Phase B reviewer-plan example to the same boundary. Fix the
   moved `examples/community/workbuddy` relative links; the docs-layout test is
   still failing on them.
3. Refresh status truth: `program-status.md` still says zeren/doc-harness are
   "not yet adopted" and retains a stale `2d54dc3`/review snapshot; `roadmap.md`
   calls them historical/parallel while its body still plans their cutover;
   `status.md` still says verdict and auto-merge are active. Correct the
   ADR 0043 §6.3 citation, the 58%/92% completion figures, and the stale review
   snapshot.
4. Do not name a consumer as supported without its consent and without a
   support boundary. Separate "observed deployment" from "supported adopter" in
   the status vocabulary.

**Rollout and reversibility.** Doc-only and reversible, except that public
adopter/support labels and an authority default-seat change have expectation
and C0 consequences. Reverting a public "supported adopter" claim after release
is reputationally costly even if technically easy. The authority-seat change
should be treated as a root/owner change with an audit record, not a docs edit.

**Support cost.** Low direct documentation cost; high expectation risk. Naming
LegacyPilot/doc-harness active creates support obligations that the current evidence
does not resource, especially for doc-harness (shadow-only, no required verdict)
and LegacyPilot (no post-update success observed). De-listing WorkBuddy reduces
ambiguous community support but breaks existing R1 examples and any adopter that
copied them.

**Owner sign-off.** Required: adopter classification, public support claim,
`root/authority.yaml` seat/default change (C0/root), and the roadmap reset.

**Affected pages/status.** `docs/program-status.md` (`update-doc`),
`docs/roadmap.md` (`redesign`), `docs/status.md` (`update-label`),
`docs/adr/0007-root-is-per-deployment.md` (`sync-drift`/update-doc),
`docs/design/admission/reviewer-onboarding.md`
(`sync-drift`/fix-implementation), `docs/operations/r1/r1-root-agent.md`
(`sync-drift`/fix-implementation), `docs/operations/r1/r1-ceremony.md` and
`docs/operations/root/root-registry.md` (WorkBuddy examples),
`examples/community/workbuddy/README.md` (links/status), and the roadmap and
PPTForge Phase B default-seat examples. `docs/design/hosts/host-adapters.md`
keeps its current/target labels and needs no product claim change.

**Strongest reason against adoption.** "Active adopter" overstates the evidence.
doc-harness is a shadow deployment with no required verdict, and LegacyPilot's only
post-ruleset-change observation is a merge with a failing verdict and no
observed post-update success. Publishing both as active adopters would create a
support and roadmap commitment that the live controls do not justify, and moving
WorkBuddy out of the default seat is a C0/root change, not a status cleanup.

## D8. Policy calibration safety and consumer impact

**Recommendation: adopt** fail-closed overwrite/output guards, and **redesign**
the `--force` field-preservation contract. Refuse destructive overwrite of the
universal or self policy, restrict `--out` to reviewable overlay paths, and stop
silently rebuilding a consumer overlay from a plan that cannot express its
fields. Preserve-and-merge needs an explicit design; a naive merge is not safe.

**Operational conditions**

1. `--out` guard: refuse `policies/universal.policy.json` and
   `policies/change-harness.policy.json` (and any protected policy path) unless
   an explicit owner/C0 path is used. This repo has three `*.policy.json`
   files, so a blanket "single policy file" assumption is not a safe guard.
2. `--force` guard: either refuse to overwrite an existing overlay whose fields
   the plan cannot express, or add a reviewed merge/append mode. Do not preserve
   fields silently: a stale `packages`/tier value can weaken the policy the
   reviewer believes they approved. The consumer evidence is concrete:
   `examples/adopters/doc-harness/doc-harness.policy.json` carries `packages`,
   `protected_paths`, `truth_paths`, `autonomy`, `r2/r1/r0` tiers,
   `source_paths`, `test_paths`, and `extends: default`; a rebuild from a
   calibrate plan would drop all of it and reparent to `universal`.
3. The calibrator hardcodes `extends: universal`; doc-harness-style overlays use
   `extends: default`. Any field-preservation design must also preserve or
   explicitly reject the base chain. PPTForge Phase B
   (`examples/pptforge/phase-b/consumer.policy.json`) is closer to expressible
   (risk ceiling, C0 list, demotions, overrides), but still needs an explicit
   regeneration check.
4. Add tests and docs for the guard, atomic-write failure/cleanup, default
   output, stdin, JSON error shape, and the refusal paths. Correct the safety
   boundary sentence: the plan is the only user-supplied input, not the only
   input file (the bundled universal floor and the `extends` chain are read).
5. Reconcile the consumer docs and the `ch policy calibrate` help text before
   enabling any guard; the current page says the write "refuses to replace an
   existing overlay without `--force`" but does not warn that `--force` rebuilds
   from the plan.

**Rollout and reversibility.** A CLI guard is a small, low-risk patch and can be
released independently of the gate. Fail-closed rejection is deliberately not
silently reversible, but it is reversible by a reviewed CLI change if it proves
too restrictive. Field-preservation is a behavior change with consumer migration
and needs a release note. Do not ship a guard that breaks `--write` for the
default path without first checking the bootstrap-generated overlay.

**Support cost.** Low direct runtime cost; moderate documentation and consumer
support cost. Consumers who relied on `--force` to regenerate an overlay will
need a migration path, and support must explain why a previously accepted
command now refuses. The alternative (silent field preservation) has a higher
long-term review cost because reviewers cannot tell which values came from the
plan.

**Owner sign-off.** Required: AR-18, policy path/C0 ownership, consumer R2/R3
policy contract, and any change to protected policy files. The guard is
implementation, but the policy-path rule is owner/security policy.

**Affected pages/status.** `docs/operations/policy-calibration.md`
(`sync-drift`/fix-implementation), `docs/operations/pilots/pptforge-pilot.md`
(`valid-unimplemented`/implement-later), ADR 0014
(`valid-unimplemented`/implement-later), the consumer overlays under
`examples/adopters/doc-harness/` and `examples/pptforge/phase-b/`, the focused
calibration tests, and the AR-18 packet.

**Strongest reason against adoption.** A strict `--force`/`--out` guard can
break legitimate consumer regeneration and multi-policy repositories, and the
obvious "preserve fields" repair is semantically unsafe: preserving fields the
plan did not review can carry forward a weaker `packages`/tier or C0 value, and
the hardcoded `extends: universal` means preserving fields still changes the
base for `extends: default` consumers. The safest adoption is therefore a
fail-closed refusal plus a new explicit authoring path, which is more than a
small CLI patch and needs consumer migration.

## Quorum note

D5-D8 all require owner sign-off; this review is one product/operations input,
not a quorum decision. The audit's page dispositions and the owner queue remain
the source of truth for affected pages/status.
