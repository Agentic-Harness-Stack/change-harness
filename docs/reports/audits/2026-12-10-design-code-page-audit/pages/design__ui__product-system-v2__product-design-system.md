# Page audit: docs/design/ui/product-system-v2/product-design-system.md

Base: `74b3f62` (current-main coverage; page `base_sha`)
Lifecycle: target (UI v2 product system; page relies on parent README)
Audit state: design-judged
Doc reader: Kilo (current-main coverage)
Code verifier: Kilo (current-main coverage)
Evidence: full page read; v2 prototype tokens/geometry; current local and Remote
CSS; accessibility/design-system target pages; contrast calculation; `74b3f62`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | Page has no lifecycle/status line; the parent README says "Status: target design (2026-12-11). Not live." (Page L1-L5; `README.md:3-5`) | status | target | The page begins with the design direction and no status header. | not-found | Target label is only transitive; add a local status line. |
| C02 | Direction: enterprise calm, light-first, neutral surfaces, controlled green accent, formal typography, low-noise status expression; dark mode uses the same semantic tokens. (L3-L7) | visual direction | target | The v2 prototype and current local/Remote CSS use the same calm light-first palette and semantic roles (`prototype/styles.css:1-25`; `local_ui/assets/styles.css:1-30`; `remote_ui/assets.py:27-55`). | verified (target direction) | Reflected in the prototype and shells. |
| C03 | Color tokens: `--bg #f5f7f4`, `--surface #ffffff`, `--surface-2 #f8faf8`, `--surface-3 #eef2ee`, `--faint #7b877f`, `--muted #65716a`, `--accent #0b7a52`, status colors. (L9-L28) | color tokens | target | Prototype uses `--bg #f5f7f4`, `--muted #65716a`, but `--faint #667069` (`prototype/styles.css:3,10-11`); Remote uses `--bg #f5f7f4`, `--faint #667069` (`remote_ui/assets.py:28,35-36`); local uses `--bg #f7f8f5`, `--faint #6b746e` (`local_ui/assets/styles.css:3,10-11`). | contradicted (faint) | The documented `--faint` is not the value used by the prototype or either shell. |
| C04 | "Status must be expressed by icon/text + color, never color alone. The current `faint` on `bg`/`surface` stays >=4.5:1 for small text." (L30-L31) | accessibility/contrast | current/target | Calculated contrast for the documented `#7b877f`: 3.47:1 on `#f5f7f4` and 3.74:1 on `#ffffff`; it fails 4.5:1. `docs/design/ui/accessibility.md:25-26,89` and `docs/design/ui/design-system.md:78,88,116-122` require `#6b746e` (4.62:1), which the local shell uses. | contradicted | Mathematical contradiction; fix the token table, not the accessibility rule. |
| C05 | Status is never color-only; each pill has a text label. (L30) | accessibility | target | Current local `statusPill`/`badge` always renders a label; Remote `status_pill` also includes text (`remote_ui/assets.py:1000-1008`). | verified | Implemented in both current shells. |
| C06 | Typography: Inter + PingFang SC/Noto Sans CJK SC; display 30-40, page title 30, section 18, card title 15, body 14, small 12, metadata 10.5-11.5; weights 650-760/400-600; tabular figures; line height 1.45-1.6; max body ~68ch. (L36-L44) | typography | target | Current local/Remote CSS use Inter/PingFang/Noto and 14px body with 1.55 line height (`local_ui/assets/styles.css:31-35`; `remote_ui/assets.py:54-55`); exact display/weight scale is target, not all encoded. | verified (partial) | Font stack and body rhythm match; the full scale is target. |
| C07 | Spacing/geometry: 4/8px base, gaps 8/12/16/20/24/28; radius 10/14/999; shadows `0 8px 22px` and `0 18px 44px`; focus ring 2px accent + 2px offset. (L46-L52) | geometry | target | Current local CSS has 10/14 radii, 999 pills, and the same two shadows (`local_ui/assets/styles.css:25-28,315,698`); focus-visible ring is defined. | verified | Implemented. |
| C08 | Components: button primary/secondary/ghost/danger/icon/small, heights 34/28; status pill; card/panel; stepper; reviewer seat/add-seat; evidence row; table; drawer; modal; command block; empty/loading/error; capability-gated nav. (L54-L69) | components | target | Current CSS has `.btn` height 34 and `.btn-small` 28 (`local_ui/assets/styles.css:1740-1746,1820-1823`), plus the listed component classes. Capability-gated nav is not implemented (see IA C07). | verified (partial) | Most component shapes exist; capability-gated nav is target-only. |
| C09 | "Reviewer seat / add-seat tile: minimum three seats; dashed add-seat tile for extension; each seat shows owner, key presence, test status, handoff." (L61) | seat/count | target | D40 decides R1 one seat, R2 two, R3 role-based, and rejects a universal three-seat rule (`design-decision-register.md:56`); role contract R1 is one seat (`role-contract.md:28`). Current reviewer plan requires exactly three seats (`reviewer_onboarding.py:705-706`), and a minimum of three is enforced for R3 rosters (`review/r3_seats.py:402-403,452-453`). | contradicted | Cross-target conflict with D40; current code is exactly three, not R1 one. |
| C10 | Table: no horizontal scroll at 1280. (L63) | responsive/acceptance | target | Production local Playwright asserts no horizontal overflow at 1440 and 1280 across all areas (`tests/ui/production/local-console.spec.ts:130-140`). | verified | Matches current local acceptance. |
| C11 | State semantics: 未配置 muted, 配置中 info, 待验证 warn, 保护已生效 ok, 需要处理 danger/warn, 维护者实例 info, 暂不可用 muted; green only protected/verified with fresh evidence; 已配置 never green. (L71-L84) | state/color | target | Current local `STATE_LABELS` and `stateTone` match: unconfigured skip, in_progress/pending warn, protected ok, attention fail, self-hosted info (`app.js:4-10,138-144`). | verified | Implemented. |
| C12 | Content system: formal labels; explain terms in context; empty/error states say what happened/why/next; handoff copy states exact command, what changes/does not, and "I ran it, re-check." (L86-L92) | content rules | target | Local UI has the handoff pattern and empty/error copy; Remote has fixed read-only/error copy. The rules are not centrally enforced. | verified (partial) | Reflected in both shells; target rule remains. |
| C13 | Penpot: build variants for button, status pill, input, select, card, stepper step, task row, evidence row, table row, drawer, modal, empty/error/loading; name by role, not page. (L94-L99) | design artifact | target | `penpot.md:5-8` records an editable file exists, but `penpot.md:22-23` says it currently uses imported SVG/PNG boards rather than a complete native component library; variants are the remaining build. | not-found | Target component library is not complete; the page correctly frames it as a build instruction. |
| C14 | This page is the v2 design system, but `docs/design/ui/design-system.md` is also a target spec with a different token architecture (`--ch-*`, `#6b746e` faint) and no supersession note. (L1-L7; sibling `design-system.md:1-10,46-88`) | dependency/authority | target | Both pages are target specs; the sibling uses `--ch-color-*` and `#6b746e`, this page uses `--bg`/`--faint #7b877f`; neither says it supersedes the other. | contradicted | Two normative design systems with incompatible tokens and values. |

