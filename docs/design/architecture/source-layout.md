# Source and test layout — Slice 0 and the domain framework

Status: **current experimental domain layout**, owner-ratified 2026-12-11.
ADR 0039 is Accepted/transitional with Slice 0 normative; the 56-module/238-test
map remains non-normative. Reviewed targets: ADR 0045-0048
(evidence/landing/root/provenance); see the design index. This page records the
current experimental layout and does not authorize further moves. No **further**
directory moves are authorized without a new ADR and the required C0/pin/install
evidence. Basis: a snapshot of main around `9cd160a` (238 tests, 18 service
files, 33 tools; current counts differ); the historical snapshot is not the
current count. The current tree and [repository-layout.md](repository-layout.md)
remain authoritative.

Implementation note (2026-12-09): the service-test move is complete because the
hosted `service-authority` job installs `-e . -e
services/control-plane[server]`, runs the service discovery/count guard, and
gates the required `test` check. The later owner-authorized domain/test/service
moves are the current experimental layout (ratified 2026-12-11); this note
records the original Slice 0 boundary, not a current prohibition.

Implementation note (2026-12-10): the local console package is now
`src/change_harness/local_ui/`; wheel/clean-install CI and release dry runs
exist, so this page's pre-move packaging claims are historical. Slice 0 itself
was a no-move change; later domain/test/service moves are the owner-ratified
current experimental layout.

The historical program-level plan is [directory-structure.md](directory-structure.md);
the control-plane boundary is [ADR 0038](../../adr/0038-control-plane-boundary.md).
ADR 0001 is a target sketch, not the detailed refactor plan.

## 0. What the expert review established

Five roles reviewed the first detailed draft and rejected it as scoped. The
draft mattered because it exposed the real blockers:

- The actual top-level import SCC is `{ledger, policy, root_approval, verify}`,
  not five independent pairwise cycles. `verify.py` also imports
  `root_establishment`, `root_sign`, `grants`, `establishment_records`,
  `root_approval`, and `ledger`, so `verification -> custody` would remain
  after only moving `root_approval`.
- Making root approval or ledger single-use checks injectable (an
  “approval result” or `LedgerPort`) would weaken C0. Those checks must stay in
  pinned verification.
- Test and script moves are coupled: ~180 tests compute `parents[1]`; source
  modules use `parents[2]`; `data-files`/`_scripts_dir` ship flat scripts;
  flat-path assumptions still exist in packaging tests; wheel/clean-install CI now exists, so packaging checks must follow the current test layout.
- Service tests and packaging tests were coupled to root discovery. The
  `test_control_plane_*` suite now lives in `services/control-plane/tests`;
  packaging, core import-boundary, and the core host-adapter tests stay flat.
- At the 2026-12-09 snapshot `GATE_SCRIPT_FILES` was ~165 entries; current main has a larger set. Every source/script/tool move is a pin
  and C0 change; no root key (ADR 0037) and #672 mean many owner-bootstrap
  changes. A 56-module + 238-test big-bang is not a v0.1 deliverable.
- ADR 0001 remains Accepted with five layers; ADR 0039 must not quietly create
  a second normative target.

The earlier 56-module/238-file map is therefore a **candidate catalog**, not a
move plan. The first executable slice is a no-move refactor that breaks the
real cycle and fixes the test/package prerequisites.

## 1. Current experimental package framework

This is the current experimental package framework, adopted domain by domain
after the gates in §4 and ratified by owner direction on 2026-12-11. It is not
an authorization for further file moves.

```text
src/change_harness/
  policy/       classification, identity, roles
  evidence/     pure packet models + canonical bytes/digest
  root/         root-approval primitives, establishment records, grants, pin lines
  verification/ verify, admission, attestation, signature, receipt, ledger,
                runtime, hidden tests/evidence, root-approval evaluator
  custody/      root approval upload/orchestration, root policy, registry
  hosts/        host contract, forge adapters, settings, consumer config, protection read model
  review/       reviewers, review policy, self-review, r3, merge queue
  cli/          ch commands, onboarding, adoption, audit/report
  local_ui/     existing local console/API package
  __init__.py   version / stable entrypoint only
```

Candidate module ownership (55 current modules + the new `canonical.py` +
root `__init__`):

