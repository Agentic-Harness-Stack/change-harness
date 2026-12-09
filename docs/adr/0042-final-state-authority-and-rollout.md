# ADR 0042: Final-state authority, target/current reconciliation, and rollout

- Status: Accepted (owner direction), **Target**, 2026-12-09.
- Amends: ADR 0041 (final-state target), ADR 0040 (current v0.1 decisions),
  ADR 0038 (current experimental service), ADR 0037 (no-root exception).
- Related: ADR 0043 (hosted service), ADR 0044 (Managed App key custody),
  #672, ADR 0036 (C0/pins).

## Context

The owner has chosen the final-state target: Managed GitHub, Remote UI, private
GitLab, user-owned reviewers, a hermetic gate, and PPTForge's first live PR
running the final policy. ADR 0041 records that direction, but the corpus still
contains three different authority statements:

- ADR 0040 (Accepted) says v0.1 is a no-root preview and the control plane is
  quarantined.
- ADR 0038 (Experimental) keeps the 18-file service skeleton in this repository.
- ADR 0041 (Accepted target) says the full control plane is a separate service
  and that PPTForge's first live PR is "already running" final R3, while also
  saying it cannot enforce R3 until gates pass.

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
   remains hermetic and offline. The hosted control plane is an optional
   publisher/UX service in a separate repository. Managed App identities are
   separate from the gate and never hold root/reviewer keys. #672 is a hard
   acceptance gate.
3. **Root.** The final state requires an active offline root (or external
   signer) per deployment. The root signs policy/grants/approvals locally; no
   managed root, no service-held root key, no OS-keychain-as-boundary. ADR 0010
   stays Withdrawn; 0028/0029/0031/0033/0034 stay deferred for v1; root loss is
   re-onboard, not auto-recovery; 0035 stays rejected.
4. **Rollout.** The final policy/profile is the target; **PPTForge's first live
   PR runs the final policy at R0**, then R1/R2/R3 canaries. R3 is not the first
   live risk class. "No shadow" means no advisory product phase; it does not
   mean skipping sandbox rehearsal or an R0 canary. A first live R3 requires an
   explicit, recorded risk acceptance.
5. **C0/pins.** Extracting/archiving the service skeleton is a pin-coupled C0
   change; it requires the root-backed path and must not silently extend the
   no-root exception.
6. **Truth rule.** A present-tense claim in an ADR/design doc must be backed by
   implementation or a signed gate artifact. "Planned", "target", and "current"
   must be labeled as such.

## Consequences

- The final-state design can be completed now, but production credentials,
  consumer traffic, Remote UI traffic, and PPTForge live R3 wait for the gates.
- ADR 0041 is no longer read as "already running"; it is the target.
- The v0.1 0040/0037/0038 remain current until cutover, then become historical.
- The corpus has a clear target/current split, and the C0 pin deadlock is
  explicit.

## Alternatives

- **Keep 0040 and 0041 both Accepted/current.** Rejected: two authorities.
- **Treat 0041 as already live.** Rejected: it contradicts the docs, #672, and
  the absence of a root key.
- **Delete the service skeleton now.** Rejected until a root exists and the C0
  lock can be updated; archive/quarantine is the safe interim.
- **First live R3.** Rejected as the default; R3 is the highest risk class, not
  the first production canary.

## Review record

Five roles reviewed the final-state direction. This ADR resolves the
current/target ambiguity, corrects the App-key and first-live-R3 claims, and
defines the gates. The separate service and App custody decisions are in ADR
0043/0044.
