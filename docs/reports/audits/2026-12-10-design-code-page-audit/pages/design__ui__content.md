# Page audit: docs/design/ui/content.md

Base: `74b3f62`
Lifecycle: target (shared content contract; contains one current-language claim)
Audit state: code-verified
Doc reader: Kilo (coverage-2)
Code verifier: Kilo (coverage-2)
Evidence: full page read; local/Remote UI state keys, labels and tests;
cross-page label comparison with `README.md`, `content-local.md`, and
`content-remote.md` at `74b3f62`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: target design contract (2026-12-10). This page is the shared content index for the local console and the experimental Remote UI." (L3-6) | status | target | Header is explicit; page-level copy tables are linked. | verified | Correct target label. |
| C02 | "The same words must mean the same thing on both surfaces. A visual badge never upgrades a state by itself." (L10-11) | content/design principle | target | Design principle; no code enforcement. | not-applicable | Target rule; not a live claim. |
| C03 | Shared vocabulary: `unconfigured`, `configured`, `pending_verification`, `verified`, `protected`, `blocked`, `expired`, `unavailable`, `target`/`unsupported`, with the listed labels. (L13-23) | wording/state | target | Current local state keys are `unconfigured/in_progress/protected/attention/pending_verification/self-hosted` (`src/change_harness/hosts/protection.py:27-32`); `configured`, `verified`, `expired`, and `unavailable` are not protection states. There is no shared key catalog in `src/change_harness/local_ui/assets` or the Remote UI assets. | not-found | Target vocabulary is not implemented. `content-local.md` and the UI charter use different words for the same states. |
| C04 | Local console is Chinese-first; repository names, `root`, `App`, `ch`, paths, `R0/C0`, and technical identifiers stay English. (L27-28) | wording | current | `src/change_harness/local_ui/assets/app.js:4-27` and `index.html:1-12` use Chinese labels and retain `App/Root/required check` identifiers. | verified | Matches local code. |
| C05 | "Remote UI: current pages are English"; target i18n must use the same semantic keys and must not silently fork wording. (L29-32) | wording/status | current | `services/control-plane/src/control_plane/remote_ui/assets.py:8-11` says "formal Chinese product copy"; `assets.py:1032-1036` nav is Chinese; `assets.py:1103` is `<html lang="zh-CN">`; `tests/ui/production/remote-console.spec.ts:23-28` asserts Chinese titles. | contradicted | The current Remote UI is Chinese, not English. The page also says the language decision is still unverified (`C06`), so it is internally inconsistent. |
| C06 | A Remote UI language decision (English-only vs bilingual) is still `unverified`; the safe rule is same key, locale-specific value. (L31-32, L52-53) | decision/status | current | No i18n catalog exists; both surfaces pass hardcoded strings (`app.js`, Remote `assets.py`). The design pages `content-remote.md:7,297` and `remote-ui.md:131-132,238` also say current Remote is English and target Chinese, which no longer matches `assets.py`. | contradicted | Owner decision needed: current code is Chinese while the design pages say English current / Chinese target. |
| C07 | Copy rules: status first; "configured" and "verified" never shortened to "protected"; errors omit tokens/secrets/paths/stack traces; handoff ends with "I ran it, re-check"; destructive actions state what changes; no fake progress or "all good" without fresh evidence. (L36-44) | content rules | target | Design rules; partly reflected in local UI (`app.js` labels/states) and Remote read-only copy, but not enforced by a shared content layer. | not-applicable | Target rules. |
| C08 | Page tables: local copy in `content-local.md`, Remote copy in `content-remote.md`. (L48-49) | dependency/path | current | Both files exist. | verified | Links resolve. |
| C09 | Open decisions: Remote UI language/locale keys; whether "verified" may be shown without a protection snapshot (current answer: no); whether Remote exposes a help link (current pages do not). (L52-56) | decision/status | target | Remote assets have no help nav/link (`assets.py:1028-1039`); current local protection state does not produce a `verified` state independent of a snapshot (`protection.py:120-160`). | verified | The no-help and no-verified-without-snapshot answers match code; the language question conflicts with C05. |
| C10 | `protected` means "fresh protection snapshot + evidence + required checks". (L19) | state/definition | target | Current `derive_state` requires a fresh snapshot and every `REQUIRED_CHECKS` item to pass (`protection.py:120-160`); it does not check a separate evidence item. | not-found | Target adds evidence to the definition; current derivation does not. |
| C11 | `expired` is a distinct state for stale snapshot/session/state/evidence. (L21) | state/definition | target | `derive_state` maps an expired snapshot to `STATE_ATTENTION` (`protection.py:129-130`); no separate `expired` state exists. | not-found | Target vocabulary not implemented. |
| C12 | `target`/`unsupported` means target-only or not offered; forbidden to make a production claim. (L23) | wording/status | target | Target rule; no current code state. | not-applicable | Correct non-claim. |

## Findings

- `C05`/`C06`: the strongest contradiction. The page asserts current Remote UI
  pages are English and simultaneously says the language decision is
  unverified. The shipped Remote UI is Chinese (`lang="zh-CN"`, Chinese nav,
  Chinese browser-test titles). The same stale "current English" claim appears
  in `content-remote.md` and `remote-ui.md`, so this is a page-family drift, not
  a one-line typo.
- `C03`/`C10`/`C11`: the shared vocabulary and the `protected`/`expired`
  definitions are target design, not implemented state. Current local state
  names are `unconfigured/in_progress/protected/attention/pending_verification/
  self-hosted`, and expiry maps to `attention`, not a separate `expired` state.
- `C04`, `C08`, `C09`: local Chinese-first, linked copy tables, no Remote help
  link, and no verified state without a snapshot are all code-consistent.
- Design/implementation conflict: the target content contract says both
  surfaces share semantic keys, but neither surface has an i18n catalog and the
  two surfaces use different hardcoded words. The owner must decide whether the
  current code or the design vocabulary is authoritative.
- No broken Markdown links.

## Dependencies

- `content-local.md` and `content-remote.md` exist and are linked.
- The local state model lives in `src/change_harness/hosts/protection.py`; the
  Remote copy lives in `services/control-plane/src/control_plane/remote_ui/assets.py`.

## Proposed disposition

- `drift_type`: sync-drift
- `design_disposition`: evaluate-design
- `repair_target`: both
- `owner_decision`: yes
- Next action: owner chooses Remote language (and whether to add an i18n key
  layer). At minimum, correct the false "current pages are English" sentence,
  remove the internal contradiction, and either implement the target vocabulary
  (`configured/verified/expired/unavailable`) or label it explicitly as a
  target vocabulary. Reconcile the target `protected`/`expired` definitions
  with `derive_state`.