| Package | Candidate modules |
| --- | --- |
| `policy` | `identity`, `policy`, `roles` |
| `evidence` | `artifact`, `dsse`, `intoto`, `junit`, `test_manifest`, `canonical` (new) |
| `root` | `root_sign`, `root_establishment`, `establishment_records`, `grants`, `pin`, `pin_lines`, `root_custody` |
| `verification` | `verify`, `verification`, `verify_profile`, `admission`, `attestation`, `signature`, `receipt`, `ledger`, `keyless`, `permit`, `runtime`, `hidden_tests`, `hidden_evidence`, `verification_report`, `root_approval`, `publisher`, `trust_policy` |
| `custody` | `root_approval_upload`, `root_policy`, `registry` |
| `hosts` | `host_contract`, `forge`, `github_forge`, `gitlab_forge`, `github_settings`, `gh_aw`, `consumer_config`, `protection` (read/derive) |
| `review` | `reviewers`, `reviewer_config`, `reviewer_onboarding`, `review_policy`, `self_review`, `r3`, `r3_seats`, `r3_provision`, `merge_queue` |
| `cli` | `cli`, `onboard`, `adoption`, `repo_root`, `audit`, `protection` (refresh) |
| `local_ui` | existing `local_ui/{__init__,api,server,workspace}.py` + assets |

Implementation note (2026-12-09): the `hosts`, `evidence`, `review`,
`policy`, `root`, `verification`, `custody`, and `cli` slices have landed as
packages. `policy` contains `identity`, `policy`, and `roles`; `root` contains
`root_sign`, `root_custody`, `root_establishment`, `establishment_records`,
`grants`, `pin`, and `pin_lines`; `verification` contains `verify`,
`verification`, `verify_profile`, `admission`, `attestation`, `signature`,
`receipt`, `ledger`, `keyless`, `permit`, `runtime`, `hidden_tests`,
`hidden_evidence`, `verification_report`, and `root_approval`; `custody`
contains `root_approval_upload`, `root_policy`, and `registry`; `hosts` also
contains the pure `forge`, `github_forge`, and `gitlab_forge` adapters; `cli`
contains `main`, `__main__`, and the command-support modules with the
historical `change_harness.cli:main` entry preserved by the package shim.

Implementation note (2026-12-10): the last flat modules are resolved.
`protection` is split by ownership: the snapshot format, storage path, and
read/derive state are canonical in `change_harness.hosts.protection` so
`review.r3` can read a snapshot without an edge into `cli`; the observation and
refresh half is canonical in `change_harness.cli.protection` because it calls
`cli.onboard` for the remote doctor check. The flat shim forwards to the `cli`
module, which re-exports the read surface.
`reviewer_onboarding` moved to `review`. `publisher` and `trust_policy` moved
to `verification` (hermetic publication verification; both remain pinned C0
both at the canonical path and at the flat shim). Three modules stay
top-level intentionally: `admission_cli` is the pinned gate entrypoint,
`report` is inside its pinned admission closure, and the pinned lowest-domain
`policy.policy` imports `resources`, so moving `resources` would make policy
import a higher domain's package initializer. Historical flat module paths
remain re-exporting compatibility shims. The table above remains the candidate
direction, not a claim that every row is complete.

Remaining flat-module decisions (evidence at this HEAD):

| Module | Evidence | Decision |
| --- | --- | --- |
| `admission_cli.py` | `.github/workflows/verdict.yml` invokes `python3 -m change_harness.admission_cli`; `GATE_SCRIPT_FILES`; admission-closure root | top-level trusted entrypoint |
| `report.py` | imported by `admission_cli`; `GATE_SCRIPT_FILES`; `tests/contract/pins/test_gate_import_closure.py` asserts the flat path is in the closure | top-level admission-closure module |
| `resources.py` | imported by the pinned lowest-domain `policy/policy.py` and by `cli`, `custody`, `local_ui`, and `hosts/protection`; `GATE_SCRIPT_FILES` | top-level shared runtime path resolver |
| `protection.py` | `review/r3.py` needs the read model; `refresh` calls `cli.onboard`; `tests/unit/admission/test_protection.py` covers the read/derive/storage half; the refresh path is not directly exercised by this test | split: `hosts/protection.py` read/derive, `cli/protection.py` refresh |
| `publisher.py` | used by `services/publisher`; imports only `evidence`, `trust_policy`, and `verification.verify`; outside the admission closure | moved to `verification/publisher.py` |
| `trust_policy.py` | root-signed publisher policy boundary; imports only `evidence` and lazy `root` primitives; outside the admission closure | moved to `verification/trust_policy.py` |
| `reviewer_onboarding.py` | reviewer-seat wizard; imports `review.reviewer_config` and the shared `resources` resolver; `GATE_SCRIPT_FILES` | moved to `review/reviewer_onboarding.py` |

