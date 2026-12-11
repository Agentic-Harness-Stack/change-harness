# Change Harness merger

`change-harness-merger` is the only service identity allowed to merge. It has
no check-run permission and cannot create or update a verdict. Before merging
it requires a consumed permit that is bound to the exact repository, base,
head, result tree, and policy digest, and it re-reads the host head immediately
before the write.

- `merger.MergeTarget` - exact host bindings for one change.
- `merger.MergeRequest` - target plus the permit view.
- `merger.PermitState` - the verifier's result: consumed flag, exact bindings,
  verdict, policy digest, and expiry.
- `merger.Merger` - verify, require consumption and `PASS`, re-read the host
  head, audit, and merge with the expected head SHA. The host is injected.
- `change-harness-merger --check` - package sanity check.
- `change-harness-merger --verify-state STATE.json` - validate a permit-state
  document without merging.

The merger never creates a check, edits a ruleset, force-pushes, or bypasses a
required check. Root, reviewer, and App private keys never enter this process;
the host client receives only a short-lived installation token from the signer
boundary.

The control-plane intake can bind a stored row to this role with
`control_plane.publication_requests.MergerWire` and `MergeCoordinator` (in the
separate `change-harness-control-plane` package). `MergeCoordinator` requires
the permit digest to match the row, then calls `Merger.merge`; the row state and
any earlier publication success are not merge authority. The adapter imports
`merger` lazily, so the control-plane package does not depend on this
distribution at install time.

```sh
PYTHONPATH=src:services/merger/src \
  python3 -m unittest tests.unit.services.test_service_merger -v
```
