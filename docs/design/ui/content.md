# UI content contract

Status: target design contract (2026-12-10). This page is the shared content
index for the local console and the experimental Remote UI. Page-level copy
tables live in [content-local.md](content-local.md) and
[content-remote.md](content-remote.md).

## Shared status vocabulary

The same words must mean the same thing on both surfaces. A visual badge never
upgrades a state by itself.

| Key | Meaning | Allowed short label | Forbidden |
|---|---|---|---|
| `unconfigured` | no local config / no binding | 未接入 / Not configured | green / protected |
| `configured` | config or metadata exists, no fresh proof | 已配置 / Configured | 已验证; 已受保护 |
| `pending_verification` | local inputs exist, no valid protection snapshot | 待验证 / Pending verification | protected |
| `verified` | verification evidence exists and is current | 已验证 / Verified | protected |
| `protected` | fresh protection snapshot + evidence + required checks | 已受保护 / Protected | configured; verified-only |
| `blocked` | failed, denied, mismatched, or expired | 需处理 / Blocked | silent green |
| `expired` | snapshot, session, state, or evidence is stale | 已过期 / Expired | generic network error |
| `unavailable` | store/API/network unavailable | 暂不可用 / Unavailable | fabricated empty state |
| `target` / `unsupported` | capability is target-only or not offered | 未支持 / Not supported | production claim |

## Language and keys

- Local console: Chinese-first; repository names, `root`, `App`, `ch`, paths,
  `R0/C0`, and other technical identifiers stay in English.
- Remote UI: current pages are English; target i18n must use the same semantic
  keys as the local console. Do not silently fork wording for the same state.
- A language decision for Remote UI (English-only vs bilingual) is still
  `unverified`; the safe rule is: same key, locale-specific value.

## Copy rules

1. Status first, then one sentence of why, then one primary action.
2. “Configured” and “verified” are never shortened to “protected”.
3. Errors state what failed and the next safe action; never include tokens,
   secrets, paths, or raw stack traces.
4. Handoff copy includes the exact command or docs link and ends with
   “I ran it, re-check”.
5. Destructive or sensitive actions are not euphemisms: say what will change,
   what will not, and how to undo/stop.
6. No metrics walls, no fake progress, no “all good” without fresh evidence.

## Page tables

- Local: [content-local.md](content-local.md)
- Remote: [content-remote.md](content-remote.md)

## Open decisions

- Remote UI language and locale keys.
- Whether “verified” can ever be shown without a protection snapshot (current
  answer: no).
- Whether the Remote UI exposes a help link; current pages do not.