Dependency direction (a package may import only packages to its left):

```text
policy / evidence
      ↓
    root
      ↓
 verification
      ↓
   custody
      ↓
    hosts
      ↓
   review
      ↓
    cli
      ↓
     ui
```

`hosts` and `review` may import all lower packages. `ui` may import `review`
and `policy` as well as its lower packages; the earlier contract that forbade
UI's `r3`/policy imports was wrong. `services/control-plane` is outside this
diagram and is never imported by the gate.

Cycle rules that must hold:

- `verification` may import `root`, never `custody`; root-approval **evaluation**
  and ledger single-use checks stay in `verification`.
- `custody` may import `verification`/`root`; `registry` verification stays in
  custody, but its attestation primitive is in verification.
- `root` is lower than `verification`; `root_sign`, `root_custody`,
  `root_establishment`, `establishment_records`, `grants`, and pin lines live
  there. Do not move the 1,965-line `root_establishment` wholesale again
  without tests.
- `protection` in `hosts` is a read/derive snapshot; any `refresh`/apply action
  moves to `cli`, so `hosts` never imports `cli`.
- `hidden_tests`/`hidden_evidence`/`verification_report` live in
  `verification`, keeping `evidence` pure and avoiding `verification ↔ evidence`.
- No package may import `services/control-plane`, FastAPI, or a forge SDK from
  the gate/admission path.

## 2. Slice 0 — the only normative work

Slice 0 is a **no-directory-move** refactor; it changes code and tests, but no
package tree. It is the prerequisite for any candidate move.

### 2a. Break the real SCC

- Add `src/change_harness/canonical.py` with `canonical_bytes`/`digest` moved
  out of `verify.py`. Update `policy.py`, `ledger.py`, and `root_approval.py` to
  import it instead of `verify`. `policy` must not import `verify`.
- Keep root-approval evaluation and ledger single-use checks inside pinned
  `verify`/`verification`; do not introduce an injectable “approval result” or
  permissive `LedgerPort`.
- Add an import-graph test: compute top-level module SCCs; fail on any SCC > 1;
  fail if `policy -> verify`, `ledger -> verify`, or `root_approval -> verify`
  remains. This is the Slice 0 acceptance criterion.
- Run the full suite and trust/policy/layout checks; regenerate
  `root/gates.lock` for the moved digest helpers and pinned modules. This is a
  C0 change by composition; ADR 0037 owner bootstrap, #672 closed without applying the control.

### 2b. Test/package prerequisites

- Add one repo-root helper and replace the `parents[1]`/`parents[2]`
  assumptions; add `tests/__init__.py`-style layer support only when tests
  move. Fix `tests/package/test_packaging.py` so it discovers `_load_script` callers
  recursively, not only flat modules.
- Add a hosted wheel smoke: build, clean venv install, run outside the checkout
  with no `PYTHONPATH`: `ch --version`, `ch onboard --apply`, policy/schema
  data, and flat script lookup.
- The hosted `service-authority` job now installs `-e . -e
  services/control-plane[server]`, runs the service discovery/count guard and
  the service tests, and is a prerequisite of the required `test` check. The
  service tests therefore live in `services/control-plane/tests`.
- Add a discovered-test-count assertion and a skip ceiling; the root manifest
  and the service manifest are separate static floors. Do not make a
  dynamically rebuilt manifest the oracle.

Slice 0 itself made no `evidence/`, `root/`, or other directory moves and no
`scripts/`/`tools/` split. Later owner-authored/merged PRs landed those moves
and the service test move; ADR 0039 was accepted for that experimental layout
on 2026-12-11. The current tree is authoritative; this page authorizes no
further moves.

## 3. Tests

The package ownership groups are:

- `tests/contract` — layout, docs, schemas, policy parity, packaging, tooling,
  encoding, test-manifest/coverage guards;
- `tests/workflows` — CI, merge-group, Node gate, scorecard, supply chain,
  pin/gate-digest, workflow security;
