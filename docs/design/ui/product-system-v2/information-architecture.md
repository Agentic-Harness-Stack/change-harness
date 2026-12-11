# Information architecture

## Shell

Desktop workbench, 1440×1024 primary, 1280 minimum:

```text
┌───────────────┬──────────────────────────────────────────────┬───────────────┐
│ Sidebar 240   │ Context bar 64                               │ Rail 292      │
│ Brand         │ repo/tenant · status · last check · actions   │ Next action   │
│ Repo search   │ ──────────────────────────────────────────── │ Evidence      │
│ Repo list     │ Tabs: Overview · Setup · Evidence             │ Help / docs   │
│ + Add repo    │ Main max ~960                                │               │
│ Help / theme  │                                              │               │
└───────────────┴──────────────────────────────────────────────┴───────────────┘
```

- Local mode: sidebar collapses to 72px icons; no tenant switcher; local-only
  badge in context bar.
- Remote mode: sidebar expanded; context bar shows tenant, repository, operator;
  every page is read-only.
- Trust and Instance Operations are not top-level tabs:
  - Trust opens from repository context/settings;
  - Instance Operations is a secondary operator entry.
- At ≤1320px the right rail drops below main; at ≤1120px the sidebar collapses.

## Navigation

Primary:

1. **Repositories** — choose repo / see which needs action.
2. **Overview** — current protection conclusion and next action.
3. **Setup** — four-step onboarding wizard.
4. **Evidence** — proof and freshness.

Secondary:

5. **Trust & permissions** — reviewer seats (minimum 3, extensible), root, policy, credentials.
6. **Instance Operations** — R3/canary/policy/instance health, operator-only.
7. **Help** — glossary, version, security boundary, docs.

## Capabilities

| Capability | Trust page | Instance Operations | Remote behavior |
|---|---|---|---|
| `can_view_repo_status` | — | — | read-only |
| `can_view_trust` | ✅ | — | read-only |
| `can_manage_trust` | ✅ (handoff) | — | not offered |
| `can_view_evidence` | — | — | read-only |
| `can_view_instance_operations` | — | ✅ | operator only |
| `can_manage_instance_operations` | — | ✅ | not exposed in v0.1 |
| `can_view_audit` | — | — | read-only |

The UI renders by capability, never by a hard-coded “admin vs user” pair. A
small deployment may grant both trust and instance capabilities to one person.

## Page inventory

| Page | Question answered | Primary action | Evidence/data |
|---|---|---|---|
| Repositories | Which repo needs attention? | Add/open repository | workspace summary |
| Overview | Is it protected; what next? | Continue setup / fix blocker | protection snapshot, blockers, evidence summary |
| Setup | How do I finish onboarding? | Current step action/handoff | setup state, verification results |
| Evidence | What proves the state? | Filter/open evidence | ledger/readiness/trust evidence |
| Trust | Who can act and what is root? | Handoff command / add seat | reviewer seats (min 3, extensible), root, policy, credentials |
| Instance Operations | Can the instance enable R3? | Operator action/diagnostic | R3 checks, canary, policy, health |
| Help | What does this mean? | Open docs | version, glossary, boundary |

## Page grouping

- **Daily/adopter**: Repositories, Overview, Setup, Evidence.
- **Configuration**: Trust.
- **Operator**: Instance Operations.
- **Utility**: Help.

## Content hierarchy

1. Conclusion (protected / not protected / needs attention).
2. Reason.
3. One primary action.
4. Evidence summary.
5. Detail (drawer/secondary page).

R3 checks, reviewer detail, canary logs, and raw policy data are detail, not
above-the-fold content.

## State model

Repository display states:

- `未配置` — no local configuration or binding.
- `配置中` — setup started, not complete.
- `待验证` — configuration exists, no fresh protection snapshot.
- `保护已生效` — fresh snapshot + required checks + evidence.
- `需要处理` — failed, expired, mismatched, or blocked.
- `维护者实例` — deployment root, not a consumer repository.

“Configured” is not “verified”; “verified” is not “protected”.

## Remote UI

Same shell/pages, but:

- tenant/repository/operator are always visible;
- all pages read-only;
- Setup shows current configuration state, not actions;
- login, callback, 403/tenant denied, expired session and store/service errors
  use a minimal standalone shell;
- no multi-tenant administration in this round.
