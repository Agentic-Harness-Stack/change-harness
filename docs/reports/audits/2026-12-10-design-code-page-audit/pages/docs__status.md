# Structural audit: docs/status.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical (H1 status log)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; banner compared with `docs/README.md` and
`docs/program-status.md`; current ruleset status cross-checked read-only.

Labeling: **banner correct; body/label use mixed**. L1-3 is an explicit
historical banner: "Historical H1 status: program-status.md is the current status
source. This file predates ADR 0040-0044 and must not be read as a live-
enforcement claim." However the body retains present-tense "Current goal",
"Required verdict and auto-merge are active", and a "How to update" section.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Historical H1 status: program-status.md is the current status source. This file predates ADR 0040-0044 and must not be read as a live-enforcement claim..." (L1-3) | lifecycle/status | historical | `docs/README.md:3` says the same; `docs/program-status.md` is canonical. | verified | Banner is explicit and correctly defers. |
| C02 | "Current goal: H1: Stable v0.1 hardening" and the verifier split/P0 hardening narrative (L7-13). | status/goal | historical H1 | H1-era record; predates ADR 0040-0044. | historical | "Current" is H1-current, not current program status; banner supplies context. |
| C03 | "P0 hardening is complete" and the P0 hardening list: rename bypass, pagination, head/base/fork checks, isolated tests, signed report (L13-21). | status/completion | historical | H1-era completion record; not re-verified here. | historical | Retains H1 decision value. |
| C04 | "Required verdict and auto-merge are active" (L46) and related smoke log entries (e.g., L69, L75, L101-103). | live-control/status | current body claim | Current `docs/program-status.md:7-10` and `r1-readiness.md:42` say the ruleset requires only `test`, `test-311`, `ledger-integrity`, with no verdict/root check; #672 closed without the control. | **stale/contradicted for current enforcement** | The banner says not to read it as live enforcement, but the body does not date/freeze the claim. |
| C05 | Decisions: R0-only auto-merge preview; R1-R3 rejected pending quorum/attestation; solo 1-of-1 root; private repo; A1 cosign; C0 requires root, agents never auto-merge gate/policy (L48-54). | authority/decision | historical | H1-era decisions; current authority is ADR 0040/R0-only preview. | historical | Correctly part of H1 history; not current policy text. |
| C06 | "How to update: change docs/plan.json ... run check_plan ... update this page when the current goal changes ... Every PR states Plan: <node-id>" (L56-61). | process/instruction | current instruction | This is a live update procedure inside a page labeled historical; it conflicts with the frozen-history purpose. | **obsolete current guidance** | Recommend removing/redirecting to `program-status.md`/`roadmap.md`. |
| C07 | Long smoke log (L63-158): P0 fixes, ledger/permit/OIDC/trusted-test/profile entries, "Required verdict and auto-merge are active", "Persistent ledger..." etc. | status/log | historical | H1 log; some entries are now superseded by ADR 0040 and the current ruleset. | historical / stale | The log is valuable as H1 history but not as current guidance. |

## Structural findings

- The top banner is explicit and satisfies the "not current enforcement" label
  requirement. The page is linked from `docs/README.md` as "Historical H1
  status".