- `tests/e2e` — end-to-end admission, R1 ceremony, R3 integration, consumer
  smoke, base-ref sandbox;
- `tests/integration` — root/establishment/permit/verification/trusted
  evidence; split by domain only after Slice 0 path helpers;
- `tests/unit/{policy,root,verification,custody,hosts,review,cli,ui}` — the
  candidate map;
- `tests/support` — `helpers.py` and future script/path helpers;
- `services/control-plane/tests` — service suite, run by the hosted
  `service-authority` job; it has its own discovery/count manifest.

The service tests are in `services/control-plane/tests`; packaging,
import-boundary, and the core host-adapter tests remain in `tests/`. The full
per-file map is deferred to each domain's ADR; a 238-row map in this document
would be a candidate, not an authorization.

## 4. Gates and per-domain adoption

Historical gate sequence (the moves have since landed as owner-authorized/experimental changes):

1. Slice 0 is merged; the SCC/import graph test is green.
2. A root key exists (or the owner records a scoped bootstrap for each move),
   #672 is addressed, and #675 has landed.
3. The domain's own ADR/spec is accepted with its exact imports, public API,
   pins, tests, and rollback.

First wave after the gates (lowest coupling): `evidence` (5 modules/8 tests),
`review` (8/9), `hosts` (8/18). Stop there; do not automatically continue to
`verification`/`custody`/`cli`.

Second wave: `root`/`verification`/`custody` only after a verifier/root
decomposition ADR. `cli`/`ui` last.

`scripts/` and `tools/` stay otherwise flat for v0.1. The authority split has
landed: write/sign/merge/release/activation tools moved from `tools/` to
`scripts/ops/` and are pinned, while `tools/` keeps only read-only dev/evidence
helpers. Pin machinery (`check_trust_policy`, `live_pins`, `gate_digest`), the
four shipped flat scripts, and `data-files`/`_scripts_dir` paths do not move
until a pinned, path-agnostic bootstrap exists. The service remains experimental and separate;
it moves only with a required CI/Docker job.

## 5. ADR 0001 relationship

ADR 0001 remains the accepted long-term target sketch. ADR 0039 does not
replace its `src` decision by implication: it records Slice 0 and the per-domain
framework, and was accepted for the current experimental layout on 2026-12-11.
The current boundary is:

- no further directory moves are authorized; completed moves are owner-ratified experimental layout;
- the current contract and tree are authoritative;
- ADR 0001's five-layer names are not a move plan;
- the package table above records the current experimental layout, not a commitment to a future target.

## 6. Acceptance

Slice 0:

- `canonical.py` exists; `policy`/`ledger`/`root_approval` no longer import
  `verify`; the top-level SCC test is green.
- Root-approval/ledger checks remain inside pinned verification; no injectable
  bypass.
- Repo-root helper + wheel smoke + discovered-count assertions + service CI are
  in place; the required `test` check fails when `service-authority` fails, so
  the moved service tests remain covered.
- Slice 0 was a no-move change; later domain moves are owner-authorized/experimental; `GATE_SCRIPT_FILES`/lock changes only for the pinned
  files touched; ADR 0037 bootstrap recorded; #672/#675 status reported.

Per-domain (later):

- The domain's ADR, import rules, public API, pin/allowlist, test map, and
  rollback are accepted before the move.
- The gate does not import the service/FastAPI/forge SDK; package and module
  graphs are acyclic.
- A non-editable wheel smoke and discovered-count check pass after the move.

## 7. Risks

| Risk | Mitigation |
| --- | --- |
| SCC break changes verification behavior | Move only canonical helpers; keep approval/ledger checks; snapshot tests; full suite/trust checks. |
| Treating this as a 56-module plan | Slice 0 is normative only; candidate map is per-domain. |
| Pin/C0 churn with no root | One slice; owner bootstrap record; the scripts/tools split landed separately; #672. |
| Test discovery silently skips | `__init__`, repo-root helper, count assertion, service CI. |
| Installed CLI breaks | Wheel smoke; keep flat scripts/data-files. |
| Two competing targets | ADR 0039 is accepted for the current experimental layout; completed moves are owner-ratified/experimental, not a new normative move authorization. |
| Service creep into gate | Import-boundary test; service stays experimental. |

The earlier 683-line candidate map was a review artifact; it is not part of
this proposal and is not normative.
