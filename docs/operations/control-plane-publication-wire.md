# Control-plane publisher and merger wire

Status: experimental v0.2 slice. It is testable and network-free until an
injected role client is called. It is not a production publication or merge
drill, has no HTTP trigger, and does not promote publisher/merger to supported
production behavior.

## Purpose

The single-tenant publication intake stores a tenant-scoped
`control_plane.publication_requests.PublicationRequest` row. The row carries
identifiers and digests only: provider, repository, change, base/head/result
tree, policy/evidence/permit digests, delivery id, and check name.

`control_plane.publication_requests.coordinator` binds that row to the separate
role packages without collapsing their identities:

| Component | Does | Does not |
|---|---|---|
| `PublicationCoordinator` | Loads a pending row, checks the artifact digests against the row, calls the injected publisher adapter, and records `published` only for a verified `success` | Merge, approve, create a permit, sign, or hold a host/App key |
| `PublisherWire` | Builds `publisher.PublicationRequest` from the row and `PublicationArtifacts`; calls `publisher.Publisher.publish` | Decide admission, merge, or return current host state |
| `MergeCoordinator` | Checks the permit digest against the row, then calls the injected merger adapter | Treat a publication row, UI session, or check-run as merge authority |
| `MergerWire` | Builds `merger.MergeRequest` from the row and permit; calls `merger.Merger.merge` | Publish a check/status or create a verdict |

Publisher and merger host clients, signature verifiers, permit verifiers, audit
sinks, and clocks are injected into the role packages. The control plane never
constructs a host credential. The adapters import the role packages lazily, so
the control-plane package can be installed without them; a deployment that uses
the wire installs the corresponding role package explicitly.

## Required flow

Publication:

1. The intake stores a pending row. The row is idempotent per
   `(tenant_id, delivery_id)` and never authorizes a merge.
2. A publication worker loads the gate-signed bundle, permit, and gate-signature
   evidence from its trusted artifact boundary and wraps them in
   `PublicationArtifacts`.
3. `PublicationCoordinator.publish(tenant_id, delivery_id, artifacts)` checks
   the permit digest and evidence digest against the row before calling the
   publisher.
4. The publisher verifies the signed artifacts, re-reads the host head, writes
   at most one status, and records its own idempotency/audit result.
5. The coordinator marks the row `published` only when the publisher reports
   `published=true` with `status=success` and the publisher result still names
   the row's repository, base, head, result tree, policy digest, check name,
   permit digest, and evidence-bundle digest. Any other outcome marks the row
   `failed`.

Merge:

1. A merger worker obtains the permit from its trusted permit/ledger boundary.
   The control-plane row is only the request metadata.
2. `MergeCoordinator.merge(tenant_id, delivery_id, permit, now=...)` requires
   the permit's canonical digest to equal the row's `permit_digest`.
3. The separate merger verifier must return a consumed, unexpired `PASS` permit
   bound to the exact repository, change, base, head, result tree, and policy
   digest; the merger re-reads the host head immediately before the merge write.
4. The coordinator reports the merger's result. Its document always states
   `control_plane_authorizes_merge: false` and `creates_check_run: false`.

Publication and merge are separate calls with separate injected identities.
There is no combined `publish_and_merge`, no automatic merge after a successful
status, and no API route that invokes the merger.

## Fail-closed matrix

| Input | Publication | Merge |
|---|---|---|
| Row missing or cross-tenant | `request_not_found`; no publisher call | `request_not_found`; no merger call |
| Row already terminal | `request_not_pending`; no publisher call | Row state is not merge authority; the permit verifier still decides |
| Permit digest differs from row | `artifact_binding_mismatch`; no publisher call | `permit_digest_mismatch`; no merger call |
| Evidence digest differs from row | `artifact_binding_mismatch`; no publisher call | Not applicable |
| Missing/unsigned/expired gate artifact | Publisher returns `action_required`/`blocking`; row becomes `failed` | Verifier refuses; no merge |
| Wrong repository/base/head/result tree | Publisher refuses or the result binding fails; row becomes `failed` | `permit_binding_mismatch`; no merge |
| Host head changed before the write | `host_state_changed`; no status write | `host_state_changed`; no merge |
| Publisher/merger throws or is unavailable | Row becomes `failed`; no success claim | `merger_failed`; no success claim |
| Audit or idempotency sink unavailable | Publisher fails closed before success | Verifier/host failure paths stay closed |
| Control-plane or UI reports success | `authorizes_merge: false` | Not an input; only the consumed permit verifier can authorize |

A publisher `action_required` or `blocking` status may still be written to the
host. It never marks the intake row `published`. `published` means a verified,
successful publication, not merely that a non-success status was written.

## Operational limits

- The in-memory `InMemoryPublicationRequestStore` remains for tests and the
  skeleton. `SQLitePublicationRequestStore` provides a durable, tenant-scoped,
  idempotent publication queue for publisher/merger workers without changing
  the control-plane read-model schema.
- There is no HTTP endpoint for publication or merge, and `create_app` does not
  import the role packages. A separate worker process must own each role.
- The coordinator does not supervise retries. A retry after a lost store update
  is safe only because the role package keeps its own idempotency record.
- Artifact loading and permit consumption/ledger verification are injected, not
  implemented here. A fake verifier is not evidence of live permit semantics.
- The control-plane row carries no source, diff, raw webhook body, token, or
  private key. Do not add them to `PublicationArtifacts` or a role request.
- No live host publication or merge drill has been run. Keep the
  publisher/merger release channel at "not claimable" until one exists.

## Test

```sh
PYTHONPATH=src:services/control-plane/src:services/publisher/src:services/merger/src \
  python3 -m unittest discover -s services/control-plane/tests \
  -t services/control-plane/tests -p 'test_control_plane_publication_wire.py' -v
```

The test uses the real publisher and merger packages with fake hosts, fake
verifiers, fake audit sinks, and fixed clocks. It opens no socket, uses no App
id or secret, and covers unsigned, stale, wrong-tree, wrong-digest, unconsumed,
expired, and control-plane-success cases.
