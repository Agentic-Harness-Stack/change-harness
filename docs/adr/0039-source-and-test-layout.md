# ADR 0039: Break the verification cycle before any package move

- Status: Accepted, 2026-12-11. Slice 0 is normative; the owner-authorized
  domain/test/service moves are the current experimental domain layout. The
  56-module/238-test map remains a non-normative candidate. No further moves
  without a new ADR.
- Amendment (2026-12-11): the 2026-12-09 "no directory moves" boundary is
  historical. The completed moves were owner-authorized and are now ratified as
  the current experimental layout; that ratification does not authorize
  additional moves. ADR 0001 remains the long-term target sketch.
- Implementation note (2026-12-09): the hosted `service-authority` job now
  installs `-e . -e "services/control-plane[server]"`, runs the service
  discovery/count guard and tests, and gates the required `test` check. The
  service tests moved to `services/control-plane/tests`; packaging and
  import-boundary tests stayed in `tests/`.
- Related: ADR 0001 (target sketch), ADR 0036 (minimal C0), ADR 0037
  (no-root bootstrap), ADR 0038 (control-plane boundary),
  `docs/design/architecture/source-layout.md`, `docs/design/architecture/directory-structure.md`.

## Context

ADR 0001 is a target sketch: a 13-line tree and five `src` layer names with no
module, test, or dependency map. The first detailed draft (56 modules, 238
tests, 56 scripts, 33 tools) was reviewed by five roles and rejected as scoped.

At the 2026-12-09 snapshot, the top-level import SCC was
`{ledger, policy, root_approval, verify}`. Slice 0 removed the cycle; the
`canonical.py` extraction and the SCC/import test now enforce the corrected
graph. `verify.py` imports
`root_establishment`, `root_sign`, `grants`, `establishment_records`,
`root_approval`, and `ledger`, so a package map that puts root approval in
`custody` and leaves verification importing it remains cyclic. Making root
approval or ledger checks injectable would weaken C0. Test and script moves are
also coupled to `parents[1]`/`parents[2]`, `data-files`/`_scripts_dir`, flat
package discovery, and a missing wheel/service CI. Every move is a pin/C0
change on a repo with no root key (ADR 0037) and #672 closed without the control.

## Decision

1. **Only Slice 0 is normative now.** It is a no-directory-move refactor:
   - add `canonical.py` and move `canonical_bytes`/`digest` out of `verify.py`;
   - make `policy`, `ledger`, and `root_approval` import canonical instead of
     `verify`;
   - keep root-approval evaluation and ledger single-use checks inside pinned
     verification; do not introduce an injectable approval result or permissive
     `LedgerPort`;
   - add a top-level import-SCC test that fails on any SCC > 1, plus the
     `policy/ledger/root_approval -> verify` forbidden edges;
   - add the test/package prerequisites: repo-root helper, layer `__init__.py`,
     discovered-count assertion, recursive packaging probe, wheel smoke, and a
     hosted service CI job. The `test_control_plane_*` service tests stayed in
     `tests/` until that job existed; see the implementation note for their
     current location.
2. **The package layout beyond Slice 0 is a candidate framework, not a
   normative 56-module map.** `docs/design/architecture/source-layout.md` records the
   candidate packages (`policy`, `evidence`, `root`, `verification`, `custody`,
   `hosts`, `review`, `cli`, `ui`) and the corrected DAG. Each domain needs its
   own accepted ADR before a move.
3. **Correct the DAG before moving.** Root-approval primitives, establishment
   records, grants, pin lines, and root custody belong in a lower `root/`
   package; `verification` may import `root`, never `custody`; `custody` may
   import `verification`/`root`; `hosts` and `review` may import lower
   packages; `ui` may import `review`/`policy`. `protection` is a read/derive
   snapshot in `hosts`; its refresh/apply action moves to `cli`. The service is
   outside the DAG and never imported by the gate.
4. **No source/scripts/tools/service moves before the gates:** Slice 0 merged
   with a green SCC test; a root key (or a scoped owner bootstrap per move) plus
   #672; #675 landed; and the domain ADR accepted. The first candidate wave is
   `evidence` (5 modules/8 tests), `review` (8/9), and `hosts` (8/18); stop
   there. `verification`/`custody`/`cli` need a verifier decomposition ADR.
   `scripts/`/`tools/` stay flat for v0.1; pin machinery, the four shipped flat
   scripts, and `data-files`/`_scripts_dir` paths do not move. The service stays
   separate and experimental.
5. **ADR 0001 remains the accepted long-term target sketch.** ADR 0039 does not
   replace its `src` decision by implication. Since the 2026-12-11
   ratification, the completed owner-authorized domain/test/service moves are
   the current experimental domain layout; no further directory moves are
   authorized without a new ADR. The current tree and contract are
   authoritative.
6. **Every move preserves C0/pin/install safety.** Update
   `GATE_SCRIPT_FILES`/`GATE_R2_ALLOWLIST`, `root/gates.lock`, policy globs,
   hardcoded verifier paths, and both non-delegable path barriers in the same
   PR; run policy parity, trust, layout/policy/repository/docs tests, docs
   integrity, encoding, and a non-editable wheel smoke.

## Consequences

- The real cycle is fixed before a package tree exists; the gate's approval and
  ledger checks remain in pinned verification.
- The 56-module/238-test map is a candidate catalog; each domain's move has its
  own review and acceptance.
- ADR 0001 stops being the only layout document without creating a competing
  normative target: at the 2026-12-09 decision ADR 0039 was Proposed and limited
  to Slice 0 + framework; it was accepted as the framework for the current
  experimental layout on 2026-12-11.
- The service remains an optional experimental package; the gate stays hermetic
  and offline.

## Alternatives considered

- **Adopt the detailed 56-module map now.** Rejected by the five-role review:
  the DAG remains cyclic, test/script paths break, and every move is C0.
- **Inject a root-approval result or `LedgerPort` to break the cycle.**
  Rejected: it makes mandatory checks caller-controlled and forgeable.
- **Do only documentation and no Slice 0.** Rejected: the cycle and
  test/package coupling remain, so any future move is unsafe.
- **Keep ADR 0001 as the only target.** Rejected for the same reason the user
  raised: it is too shallow to drive a refactor, but it should not be replaced
  by a then-Proposed ADR without an explicit amendment.

## Review status

Initially proposed after a five-role review (chief architect, security/governance,
delivery/ops, code/DX, red team); accepted by owner direction on 2026-12-11 as
the framework for the current experimental domain layout. The red team rejected the earlier detailed
draft; this ADR incorporates the corrections: no big-bang, no injectable
security, actual SCC, root layer, test/packaging prerequisites, and per-domain
gates.
