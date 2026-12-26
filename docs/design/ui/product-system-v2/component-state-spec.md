# Component and state specification (productized UI v2)

Date: 2026-12-25

This is the verifiable bridge between the UI product system and the shipped
Local / Remote assets. Every component below names its required states, its
visual/DOM contract, and where automation verifies it. It intentionally
describes **shipped behavior**, not aspirational screens.

## Foundations

- **Canonical token source**: `src/change_harness/local_ui/ui_tokens.py` defines
  the Light/Dark token stylesheet. Local `styles.css` and the Remote stylesheet
  include checked-in copies verified byte-for-byte by
  `tests/contract/ui/test_design_tokens.py`; the Remote copy maps the legacy
  `--faint` alias to the AA text value for compatibility with the base token
  contract.
- **Contrast roles**: `--faint` is decorative; `--faint-ink` is the AA text
  token. Both surfaces use `--faint-ink` for small metadata text.
- **Layout**: 4/8px spacing base, radius 10/14, soft/raised shadows, 2px accent
  focus ring with offset. Desktop acceptance viewports are 1440×1024 and true
  1280×800.
- **One primary action per state**: hero owns the primary CTA; row actions are
  secondary/ghost or plain links.

## Component matrix

| Component | Required states | Shipped contract | Verified by |
|---|---|---|---|
| **App shell** | sidebar expanded/collapsed, light/dark, self-hosted | Skip link “跳到主要内容” first in tab order; one `h1`; labeled nav landmarks; context bar always shows repo/status (Local) or tenant/repo/operator/只读 (Remote) | `local-console.spec.ts` keyboard + overflow/axe; `remote-console.spec.ts` every-page checks |
| **Hero (protection answer)** | 配置中, 待验证, 保护已生效, 需要处理, 未配置, 自托管 | Status pill + distinct headline + reason + actions; no duplicate page title or duplicate CTA | Local/Remote browser + empty fixture tests |
| **Status pill / badge** | ok, warn, danger, info, muted/skip | Text label + dot/icon; never color-only; green only for protected/verified with fresh proof | `local-console.spec.ts`, `remote-console.spec.ts`, evidence freshness fixtures |
| **Button** | primary, secondary, ghost, small, disabled | Accessible name; focus-visible ring; disabled has reason (`aria-describedby`) when action needs explanation | setup/config-repair browser tests |
| **Panel / card** | default, quiet, summary, collapsed details | Title, optional description, at most one primary action; width fills the main column at 1440 | `local-console.spec.ts`, `remote-console.spec.ts`, overflow/axe |
| **Stepper** | done, doing, todo, blocked, locked/self-hosted | Horizontal 4-step bar on desktop; button semantics; keyboard Enter activates step; current step reflected in step panel | `local-console.spec.ts` keyboard + stepper; `local-self-hosted.spec.ts` |
| **Task / blocker row** | done, doing, blocked, needs_operator | Done rows compact (title + 状态); active rows show why/detail/action; severity labels are user-facing 失败/待完成/提示 | `setup-progress.spec.ts`, `local-console.spec.ts` |
| **Notice / callout** | info, warn, danger, next-action | What/why/next action in formal Chinese; no raw exception/path/token | `local-console.spec.ts`, `setup-progress.spec.ts`, root-approval integration |
| **Advanced details** | collapsed by default | Summary names the advanced topic; raw config keys/digests/assurance terms live here, not in the primary surface | Setup/Trust/Evidence browser tests |
| **C0 approval card** | blocked, needs_verification, needs_operator, unknown | Title “C0 审批方式”; badge 受阻/待验证/待操作/状态未知; requirements + blockers; raw errors replaced with fixed Chinese messages | `test_local_ui_c0_approval.py`, `local-console.spec.ts` C0 test |
| **Root approval inbox** | pending, empty, blocked, unavailable | Overview has one compact “有 N 个变更等待所有者批准” summary linking to Root; details only in Setup Root (only when pending/empty); commands are terminal-only | `test_ui_root_approvals.py`, `local-console.spec.ts` root approval test |
| **Evidence summary cards** | verified, attention, unverified | Three cards (裁决/就绪/信任); freshness gate: unobserved never green; detail label + link to section | `local-console.spec.ts` evidence + stale fixtures |
| **Evidence table / row** | pass, attention, fail, skip, empty filter | 6-column grid; rows are `role=row` with named “查看” button; user-facing title + raw source in detail; keyboard Enter opens drawer | `local-console.spec.ts` evidence/keyboard/a11y; static regressions |
| **Drawer / modal** | open, close (Escape/close button), focus trapped/restored | `role=dialog`; title is heading; Escape closes; shell inert while open | `local-console.spec.ts`; static a11y regressions |
| **Form field / error** | default, required, invalid, disabled, preview/confirm | Label + required indicator; inline error associated; preview never writes until confirm token; interrupted write reports truthfully | `local-console.spec.ts` setup form; `config-repair.spec.ts` |
| **Command block** | terminal handoff | Monospace command; explicitly states “terminal only”; no secrets rendered | Setup/root approval tests |
| **Remote summary panel** | protected, pending, blocked, empty evidence, store error | Hero first; “状态判定”; one “发布与证据” panel with publication + fresh evidence; read-only notice; no write forms | `remote-console.spec.ts` |
| **Empty / error / loading** | empty, unavailable, fatal local, forbidden, login | Reason + next action; localized fixed errors; retry control only when actionable | Local/Remote error-boundary tests |

## State semantics (must stay consistent)

| User-facing state | Tone | Rule |
|---|---|---|
| 配置中 | info/muted | Setup started or partially configured; never green |
| 待验证 | warn | Configuration exists but fresh proof is missing |
| 保护已生效 | ok | All required statuses pass **and** fresh evidence supports the conclusion |
| 需要处理 | danger/warn | Failed, expired, rejected, or blocked condition |
| 未配置 | muted | No binding/config yet |
| 暂不可用 | muted | Service/API unavailable with fixed explanation |

Evidence-specific labels: `已验证` (fresh support), `需注意` (gap/expired),
`未验证/未检查` (not observed/not run; never green).

## Copy rules

- Formal declarative Chinese first; explain consequence before mechanism.
- Internal identifiers (`C0`, `R1/R2`, `root trustee`, `triple`, `verdict`,
  `quorum`, SHA, file paths) belong in advanced details unless they directly
  determine the next user action.
- No raw exception text, absolute paths, stderr, secrets, tokens, or private
  keys in rendered UI.
- Every blocking state answers: what is wrong, what it prevents, what to do next.

## Visual review gates

- 1440×1024 and 1280×800; light and dark; no horizontal scroll.
- Axe: zero serious/critical violations on every Local and Remote page.
- Keyboard walkthrough: skip link → main, single h1, stepper activation,
  evidence action + Escape close, Remote evidence link.
- No primary screen stacks a second primary CTA or repeats the same answer in
  page title + hero + rail.
- Design changes update this spec, `productization-audit.md`, relevant
  Penpot frames, and `validation.md` in the same change.