## Findings

- `C04` is a hard contradiction. The page's documented `--faint #7b877f` is
  3.47:1 on `--bg` and 3.74:1 on white, below the 4.5:1 rule in the same
  paragraph. The prototype and Remote shell use `#667069` (4.77:1 on
  `#f5f7f4`); the local shell uses `#6b746e` (4.53:1 on its bg). The sibling
  accessibility page explicitly requires `#6b746e` (`accessibility.md:25-26,89`).
  Fix the token table and state measured ratios; do not relax the rule.
- `C09`: the three-seat requirement conflicts with D40 and the role contract.
  Current code requires exactly three reviewer plan seats and enforces a
  three-seat minimum for R3 rosters, but R1 is decided as one seat. This is an
  Admission/Product decision, not a component styling issue.
- `C14`: the v2 page and `docs/design/ui/design-system.md` are both normative
  target design systems with different token names and values. The v2 folder
  README says the surfaces share one design system, but no page designates
  which token set wins. Product/Design must mark one canonical and retire or
  map the other.
- `C01`: the page has no local status line; add one or explicitly rely on the
  parent README in the page body.
- `C02`/`C05`/`C06`/`C07`/`C08`/`C10`/`C11`/`C12`: the direction, font stack,
  geometry, component shapes, 1280 no-scroll acceptance, and state tones match
  the current shells/prototype. This is a mostly implemented target, not a
  speculative page.
- `C13`: the Penpot native component library is a remaining build, as
  `penpot.md` states; the page does not falsely claim it exists.
- No broken links.

## Dependencies

- Prototype tokens: `docs/design/ui/product-system-v2/prototype/styles.css`.
- Current shells: `src/change_harness/local_ui/assets/styles.css`,
  `services/control-plane/src/control_plane/remote_ui/assets.py`.
- Accessibility/design-system target: `docs/design/ui/accessibility.md`,
  `docs/design/ui/design-system.md`.
- Seat/quorum authority: `docs/design/research/design-decision-register.md` D40,
  `docs/design/admission/role-contract.md`.
- Penpot status: `docs/design/ui/product-system-v2/penpot.md`.

## Proposed disposition

- `drift_type`: design-gap (contrast token error; duplicate design systems;
  seat-count conflict) plus target-only Penpot variants.
- `design_disposition`: keep the v2 visual direction; correct the documented
  faint token to the measured compliant value, designate the canonical token
  architecture, and reconcile the reviewer-seat baseline with D40.
- `repair_target`: doc (token table, status line, supersession note, seat
  wording); implementation only if the approved token/seat decisions change.
- `owner_decision`: yes.
- Owner decisions: Design/Accessibility owns the contrast token; Product/Design
  owns which design system is canonical; Admission owns D40 vs three seats.
- Next action: fix the faint token and contrast statement, add the status line,
  then route the seat and duplicate-system decisions to the Architecture Review
  Group.
