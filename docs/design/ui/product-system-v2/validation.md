# Prototype validation

## Method

Desktop-only heuristic review and task walkthrough on the clickable prototype,
followed by implementation verification:

- Local UI integration: 149 tests.
- Remote web/sanitization: 91 tests.
- Production browser/axe: Chromium 36, Firefox/WebKit 86 over a local TLS
  fixture.
- Token parity contract: `tests/contract/ui/test_design_tokens.py`.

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
3. Design tokens, eight native components with variants, nine primary frames,
   and the remaining target frames are documented in [penpot.md](penpot.md).
4. Remote read-only behavior and error states are specified.
5. Penpot and the clickable reference were signed off by the owner after the
   Product, Accessibility, Engineering, and Security reviews (2026-12-13).
6. The setup-form delta has real production browser/axe coverage and a
   multi-role PASS.
7. The UI v2 implementation is merged and the browser gates are green;
   Penpot and the owner signoff are complete (2026-12-13).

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
