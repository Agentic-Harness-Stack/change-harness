# Page audit: docs/operations/control-plane-publication-wire.md

Base: `74b3f6244283726798a613248e4259de9bccce66` (current main)
Lifecycle: current (experimental v0.2 slice)
Audit state: code-verified
Doc reader: page-first audit (this pass)
Code verifier: page-first audit (same pass; tests executed)

Verification basis: read the page, `services/control-plane/src/control_plane/publication_requests/`
(`__init__.py`, `coordinator.py`, `sqlite.py`), `services/control-plane/README.md`,
`docs/operations/release-channels.md`, and `services/control-plane/tests/test_control_plane_publication_wire.py`.
Ran `python3 -m unittest discover -s services/control-plane/tests -t services/control-plane/tests -p 'test_control_plane_publication_wire.py'`
→ 23 tests OK. Read-only inspection; no live host call.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: experimental v0.2 slice. It is testable and network-free until an injected role client is called. It is not a production publication or merge drill, has no HTTP trigger, and does not promote publisher/merger to supported production behavior." (L3-6) | status/scope | current | Page L3-6; `services/control-plane/src/control_plane/publication_requests/coordinator.py:22-26` says network-free until a role object is called; release channels labels publisher/merger "not claimable" (`docs/operations/release-channels.md:36`). | verified | Correct experimental label. |
| C02 | The row "carries identifiers and digests only: provider, repository, change, base/head/result tree, policy/evidence/permit digests, delivery id, and check name." (L10-13) | schema/data | current | `PublicationRequest` fields at `services/control-plane/src/control_plane/publication_requests/__init__.py:73-88`; `to_dict()` at `:152-169`; no source/diff/token/private-key fields. | verified | — |
| C03 | `PublicationCoordinator` loads a pending row, checks artifact digests against the row, calls the injected publisher, and records `published` only for a verified `success`; it does not merge/approve/permit/sign or hold a host/App key. (L18-20) | behavior/authority | current | `coordinator.py:358-470`; success requires `published` and `status == "success"` and a matching result binding (`:435-455`); failure marks the row `failed` (`:502-528`); class docstring `:1-20`. | verified | — |
| C04 | `PublisherWire` builds a `publisher.PublicationRequest` from the row and `PublicationArtifacts` and calls `publisher.Publisher.publish`; it does not decide admission, merge, or return host state. (L21-22) | behavior | current | `coordinator.py:150-247` (wire construction and call); `PublisherPort` protocol `:78-86`; no admission/merge method. | verified | — |
| C05 | `MergeCoordinator` checks the permit digest against the row, then calls the injected merger adapter; it does not treat a publication row, UI session, or check-run as merge authority. (L22, L51-65) | behavior/authority | current | `coordinator.py:531-620`; permit digest mismatch returns `permit_digest_mismatch` before the merger call; `MergeRun.to_dict()` always emits `control_plane_authorizes_merge: false` and `creates_check_run: false` (`:343-355`). | verified | — |
| C06 | `MergerWire` builds `merger.MergeRequest` from the row and permit and calls `merger.Merger.merge`; it does not publish a check/status or create a verdict. (L23) | behavior | current | `coordinator.py:195-253`; no check/status publication in the wire; test `test_merger_has_no_check_creation_surface` passes. | verified | — |
| C07 | Host clients, signature verifiers, permit verifiers, audit sinks, and clocks are injected; the control plane never constructs a host credential; adapters import role packages lazily. (L25-29) | architecture/security | current | `coordinator.py:61-69` (optional trust inputs), `:358-378` (injected store/publisher/clock), `:539-552` (injected store/merger/clock); `_role_type()` uses `importlib.import_module` (`:107-128`). | verified | — |
| C08 | Publication flow: intake row is idempotent per `(tenant_id, delivery_id)`, never authorizes a merge; worker loads gate-signed bundle/permit/evidence; coordinator checks permit/evidence digests; publisher verifies, re-reads host head, writes at most one status, records idempotency/audit. (L31-49) | process | current | `InMemoryPublicationRequestStore.submit()` reuses the same row for the same delivery and rejects a changed request (`__init__.py:191-212`); coordinator binding check `:412-426`; the publisher role itself owns host re-read/idempotency (tested through fake host). | verified | The row is only metadata; exact publisher host behavior is in the role package, not this module. |
| C09 | Merge flow: merger worker obtains the permit from its trusted boundary; `MergeCoordinator.merge` requires the permit's canonical digest to equal the row's `permit_digest`; the merger verifier must return a consumed, unexpired `PASS` permit bound to the exact repository/change/base/head/tree/policy; the merger re-reads host head before the write. (L51-59) | process/authority | current | `coordinator.py:554-620`; tests `test_consumed_pass_permit_merges_the_exact_change`, `test_unconsumed_permit_never_reaches_the_host`, `test_wrong_result_tree_never_merges`, `test_expired_permit_never_merges`, `test_stale_host_head_never_merges` (all pass). | verified | The permit verifier is injected; the page says so. |
| C10 | "Publication and merge are separate calls with separate injected identities. There is no combined `publish_and_merge`, no automatic merge after a successful status, and no API route that invokes the merger." (L63-65) | absence | current | No `publish_and_merge` symbol; no publication/merge route under `services/control-plane/src/control_plane/api/`; coordinators only call the injected role; `PublicationRun` always says `merge: not_performed` (`coordinator.py:295-300`). | verified | — |
| C11 | Fail-closed matrix: missing/cross-tenant row → `request_not_found`; non-pending → `request_not_pending`; digest mismatch → `artifact_binding_mismatch` / `permit_digest_mismatch`; host change → `host_state_changed`; role exception → row failed / `merger_failed`; control-plane success never authorizes merge. (L67-84) | behavior | current | `coordinator.py:386-470` (publication errors), `:562-620` (merge errors); tests cover unknown/cross-tenant, non-pending, permit/evidence mismatch, publisher exception, row update failure, unconsumed/expired/wrong-tree, and control-plane success (`test_control_plane_publication_wire.py`). | verified | `host_state_changed` is produced by the injected role/host, not the coordinator; the page attributes it to the flow. |
| C12 | "The intake store in this slice is still the in-memory `InMemoryPublicationRequestStore`. There is no SQLite publication queue or schema migration yet." (L88-90) | implementation limit | current | **Contradicted.** `SQLitePublicationRequestStore` exists in `services/control-plane/src/control_plane/publication_requests/sqlite.py:1-45` and is exported at `__init__.py:302-306`; `services/control-plane/README.md:215-219` documents it as an "independent, tenant-scoped, idempotent durable queue"; `tests/unit/services/test_control_plane_publication_sqlite.py` covers it. | contradicted | Page predates the durable queue (page last touched f594c6f; SQLite added d838114). `docs/operations/release-channels.md:36` also still says "no durable intake"; both docs are stale. |
| C13 | "There is no HTTP endpoint for publication or merge, and `create_app` does not import the role packages. A separate worker process must own each role." (L91-92) | absence/architecture | current | No publication/merge route in `control_plane/api/`; `api/app.py` imports read-only publication/UI providers, not `publisher`/`merger` role packages; search finds no `PublicationCoordinator`/`MergeCoordinator` use in the API. | verified | — |
| C14 | "No live host publication or merge drill has been run. Keep the publisher/merger release channel at 'not claimable' until one exists." (L99-100) | status | current | `docs/operations/release-channels.md:36` says "no HTTP trigger, durable intake, or live drill" and "Not claimable until a host publication/merge drill exists"; no live drill evidence found. | verified | The "no durable intake" half of that release-channel row is stale (see C12). |
| C15 | Test command and scenarios: the test uses real publisher/merger packages with fake hosts/verifiers/audits/fixed clocks, opens no socket, and covers unsigned, stale, wrong-tree, wrong-digest, unconsumed, expired, and control-plane-success cases. (L102-113) | test | current | `services/control-plane/tests/test_control_plane_publication_wire.py:1-5` (no socket), test names at `:282-598`; command ran 23 tests OK. | verified | — |

