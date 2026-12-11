# Change Harness publisher

`change-harness-publisher` is the separate status-publication identity. It does
not decide admission and cannot merge. Before publishing anything it calls the
pinned core verifier (`change_harness.verification.publisher.verify_publisher_input`) over
the evidence bundle, merge permit, and gate-signature evidence supplied by the
control plane.

The publisher publishes `success` only when the verifier reports cryptographic
trust for the exact repository, base, head, result tree, and policy digest. A
missing signature, a missing trust anchor, an expired artifact, a stale host
head, or an unavailable audit sink produces `action_required`/`blocking`; it
never becomes success.

- `publisher.PublicationTarget` - exact host bindings for one change.
- `publisher.PublicationRequest` - bundle, permit, evidence, and delivery id.
- `publisher.Publisher` - verify, re-read host state, audit, publish, and
  record an idempotency result. The host and audit sinks are injected.
- `change-harness-publisher --check` - import/config sanity check.
- `change-harness-publisher --verify-request REQUEST.json` - run the real
  verifier over a request file and print the secret-free result.

The package has no merge, approval, queue, or repository-settings method. The
private key, root key, and reviewer keys never enter this process.

The control-plane intake can bind a stored row to this role with
`control_plane.publication_requests.PublisherWire` and
`PublicationCoordinator` (in the separate `change-harness-control-plane`
package). The adapter builds `PublicationRequest`/`PublicationTarget` from the
row and `PublicationArtifacts`, then calls `Publisher.publish`. The control
plane does not gain a merge path, and a published row is never merge authority.
The adapter imports `publisher` lazily, so the control-plane package does not
depend on this distribution at install time.

```sh
PYTHONPATH=src:services/publisher/src \
  python3 -m unittest tests.unit.services.test_service_publisher -v
```