- **Body conflict:** "Required verdict and auto-merge are active" (L46) is
  present-tense enforcement language that contradicts the current program-status
  record (ruleset requires only test/test-311/ledger-integrity; no verdict/root
  check; #672 closed without the control). The banner says it is historical, but
  the body is not dated/frozen.
- **Update instructions:** "How to update" (L56-61) is current guidance in a
  historical page. It should be removed or redirected; otherwise a reader could
  keep editing the H1 log as if it were the live status page.
- The "Current goal" and "Blockers" sections use present tense. They should be
  explicitly labeled "H1 snapshot" with a closing date to preserve decision value
  without presenting stale enforcement as current.
- No broken links. No external dependency is claimed.

## Dependencies

- `docs/program-status.md` and `docs/README.md` exist and establish the current
  status precedence.
- The page has no Markdown links to break.
- Current ruleset statements are corroborated by `r1-readiness.md` and the
  required-check audit.

## Disposition

**update-label.** Keep the H1 history, but freeze and date the body, add a
"superseded; do not update" note, and remove/redirect the "How to update"
section. Do not archive: the H1 hardening log and the decisions have decision
value, and `docs/README.md` links it as historical status.

## Current-main revalidation 2026-12-10T16:00Z

- Revalidated at `dd7ea5e3d7a1f0a8fa4ae17d8db1d29ce3d45c14` (`HEAD` =
  `origin/main`); audit base remains `2420fd8`. The page is unchanged since the
  base. No source page was edited.
- Live checks (read-only): live `main protection` ruleset `27826412`;
  `allow_auto_merge` repository setting; `ledger` branch/ruleset; issue `#672`;
  `docs/plan.json`; `scripts/check_plan.py`; `docs/design/admission/role-contract.md`.

| Claim | Disposition at `dd7ea5e3` | Current evidence |
|---|---|---|
| C01 historical banner: `program-status.md` is canonical; this file predates ADR 0040-0044 and is not a live-enforcement claim (L1-3) | **verified** | `docs/README.md:3` says the same; `docs/program-status.md` is canonical. The banner correctly limits the page. |
| C02 "Current goal: H1: Stable v0.1 hardening" and verifier split/P0 narrative (L7-13) | **historical** | H1-era record, not current program status. The banner supplies the date/context; no re-verification of every H1 statement is needed. |
| C03 "P0 hardening is complete" and the P0 list (L13-21) | **historical** | H1 completion record. Not a current-enforcement claim; the live reference gate still lacks the verdict/root check. |
| C04 "Required verdict and auto-merge are active" (L46; related log lines L69, L75, L101-103) | **stale/contradicted for current enforcement** | Live ruleset requires only `test`, `test-311`, `ledger-integrity`; `change-harness/verdict` is not required, User 206904126 has an `always` bypass, and #672 was closed without the control. `allow_auto_merge` is also `false` on the repository. The banner makes this historical, but the body remains present-tense. |
| C05 decisions: R0-only auto-merge preview; R1-R3 rejected; solo 1-of-1 root; private repo; A1 cosign; C0 requires root; agents never auto-merge gate/policy (L48-54) | **historical; current-state parts verified** | `root/authority.yaml` still declares R0 current/1-of-1; repository is private; `root/trustees.yaml` threshold 1. These are H1 decisions, not a live-enforcement claim. |
| C06 "How to update: change docs/plan.json ... update this page ... every PR states Plan: <node-id>" (L56-61) | **obsolete current guidance** | `docs/plan.json` and `scripts/check_plan.py` exist, but "update this page when the current goal changes" conflicts with the historical banner and the canonical `program-status.md`. Remove or redirect to `program-status.md`/`roadmap.md`. |
| C07 long smoke log (L63-158) | **historical; some entries superseded** | H1 log is useful as history. Entries claiming required verdict/auto-merge are superseded by the live ruleset; the ledger branch and its protection still exist (`ledger` branch, ruleset `27869340`), but that does not make the H1 enforcement statements current. |

### Findings

- The banner is correct and sufficient for a historical page, but the body keeps
  present-tense enforcement language ("Required verdict and auto-merge are
  active", "Current goal", "How to update"). This is the same stale-label issue
  the base report recorded; nothing in the current-main diff fixes it.
- No broken Markdown links: this page has no Markdown links. Its plain-text paths
  `docs/plan.json`, `scripts/check_plan.py`, and
  `docs/design/admission/role-contract.md` all exist.
- The live ruleset and repository `allow_auto_merge: false` are the strongest
  current-state contradictions to C04. The page should be frozen/dated and its
  update instructions removed or redirected; that is a doc-owner action, not an
  owner-policy change.

**Disposition:** keep as historical, but `update-doc` to freeze/date the body
and remove/redirect "How to update". Owner decision: whether to keep the
present-tense body for decision value or mark every H1 section explicitly
superseded. No source page was modified.

## Repair applied 2026-12-11T02:28Z

H1 status and update instructions frozen; live ruleset truth corrected.
