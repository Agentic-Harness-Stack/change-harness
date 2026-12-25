# Private Gerrit protected CI template notes

Status: design template, not an active Jenkins/Zuul job. This directory is the
starting point for a protected external CI job on a private Gerrit. It does
not replace the Gerrit preflight, does not submit changes, and does not hold
credentials in the repository.

## Required job shape

1. Trigger from the trusted Gerrit patchset event or poll the exact change and
   patchset number; never trust a head-controlled ref name.
2. Fetch only the immutable patchset ref
   `refs/changes/{number % 100:02d}/{number}/{patchset}` and the protected
   target branch tip into a clean workspace.
3. Check out the trusted base tree for the test harness, profile,
   `change-harness.yaml`, dependency lockfiles, and test configuration; overlay
   those base-owned files onto the patchset head tree.
4. Install dependencies from base-owned metadata only. Do not install or build
   a head-controlled package configuration.
5. Run the trusted test command with no deployment credentials in the
   environment.
6. Emit signed evidence bound to repository, target branch, base SHA, head
   SHA, and observed tree SHA. The control plane accepts only verified
   evidence; a job-supplied `pass` string is not evidence.
7. Publish the verdict through the authenticated Gerrit API or the control
   plane boundary. The job must not use submit credentials.

## Example shell skeleton and Jenkins template

`base-ref.sh` is a skeleton showing the base/head overlay and command boundary.
It assumes the caller has already fetched the protected refs into a bare or
clean checkout and passes explicit SHAs; it is not a complete CI pipeline and
contains no authentication logic. `Jenkinsfile.example` shows a protected
Jenkins job that validates full SHAs, fetches the exact patchset/target refs,
asserts the fetched patchset commit equals `HEAD_SHA`, and invokes `base-ref.sh`.
It is still a template: a maintainer must copy/pin it into a protected Jenkins
instance and provide `CHANGE_HARNESS_TEST_COMMAND` plus a clean, credential-free
test-stage environment.

## Safety rules

- Keep the runner protected and eliminate fork/change access to it.
- Keep adjudicator and merger credentials in separate secrets; never pass
  either to the test phase.
- Re-run or invalidate the verdict when the patchset changes or the target
  branch advances. A revision-scoped `Verified` vote is not base-bound.
- Do not claim exact-tree landing in Phase A; see
  [ADR 0054](../../../docs/adr/0055-private-gerrit-event-authenticity-and-provenance.md).
