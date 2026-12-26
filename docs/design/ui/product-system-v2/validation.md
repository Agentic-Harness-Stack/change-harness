# Prototype validation

## Method

Desktop-only heuristic review and task walkthrough on the clickable prototype,
followed by implementation verification:

- Local UI integration: 358 tests (latest main baseline; includes productization
  slice regression checks).
- Remote web/sanitization: 91 tests.
- Production browser/axe: Chromium **104 tests** (103 full-suite baseline +
  Local screen-reader AX-tree walkthrough passing); 2026-12-25 productization +
  keyboard/AX walkthrough coverage; Firefox/WebKit 86 over a
  local TLS fixture (skipped on ECS runners until a non-ECS runner is
  available).
- Focused UI regressions: identity-wizard 6, reviewer-onboarding 3,
  environment-sync, self-hosted 1, root/verify Overview 2.
- Token parity contract: `tests/contract/ui/test_design_tokens.py`.
- Latest main UI sync: Local UI 339, production Chromium 100, control-plane
  web 81, and Remote sanitization 10 passed on `18d50f8c`; latest main CI
  run `50993132701` (`5ded7b8c`) passed all jobs including `ui-browser` and
  `ui-cross-browser`. The 2026-12-24 audit re-ran Local UI 348 and production
  Chromium 101 on `aecdfb1a`; the 2026-12-25 productization work re-ran
  Local UI 358 and production Chromium 103 full baseline (+ Local AX tree test) on `078f26e2` with the changes in
  this branch.
- 2026-12-25 productization audit: first slice removed duplicate Overview
  title/rail/actions and fixed the empty rail-column layout, made Setup a
  horizontal 4-step flow with collapsible reuse details, moved the R1/R2
  admission notice to Verify, hid root-approval inbox until relevant, and
  reduced Identity duplication/permissions density. Second slice simplified
  Trust reviewer copy into plain status + advanced assurance details and
  removed duplicate canary/policy check rendering in Operations. Third slice
  consolidated Remote Overview publication/evidence into one panel and
  localized Remote Help copy; Remote browser 16, control-plane 81,
  sanitization 10 pass. Fourth slice replaced technical Evidence row labels
  with user-facing trust/check titles while preserving raw names in drawers.
  Fifth slice compacted completed Setup checklist tasks and shortened the
  Setup page subtitle; Setup production suites pass. Sixth slice aligned
  Remote light/dark tokens to Local canonical values and expanded token parity
  to 20 shared tokens in both themes. Seventh slice introduced canonical tokens
  in `change_harness.local_ui.ui_tokens` with synchronized checked-in blocks in
  Local/Remote stylesheets (verified byte-for-byte to keep the base trusted
  token contract green). Eighth slice added automated Local/Remote keyboard +
  landmark walkthrough coverage (skip link, single h1, stepper, evidence drawer,
  remote evidence link) plus CDP accessibility-tree assertions for Local and
  Tabler pilot; manual screen-reader and human task walkthrough remain
  outstanding. The shipped component/state contract is specified in
  [component-state-spec.md](component-state-spec.md). Penpot was updated with
  four productized reference frames plus two root-approval frames and four
  Tabler pilot frames (44 primary frames total): Overview, Setup
  Prepare/Identity, Remote Overview, root-approval Overview/Setup, and Tabler
  Overview/Setup/Evidence/Trust pilots. Setup Prepare now collapses check
  details/repair commands behind one disclosure while keeping actions visible
  and auto-opening on repair success/error; config-repair browser tests pass.
  A frontend-foundation evaluation (Tabler / Carbon / Shoelace / Mantine / Ant
  Design) is recorded in the audit; local Tabler and Carbon 1440×1024 spikes
  were measured (gzip CSS ~96 KB vs ~110 KB) and Tabler is proposed for the
  next vertical migration slice, with Carbon as fallback. A real-API Tabler
  pilot now covers Overview/Setup/Evidence/Trust in PR #1322 with 9 production
  browser tests (vendored assets, light/dark, 1280/1440, keyboard, axe).
  Setup Verify copy now uses “自动合库演练 / 必需检查 / 正反验证” plain
  language. See [productization-audit.md](productization-audit.md).
- 2026-12-21 UI state audit: removed the duplicate Overview primary action,
  replaced the technical trust summary with user-facing trust readiness, moved
  the credential callout to the Identity step, removed duplicate checkout
  labels, and localized raw verification reasons. Local UI 339 and production
  Chromium 100 pass.
- 2026-12-22 C0 approval audit: fixed the Setup approval card's raw-error/path
  leakage, mapped `needs_operator` to a warning “待操作” state, localized
  approval/requirement copy, and added 1280/1440 light/dark browser + axe
  coverage.
- 2026-12-24 self-hosted reviewer audit: localized the maintainer reviewer
  setup callout and API error, removed `root registry`/`owner root key`/
  `secrets/variables` jargon, and verified the self-hosted Identity step in
  production Chromium.
