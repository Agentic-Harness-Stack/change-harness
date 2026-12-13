# Design system

## Direction

Enterprise calm: light-first, neutral surfaces, controlled green accent,
formal typography, low-noise status expression. Dark mode uses the same semantic
tokens; it is not a separate visual language.

## Color tokens

| Token | Light | Role |
|---|---|---|
| `--bg` | `#f5f7f4` | App background |
| `--surface` | `#ffffff` | Panels, cards, bars |
| `--surface-2` | `#f8faf8` | Secondary cards, rows |
| `--surface-3` | `#eef2ee` | Muted badges, inset |
| `--border` | `#e1e7e1` | Default separators |
| `--border-strong` | `#c9d4cc` | Inputs, emphasized borders |
| `--text` | `#15201a` | Primary text |
| `--muted` | `#65716a` | Secondary text |
| `--faint` | `#667069` | Metadata |
| `--accent` | `#0b7a52` | Primary action, active nav |
| `--accent-strong` | `#075f40` | Primary hover |
| `--accent-soft` | `#e6f3ec` | Selected/soft accent |
| `--ok` | `#176b4d` | Verified/protected |
| `--warn` | `#8a5a00` | Needs attention |
| `--danger` | `#a92d26` | Failed/blocked |
| `--info` | `#1e4f9c` | Read-only/informational |

Status must be expressed by **icon/text + color**, never color alone. The
documented `--faint` `#667069` stays >=4.5:1 on the prototype/Remote background
`#f5f7f4` (4.77:1) and surface `#ffffff` (5.14:1) for small text.

### Implementation token divergence

The prototype and Remote UI define `--faint: #667069`. The Local console defines
`--faint: #6b746e` on its own `--bg: #f7f8f5` background (4.53:1), with
`--faint-ink: #636d66` for text on muted surfaces. These are the actual shipped
implementation values; the three surfaces currently ship separate stylesheets,
so there is no single shared runtime token source to update. Any future shared
token source must preserve AA contrast for both values rather than copying one
surface's hex into another.

Dark counterparts preserve the same semantic roles; use lighter text and
slightly lifted surfaces, not pure black/white.

## Typography

- Latin: Inter; Chinese: PingFang SC / Noto Sans CJK SC fallback.
- Display 30–40, page title 30, section 18, card title 15, body 14, small 12,
  metadata 10.5–11.5.
- Weight: 650–760 for titles, 400–600 for body; avoid more than three weights
  on one screen.
- Numbers use tabular figures in tables and badges.
- Line height 1.45–1.6; max body measure ~68ch.

## Spacing and geometry

- 4/8px base; common gaps 8, 12, 16, 20, 24, 28.
- Radius: 10 small, 14 panels/hero, 999 pills.
- Shadows: soft `0 8px 22px rgba(20,36,27,.06)`, raised
  `0 18px 44px rgba(20,36,27,.10)`.
- Focus ring: 2px accent outline, 2px offset; always visible on keyboard focus.

## Components

- **Button**: primary, secondary, ghost, danger, icon, small. Height 34/28.
- **Status pill**: ok/warn/danger/muted/info; dot + label; no icon-only state.
- **Card/panel**: title, description, content, optional action; one primary
  action.
- **Stepper**: completed/active/locked; number, title, status; keyboard reachable.
- **Reviewer seat / add-seat tile**: minimum three seats; dashed add-seat tile for extension; each seat shows owner, key presence, test status, handoff.
- **Evidence row**: proof, type, time, status, open detail.
- **Table**: header, rows, empty/loading/error; no horizontal scroll at 1280.
- **Drawer**: detail; title, metadata, sections, close; focus trap.
- **Modal**: add repo; field, error, cancel/primary.
- **Command block**: monospace, copy, no secret; explicit “terminal handoff”.
- **Empty/loading/error**: reason + next action; skeleton for loading; error
  banner with retry.
- **Capability-gated nav**: hidden item, not a disabled mystery.

## State semantics

| State | Tone | Description |
|---|---|---|
| 未配置 | muted | No configuration/binding |
| 配置中 | info | Setup started |
| 待验证 | warn | Config exists, no fresh proof |
| 保护已生效 | ok | Fresh snapshot + checks |
| 需要处理 | danger/warn | Failed/expired/blocked |
| 维护者实例 | info | Deployment root |
| 暂不可用 | muted | Service/API unavailable |

Green is only for `保护已生效`/`已验证` with fresh evidence. “已配置” must never
render green.

## Content system

- Formal declarative labels.
- Explain technical terms in context; move raw identifiers to detail.
- Every empty/error state: what happened, what it means, next action.
- Handoff copy: exact command or browser link, what will change, what will not,
  and “I ran it, re-check”.

## Penpot components

The Penpot file now has 8 native components with variants: button, status pill,
panel/card, stepper step, task/blocker row, evidence row, drawer, and
empty/error state. Remaining target components are input/select/search/field
error, reviewer seat and add-seat tile, table row, modal, loading skeleton,
command block, sidebar repo row, context bar, tabs, and right-rail card. Name
components by role (`Status/Pill`, `Evidence/Row`), not by page, so pages reuse
the same library.
