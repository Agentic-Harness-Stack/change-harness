# Page specifications

All frames are desktop 1440×1024. Minimum supported desktop width is 1280.
Data in the clickable prototype is illustrative and must not be read as live
state.

## Repositories

Purpose: choose a repository and see which one needs action.

Layout:

```text
Page head: 仓库 / 全部仓库 / explanation
Panel: search + filters + Add repository
Table: 仓库 | 状态 | 最近检查 | 下一步 | 操作
```

Above the fold:

1. Page title “全部仓库”.
2. Search and status filter.
3. Repository rows with status, last check, next action.
4. Add repository.

States: loading skeleton, empty (“暂无仓库”), no search results, permission
denied (remote), service unavailable.

Local: one row; Add repository opens local path dialog. Remote: tenant-scoped
rows; no mutation.

## Overview

Purpose: answer “is this repository protected now, and what is the one next
action?”

Layout:

```text
Page head: 概览 / 仓库保护状态 / last checked
Main:
  Status hero: state · reason · primary action · secondary “查看证据”
  Panel: 阻塞项 (max 3)
  Panel: 证据摘要 (裁决 / 就绪 / 信任)
Rail:
  Next action
  Evidence freshness
  Help / docs
```

Content priority:

1. Protection state and why.
2. One primary action.
3. Up to three blockers.
4. Three evidence summary cards.

Remove from this page: full R3 checks, reviewer seats, canary logs, raw paths.

States:

- 未配置: hero “尚未接入”, primary “开始接入”.
- 配置中: hero “配置未完成”, primary “继续接入”.
- 待验证: hero “等待验证”, primary “完成验证”.
- 保护已生效: hero “保护已生效”, reason, last checked; primary “查看证据”;
  no blockers.
- 需要处理: hero “需要处理”, reason, primary fix; blockers.
- 维护者实例: hero “维护者实例”, read-only explanation; links to Help/Instance
  Operations if capability exists.
- Error: banner with retry; never fake green.

## Setup

Purpose: complete repository protection through four steps.

Layout:

```text
Page head: 接入 / 仓库接入 / explanation
Stepper 1–4 | Current step panel | Rail: what changes / handoff / docs
```

Steps:

1. **准备** — checkout/config/profile; verify local files; scaffold preview.
2. **身份与凭据** — install GitHub App; create environment/secrets; verify
   binding. Sensitive values stay in terminal/browser.
3. **Root 与评审** — root, minimum three reviewer seats (extensible), review policy; handoff commands.
4. **验证** — required check, canary, protection snapshot; final re-check.

Each step shows:

- goal and current status;
- exact action and execution surface (local / terminal / browser);
- verification result;
- “I ran it, re-check”;
- what will change / what will not change;
- docs link.

Completed steps collapse. Locked steps show prerequisites. Remote mode is
read-only: no local writes, no secret entry, no command execution.

States: not started, in progress, blocking, failed, complete, unavailable.
Errors state cause, fix, retry; never raw stack traces.

## Evidence

Purpose: answer “what proves the current protection state?”

Layout:

```text
Page head: 证据 / 证据与验证 / explanation
Summary cards: 裁决 / 就绪 / 信任
Filter bar: type, time, status
Evidence table/timeline
Drawer: proof detail
Rail: status legend / boundary
```

Evidence row fields:

- what it proves;
- type (adjudication / readiness / trust);
- source;
- timestamp and freshness;
- verified / needs attention / unverified;
- open detail.

Detail drawer: source, digest/chain status, freshness, limitations, related
action. Never show secrets, tokens, private keys, absolute paths, or raw errors.

## Trust & permissions

Purpose: repository-level trust and authorization.

Layout: tabs or section stack:

1. Reviewer seats — at least three; add more if the repository has resources. Each seat shows owner, public-key presence, test status, and handoff command. A dashed “添加席位” tile opens the seat extension flow.
2. Root / trust anchors — fingerprints, signing status, revocation.
3. Review policy — quorum (2-of-N or configured), risk-to-seat mapping; adding a seat updates the quorum/seat registry.
4. Credentials & rotation — App/signer references, last/next rotation.

Rules:

- Trust is repository-level and can be read by repository members.
- Root/secret changes hand off to terminal/browser; the UI never accepts private
  keys or passphrases.
- Remote UI is read-only.
- Capability-gated; no fixed “two roles” assumption.

## Instance Operations

Purpose: Change Harness **instance** readiness, not consumer app deployment.

Sections:

- R3 activation status;
- canary positive/negative and last run;
- policy bundle/version;
- service/store/audit health;
- release/rollback readiness and current digest.

Rules:

- Operator/security capability only.
- Explicitly labeled “Change Harness 实例运维”.
- Read-only for normal repository members.
- Never describes the user’s CI/CD or application deployment.

## Help

Version, glossary, security boundary, docs, support. No business state.

## Remote login / error

Minimal shell, no sidebar/tabs:

- Login with GitHub.
- OAuth callback.
- Tenant denied (403).
- Expired session.
- Service/store unavailable.

Formal copy; no internal details, no token/path leakage. The Remote UI remains
experimental until a real HTTPS/OAuth instance is validated.

## Common states and copy

| State | Product copy | Primary action |
|---|---|---|
| Unconfigured | 未配置 | 开始接入 |
| In progress | 配置中 | 继续接入 |
| Pending verification | 待验证 | 完成验证 |
| Protected | 保护已生效 | 查看证据 |
| Needs attention | 需要处理 | 修复阻塞 |
| Maintenance root | 维护者实例 | 查看说明 |
| Unavailable | 暂不可用 | 重试 / 查看诊断 |

Copy rules: formal declarative sentences; no rhetorical questions, slang, or
internal stage names above the fold; technical identifiers only with context.