- 2026-12-22 PR browser gate: `ui_scope` marks UI-touching pull requests
  (Local UI, Remote UI, UI tests/contracts, or `ci.yml`) and runs the Chromium
  production suite on them; main pushes retain Chromium and cross-browser
  coverage, while non-UI PRs skip the browser job.
- 2026-12-24 root-approval inbox audit: mapped backend `gh`/layout failures to
  fixed Chinese messages (no raw paths/stderr), added a 10s `gh` call timeout,
  reduced Overview to one pending-approval next-step summary with detailed rows
  in Setup Root, localized “保护路径”/“所有者批准” copy, and added production
  browser + axe coverage at 1280/1440 light/dark.
- 2026-12-21 Remote UI state audit: protection hero now separates the status
  pill from the headline, known publication reasons and `shadow` mode are
  localized, and help copy is Chinese-first. Remote production browser 16
  passed; control-plane web 81 and Remote sanitization 10 passed.
- Latest main CI (run `50759414683`, `55887379`): `ui-browser` completed
  success (Chromium production suite); `ui-cross-browser` remains skipped on
  ECS. `test-311`/`node-gate` failures were runner checkout proxy/dumb-http
  infrastructure errors, not UI failures.

No claim of user research unless real users participate. If three internal
participants are available, run a moderated 15-minute walkthrough.

## Tasks

1. **First run** — “从空状态把一个仓库接入到保护已生效。”
2. **Explain blocked** — “为什么现在没有受保护？只说出下一步。”
3. **Evidence** — “找出证明当前状态的证据，并判断是否新鲜。”
4. **Trust** — “谁能修改 Reviewer/Root？应该在哪里操作？”
5. **Remote operator** — “切换到远程只读模式，查看实例是否可启用 R3。”

## Success criteria

- Correctly answers “protected or not” within 10 seconds.
- Names the one next action without opening a secondary page.
- Finds evidence and freshness without reading raw logs.
- Knows sensitive actions happen outside the UI.
- No internal stage name above the fold (R3, canary, seat registry) unless it
  directly explains the user outcome.
- No dead end in empty/error/unauthorized states.
- Remote mode is unmistakably read-only.

## Heuristic checklist

- [ ] One primary action per state; secondary actions are visibly weaker.
- [ ] Status meaning is clear without color alone.
- [ ] “已配置 / 已验证 / 保护已生效” are distinct.
- [ ] Blocker list is capped at three; detail is in drawer.
- [ ] Setup shows only the current step; completed steps collapse.
- [ ] Handoff copy says what changes and what does not.
- [ ] No secrets/tokens/paths/private keys rendered.
- [ ] Empty/loading/error/expired/403 states have a next action.
- [ ] 1280 and 1440 layouts have no horizontal scroll.
- [ ] Text contrast >=4.5:1; focus visible; keyboard order logical.
- [ ] Remote mode hides mutation controls and states read-only.

## Design review questions

- Does Overview answer the first user question before showing system detail?
- Is Trust clearly repository-level and Instance Operations clearly
  instance-level?
- Are reviewer/root actions framed as handoffs rather than UI mutations?
- Does the sidebar work for one repo and many repos without changing the mental
  model?
- Is the visual hierarchy calm enough for repeated operational use?

## Acceptance

The design is ready for UI implementation when:

1. The three high-fidelity pages pass the task walkthrough.
2. The seven-page IA and capability matrix are approved.
3. Design tokens, eight native components with variants, forty-four primary frames,
   and the remaining target frames are documented in [penpot.md](penpot.md).
4. Remote read-only behavior and error states are specified.
5. Penpot and the clickable reference were signed off by the owner after the
   Product, Accessibility, Engineering, and Security reviews (2026-12-13).
6. The setup-form delta has real production browser/axe coverage and a
   multi-role PASS.
7. The UI v2 implementation is merged; Chromium production, identity/reviewer/
   environment/self-hosted/root-verify checks pass locally, and the latest main
   full browser baseline still needs a stable CI confirmation. Penpot and the
   original owner signoff are complete (2026-12-13); post-signoff UI deltas are
   reviewed through #1120/#1122/#1123/#1139/#1144/#1146 and related fixes;
later onboarding/CI/identity deltas (#1191/#1199/#1203/#1205) remain subject to
the next UI state audit.

## Known limitations

- No real users were involved in this round.
- Remote UI live GitHub OAuth/HTTPS/TLS remains `unverified`; tests use signed
  fixtures and a local TLS fixture.
- Manual screen-reader audit is not complete; automated axe and keyboard checks
  pass.
- Cross-browser gates are non-required and cover Chromium, Firefox, and WebKit
  only; performance/slow-network behavior is not measured.
- The prototype is static; it does not validate real API latency or production
  data volume.
- Cross-browser Firefox/WebKit is skipped on ECS runners; it requires a
  non-ECS runner or preinstalled browser dependencies.
- Latest main CI has intermittently queued/cancelled runs; a single stable green
  baseline should be recorded before final signoff of the current delta.
