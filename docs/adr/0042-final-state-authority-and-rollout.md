# ADR 0042: Final-state authority, target/current reconciliation, and rollout

- Status: Accepted (owner direction), **Target**, 2026-12-09; clarified by the
  2026-12-10 owner decision that separates product R3 capability from consumer
  policy and keeps the release freeze until PPTForge has a real R3 change live.
- Amends: ADR 0041 (final-state target), ADR 0040 (current v0.1 decisions),
  ADR 0038 (current experimental service), ADR 0037 (no-root exception).
- Related: ADR 0043 (hosted service), ADR 0044 (Managed App key custody), ADR 0045 (local-first evidence/landing target),
  #672, ADR 0036 (C0/pins).
- Implementation note (2026-12-09): the App-JWT/installation-token path is now
  split into `services/signer`; the control plane receives only short-lived
  installation tokens, and `services/publisher`/`services/merger` are separate
  verification/host interfaces.

## Context

The owner has chosen the final-state target: Managed GitHub, Remote UI, private
GitLab, user-owned reviewers, a hermetic gate, and a product that supports R3.
The 2026-12-09 plan set PPTForge's first live PR at R3. The 2026-12-10 owner
clarification keeps R3 as a product capability but allows a consumer such as
PPTForge to have no effective R3 path and deploy at R2. ADR 0041 records that
direction, but the corpus still contains three different authority statements:

- ADR 0040 (Accepted) says v0.1 is a no-root preview and the control plane is
  quarantined.
- ADR 0038 (Experimental) keeps the 18-file service skeleton in this repository.
- ADR 0041 (Accepted target) says the full control plane is a separate service
  package/runtime target in this repository and (as originally planned on
  2026-12-09) sets the first live PPTForge PR to final R3, while also saying it
  cannot enforce R3 until gates pass.

The review found four concrete blockers:

1. A GitHub App private key is **app-global**, not per-installation; ADR 0041's
   "installations and keys are per deployment" is not implementable for a
   project-owned App.
2. `services/control-plane` already signs App JWTs, mints installation tokens,
   has OAuth/session/CSRF code, and publishes; "implementation: none" is false.
3. The current `services/control-plane` is single-tenant and has no verified
   permit/evidence publisher; it cannot be the final multi-tenant service.
4. Deleting/extracting the 18 pinned service files is a C0 lock change, but
   there is no active root key and #672 is not applied.

## Decision

1. **One current authority and one target authority.**
   - **Current:** ADR 0040 is the current v0.1 authority until cutover; ADR 0038
     keeps the service experimental; ADR 0037 is a time-boxed exception.
   - **Target:** this ADR, ADR 0041, ADR 0043, and ADR 0044 are the final-state
     target. They are not evidence that the target is live.
   - At cutover, ADR 0040/0038/0037 become historical/superseded; no document
     may claim both current and target at once.
2. **Final authority layers.** The gate (verify/admission/permit/receipt/root)
   remains hermetic and offline and never imports the service package. The
   hosted control plane is an optional publisher/UX service package/runtime
   target in this product repository, built and released with the core as one
   version/release/SBOM/manifest/chart. Managed App identities are separate
   from the gate and never hold root/reviewer keys. #672 is a hard acceptance
   gate.
3. **Root.** The final state requires an active offline root (or external
   signer) per deployment. The root signs policy/grants/approvals locally; no
   managed root, no service-held root key, no OS-keychain-as-boundary. ADR 0010
   stays Withdrawn; 0028/0029/0031/0033/0034 stay deferred for v1; root loss is
   re-onboard, not auto-recovery; 0035 stays rejected.
4. **Rollout and consumer policy.** The final policy/profile is the target and
   the product supports R3. R0/R1/R2/R3 are risk classes, not rollout gates.
   The 2026-12-09 owner revision set PPTForge's first live PR at R3 and accepted
   the R3-first risk. The 2026-12-10 owner clarification separates product
   capability from consumer policy: PPTForge may truthfully have no effective
   R3 path and may deploy Phase B at an **R2** ceiling under its own
   root-signed policy (ADR 0014), using the Phase B kit; `ch policy calibrate`
   previews the consumer overlay plan before it is written. That deployment is
   not R3 evidence and cannot claim R3. "No shadow" means no advisory product
   phase; sandbox rehearsal still runs twice before the first live PR. Rollback/break-glass must be rehearsed before the
   first live PR at any ceiling. The release freeze is unchanged: no release
   until PPTForge has a real R3 change live and the canary/rollback evidence
   passes. A consumer that has a real R3 change runs it under the R3 policy; it
   does not lower the ceiling to avoid R3. Changing the product target away from
   R3 support is a new ADR, not an implementation choice.
5. **C0/pins.** Archiving or replacing the service skeleton is a pin-coupled C0
   change; it requires the root-backed path and must not silently extend the
   no-root exception.
6. **Truth rule.** A present-tense claim in an ADR/design doc must be backed by
   implementation or a signed gate artifact. "Planned", "target", and "current"
   must be labeled as such.

## Consequences

- The final-state design can be completed now, but production credentials,
  consumer traffic, Remote UI traffic, and a PPTForge live R3 change wait for
  the gates.
- The product supports R3; a consumer may deploy at R2 with no R3 path, but
  that is consumer policy and does not satisfy the PPTForge R3 release
  condition. R0/R1/R2/R3 remain risk classes, not rollout stages.
- ADR 0041 is no longer read as "already running"; it is the target.
- The v0.1 0040/0037/0038 remain current until cutover, then become historical.
- The corpus has a clear target/current split, and the C0 pin deadlock is
  explicit.
- The service package/runtime target stays in this repository; one product build
  keeps the gate and service contract versions aligned.

## Alternatives

- **Keep 0040 and 0041 both Accepted/current.** Rejected: two authorities.
- **Treat 0041 as already live.** Rejected: it contradicts the docs, #672, and
  the absence of a root key.
- **Split the service into its own Git repository.** Rejected by owner
  direction: it raises user install/build cost and causes gate-service version
  skew; the product is one repository and one build.
- **Delete the service skeleton now.** Rejected until a root exists and the C0
  lock can be updated; archive/quarantine is the safe interim.
- **R0-first canary.** Rejected by the 2026-12-09 owner revision. The
  2026-12-10 clarification does not revive R0-first: a consumer may deploy at
  its declared R2 ceiling, but the product target remains R3-capable and a real
  R3 change is still the release condition.
- **Remove R3 from the product.** Rejected by owner direction: the product
  supports R3; only the consumer's policy may have no R3 path.

## Review record

Five roles reviewed the final-state direction. This owner revision resolves the
current/target ambiguity and corrects the App-key and rollout claims. The
2026-12-10 owner clarification keeps R3 as a product capability while allowing
a truthful consumer R2 deployment; the release freeze remains until PPTForge
has a real R3 change live. The service package/runtime target and App custody
decisions are in ADR 0043/0044.
