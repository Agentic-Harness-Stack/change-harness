# Structural audit: docs/design/architecture/directory-structure.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical (migration-plan snapshot; not a layout contract)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; current tree inspected; linked layout pages and ADR
status cross-checked read-only.

Labeling: **correct and strong**. The banner (L3-7) says this is a historical
migration plan, not a current layout contract, does not authorize moves, and
that `repository-layout.md` plus the current tree are authoritative. It also
labels ADR 0039 as Proposed and the completed moves as owner-authorized
experimental changes, not an accepted normative target.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Historical migration plan, 2026-12-09. It is not a current layout contract and does not authorize further moves. The current tree and repository-layout.md are authoritative." (L3-7) | lifecycle/authority | historical | `docs/design/architecture/repository-layout.md:1-16`; `docs/adr/status.json` 0039 = Proposed/partial. | verified | Banner is explicit and prevents current-contract reading. |
| C02 | `src/change_harness` has domain packages for policy, evidence, root, verification, custody, hosts, review, cli with flat compatibility shims; `tests/` has unit, contract, e2e, workflows, package, and integration tiers; service tests live under `services/control-plane/tests` (L9-15). | architecture/path | current tree state | All eight domain directories and test tiers exist; flat modules act as shims/packages; service tests exist. | verified | Describes the tree, not enforcement authority. |
| C03 | `services/control-plane` is a separate experimental service target with signer/publisher/merger boundaries and a Remote UI target (L16-17). | status/target | target/experimental | `docs/program-status.md:14-31` says implemented target preview, not production; `docs/operations/release-channels.md:22-44` marks target service/signer experimental and publisher/merger not live-wired. | verified | Correctly experimental, not live. |
| C04 | `scripts/` and `tools/` are split by authority: operator/authority tools in `scripts/ops`, `tools/` is the read-only dev/evidence surface (L18-19). | authority/path | current | `tools/README.md:1-15` states read-only developer/evidence helpers; `scripts/ops/` exists. | verified | No authority drift claimed. |
| C05 | `establishments/` has been removed from the reference tree (L20). | path/state | current | `git ls-tree -r 2420fd8 establishments` is empty; no working-tree directory. | verified | Exposes the stale ADR 0035 status line, not a defect here. |
| C06 | Intentional exceptions: `root/*.example.*` stay in `root/`; `examples/root` is deferred; `report.py`, `admission_cli.py`, `resources.py` stay top-level (L21-24). | path/state | current | All named example files and top-level modules exist; `examples/root` is absent. | verified | Accurate current-tree exceptions. |
| C07 | The module-level candidate map is in `source-layout.md`; the current top-level contract is `repository-layout.md` (L26-28). | navigation/dependency | current | Both linked pages exist and label themselves Proposed/transitional and current-machine-checked respectively. | verified | No broken links. |
| C08 | "Keep this page as the historical rationale only; do not use its old counts, phase ordering, or 'no directory moves' statements as current instructions." (L30-35) | lifecycle/instruction | historical | Banner and final section agree. | verified | Correctly bounded historical use. |

## Structural findings

- The page's lifecycle banner is one of the clearest in the batch: it names the
  date, the superseding authority, the ADR status, and the limits on use.
- "Current state" is a tree description, not a claim of enforcement. The banner
  makes that distinction explicit.
- No broken links. The only cross-page inconsistency is in ADR 0035's status
  line, which still says `establishments/` exists; this page correctly records
  the removal. That is an ADR 0035 label defect, not a defect in this page.
- The historical title and final "Historical intent" section prevent the old
  no-move/phase-ordering guidance from being read as current.

## Dependencies

- `repository-layout.md`, `source-layout.md`, and ADR 0039 exist; ADR 0039 is
  Proposed/partial as stated.
- The referenced domain directories, test tiers, `services/control-plane`, and
  `scripts/ops`/`tools` split exist.
- No broken Markdown links.

## Disposition

**keep-labeled.** The page is explicitly historical, points to the current
authoritative layout, and does not present itself as a current contract. No
label change is needed.