## Findings

- `C12` is the material contradiction. The page says there is no SQLite
  publication queue or schema migration, but the same package now exports
  `SQLitePublicationRequestStore` (a durable, tenant-scoped, idempotent queue)
  and documents it in `services/control-plane/README.md`. The page predates that
  change; `docs/operations/release-channels.md:36` repeats the stale "no durable
  intake" half. This is doc drift, not an implementation defect.
- The core authority claims are correct: publication and merge are separate
  calls; the row is metadata only; the coordinator never authorizes a merge;
  the merger's injected verifier decides; the no-API-route/no-combined-call
  claims hold. The 23-test suite passes.
- `C11` nuance: `host_state_changed` is emitted by the injected host/role, not
  by `PublicationCoordinator`; the coordinator's own failure names are
  `artifact_binding_mismatch`, `publisher_failed`, `result_binding_mismatch`,
  `row_update_failed`, `request_not_pending`, `request_not_found`,
  `permit_digest_mismatch`, `permit_missing`, `permit_invalid`, `merger_failed`.
  The matrix's outcome is still fail-closed.
- `C14` is accurate as a release-channel state, but the page and release-channel
  page disagree with the code on durable intake. Fix both docs together.
- No live host publication/merge drill exists; the page correctly does not
  claim production behavior.

## Proposed disposition

- `drift_type`: `sync-drift` for C12 (and the matching release-channels row);
  `none` for C01-C11 and C13-C15.
- `design_disposition`: `update-doc` — replace the in-memory-only limitation with
  "in-memory store remains for tests/skeleton; SQLite durable queue exists for
  publisher/merger workers; no HTTP trigger or live drill yet." Keep the
  experimental/not-claimable status.
- `repair_target`: doc.
- `owner_decision`: no for the doc correction; yes if publisher/merger is to be
  promoted beyond experimental (requires a live host drill and release-channel
  decision).
- Next action: correct L88-90 and `release-channels.md:36`; keep C14's
  "not claimable" until a real host drill exists.

## Repair applied 2026-12-13T03:15Z

Doc-only repair applied to C12: the page now states that the in-memory store
remains for tests/skeleton while `SQLitePublicationRequestStore` is the durable,
tenant-scoped, idempotent queue. The matching `release-channels.md:36` row was
outside this page-repair batch and still needs its own doc-only update.
No source, design, or ledger change.
