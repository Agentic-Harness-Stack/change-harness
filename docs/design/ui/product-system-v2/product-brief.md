# Product brief

## Users

### Repository owner / maintainer

Owns one or a few repositories. Wants to get the repository protected with the
least ceremony, understand blockers, and know which actions require terminal or
browser handoff.

Top jobs:

- add a repository and complete protection setup;
- see whether protection is actually in effect;
- fix a missing required check, expired snapshot, or failed canary;
- find the evidence behind the status;
- know when a reviewer/root action is required.

### Platform / security operator

Owns the Change Harness instance, R3 rollout, policy bundle, and service health.
May also be a repository owner in a small deployment, but the permissions are
still distinct capabilities.

Top jobs:

- decide whether the instance can enable/publish R3;
- inspect canary, policy version, and instance health;
- roll back or pause a rollout;
- audit tenant/repository access without changing repository trust.

### Auditor / reviewer

Reads evidence, trust configuration, and operations state. No mutation.

## Top tasks

1. “这个仓库现在受保护吗？”
2. “如果没有，我下一步做什么？”
3. “证据是什么，是否新鲜？”
4. “谁能改信任/root，应该在哪里做？”
5. “这个实例能不能启用 R3，是否健康？”

## Success criteria

- A user answers “protected or not” and “next action” within 10 seconds.
- No internal stage name appears above the fold unless it explains an outcome.
- Every blocked state has exactly one primary action.
- Every state has a reason, evidence, and safe handoff where needed.
- No dead end: empty/error/unauthorized states always offer a next step.
- Remote read-only mode is visually and semantically explicit.

## Non-goals

- A monitoring dashboard or metrics wall.
- A replacement for terminal root ceremony, App installation, or secret entry.
- A multi-tenant authorization model in this design round.
- Mobile layouts.
- A marketing landing page.
- A live Remote UI claim; it remains experimental until a real HTTPS/OAuth
  instance exists.

## Glossary

| Term | Meaning |
|---|---|
| 保护状态 | Whether a fresh protection snapshot and required checks currently hold for a repository |
| 保护快照 | The evidence bundle that proves the current protection state |
| 阻塞项 | A concrete condition preventing protection from taking effect |
| 信任与权限 (Trust) | Repository-level reviewer seats, root anchors, review policy, and credential boundaries. At least three seats are required; the repository may add more seats when it has resources. |
| 实例运维 (Instance Operations) | Change Harness instance-level R3/canary/policy/health/rollout readiness |
| 交接 (handoff) | A sensitive action performed in terminal or browser, then re-checked in the UI |
| 维护者实例 | A Change Harness deployment root, not a consumer repository |
| 能力 (capability) | Permission scope such as `can_view_trust`; not a fixed human role |

## Copy principles

- Use formal declarative labels, not conversation or rhetorical questions.
- Prefer user outcomes over implementation names.
- Explain a technical term the first time it appears.
- State what will change and what will not change before sensitive actions.
- Never show green without fresh evidence.
