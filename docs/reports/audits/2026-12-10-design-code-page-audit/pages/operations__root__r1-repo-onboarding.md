# Page audit: docs/operations/root/r1-repo-onboarding.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main; ledger base `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`)
Lifecycle: target runbook (design-partner repo onboarding; not live)
Audit state: code-verified
Doc reader: Page Auditor (wave 2-1)
Code verifier: Page Auditor (wave 2-1)

This page is new since the ledger base. No ledger, source, or existing doc was edited.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **target runbook**, 2026-12-14. It prepares a design-partner repo for path B; it does not authorize a live merge or contain secret values." (L3-L4) | status | current | page contains placeholders only; no execution evidence | verified | none |
| C02 | Related links: R1 plan, R1 checklist, Phase 0 spec, live decision, public profile (L6-L10) | dependency | current | all five paths exist | verified | none |
| C03 | Fill-in inputs: repo, branch, operator, reviewer seat, evidence producers, rollback owner, App installation (L14-L22) | plan | target | all values are placeholders; no repo/seat/App identified | not-found | Inputs unfilled. |
| C04 | "No private key, passphrase, token, or secret value is recorded here." (L24) | security | current | page contains only `<...>` placeholders; no secret values | verified | none |
| C05 | Prerequisites: Phase 0 gates passed; Standard 2-of-3 root ceremony; C0 drill; protected branch and real reviewer; operator can disable the check (L28-L31) | plan | target | no Phase 0 transcript, root ceremony, C0 drill, or protected design-partner repo | not-found | None met. |
| C06 | Minimum App permissions (target): contents read (write only if merger must land); checks write; pull requests read; metadata read; actions read; merge queue only if used (L37-L44) | design | target | `root/apps.yaml` separates adjudicator (`checks: write`, `contents: read`, `pull_requests: read`) and merger (`actions: read`, `contents: write`, `pull_requests: write`); `docs/design/permits/merger-identity.md:10-22` | contradicted | The list conflates the two identities and understates the merger's `pull_requests: write`. |
| C07 | "Do not grant admin bypass. Regulated deployments should use a BYO App or a consumer-controlled merger; the Managed App is a separate vendor trust domain." (L46-L47) | design/security | target | live main ruleset still has a User `always` bypass; design separation is in `docs/design/permits/merger-identity.md` and `docs/design/adoption/provisioning-and-onboarding.md:35` | verified | Target rule is correct; current live bypass is a separate gap. |
| C08 | Secrets/config names: `CHANGE_HARNESS_LEDGER_KEY_FILE` / `CHANGE_HARNESS_LEDGER_PASSPHRASE`; `GH_LEDGER_SIGNING_KEY` / `GH_LEDGER_KEY_ID` (L53-L54) | config | current | `CHANGE_HARNESS_LEDGER_PASSPHRASE`, `GH_LEDGER_SIGNING_KEY`, `GH_LEDGER_KEY_ID` are read (`cli/main.py:1897`; `gate/github/merge_pr.mjs:452-453`); `CHANGE_HARNESS_LEDGER_KEY_FILE` is not read anywhere (grep) | contradicted | Use `--ledger-key-file`/`--key-file` or add env support. |
| C09 | "The ledger key is separate from the root. The signer public key is root-pinned before enforce; partial key configuration refuses." (L59-L60) | behavior/security | current/target | separate key true; partial config refuses (`merge_pr.mjs:454-457`; `scripts/ledger_record.py:83-90`); root-pin absent (`design-contract.md:1077`) | contradicted | Wording mixes current refusal with target root-pin; label the root-pin as target. |
| C10 | Evidence producers: CI test report (claimed/observed until verifier re-executes), security scan, verifier provenance/isolated result, policy decision, reviewer attestation; required type must be `verified`; claimed/raw never satisfies (L64-L72) | design | current | `docs/design/design-contract.md:401-415`; `scripts/trusted_evidence.py:566-610`; evidence tests | verified | none |
| C11 | Rollout: observe (non-required, produce evidence, no merge block); shadow (compare, record false allow/deny, freeze drill); enforce (require `change-harness/verdict`, block without R1 permit, bind candidate tree/evidence/seat) (L78-L97) | plan | target | live ceiling R0-only; no R1 observe/shadow/enforce | not-found | Not executed. |
| C12 | Rollback: disable check, freeze issuance/consumption, preserve ledger/receipts, root-signed unfreeze/reissue after incident review (L101-L105) | plan | target | no rollback drill or root-signed unfreeze implementation | not-found | Not implemented. |
| C13 | Acceptance: one real R1 landing with replayable receipt; one blocked adversarial case; required check blocks unauthorized merge; freeze/disable/rollback drill passes; no secret in repo/logs/agent context; R2/R3/C0 not enabled (L109-L114) | plan | target | none met; live R0 only; no design-partner landing | not-found | Acceptance is future work. |
| C14 | "merge queue: use only if the target branch uses it" (L44) | design | target | merge queue is target and currently refused (`docs/design/permits/merger-identity.md:61`); candidate-tree model exists | verified | Target-only. |

## Findings

- `C06`: the permission table is not safe as written. It combines the adjudicator's `checks: write` with the merger's `contents: write` and says `pull requests: read`, while the canonical merger identity requires `pull_requests: write` (`docs/design/permits/merger-identity.md:10-22`, `root/apps.yaml`). Split the table by App identity; otherwise a deployment can create one over-privileged App or a merger that cannot merge.
- `C08`: `CHANGE_HARNESS_LEDGER_KEY_FILE` is documented but never read. The CLI accepts `--ledger-key-file` and reads `CHANGE_HARNESS_LEDGER_PASSPHRASE`; only `/key-file` is missing from code. Either document the CLI flag or add the env var.
- `C09`: "the signer public key is root-pinned before enforce" is target, not current. The ledger signing key is separate and partial configuration refuses, but the trusted key is not root-pinned and the workflows do not pass ledger key material.
- `C07`: the "no admin bypass" rule is correct, but the live main ruleset still has a User `always` bypass. This is a current deployment gap, not a page error.
- `C11`-`C13`: the entire observe/shadow/enforce and acceptance path is future work. The page correctly labels the runbook target.

## Proposed disposition

- `drift_type`: sync-drift (App permission table and ledger env name) plus valid-unimplemented runbook steps.
- `design_disposition`: update-doc and fix-implementation; keep the runbook.
- `repair_target`: both.
- `owner_decision`: yes — correct the per-App permission table, choose the ledger key env/flag, remove the live ruleset bypass, and name the repo/trustees/seats/operator.
- Next action: split App permissions by adjudicator vs merger; replace or implement `CHANGE_HARNESS_LEDGER_KEY_FILE`; mark root-pin as target; do not run the runbook until Phase 0 and the root ceremony pass.

## Post-merge revalidation 2026-12-17

Basis: current main `5d98d0fd` in `/tmp/kilo/ch-wave3`; re-read the updated
runbook, `root/apps.yaml`, `design/permits/merger-identity.md`, `cli/main.py`,
`admission_cli.py`, `gate/github/merge_pr.mjs`, `verification/ledger.py`,
`docs/status.md`, `current-todo.md`, and `design-contract.md`; ran targeted unit
tests (34 OK across C0 approval/helper/validator/setup/demo). No
source/doc/ledger edits.

### Fixed claims

- `C08` fixed: the page now documents
  `ch consume --ledger-key-file <path>` + `CHANGE_HARNESS_LEDGER_PASSPHRASE`
  (`r1-repo-onboarding.md:56-58`); the CLI supports `--ledger-key-file`
  (`cli/main.py:114-117,1934-1935`; `admission_cli.py:639`), and the unread
  `CHANGE_HARNESS_LEDGER_KEY_FILE` name is gone from the page (no code/docs
  reference remains). `GH_LEDGER_SIGNING_KEY`/`GH_LEDGER_KEY_ID` remain read
  (`gate/github/merge_pr.mjs:967-968`) and partial pair configuration refuses
  (`:969-971`).
- Doc updated with tests-only/docs scope/residual risk (`:6-7`), ruleset
  evidence acceptance (`:122-123`), and delegated-key custody wording
  (`:125-126`); C01-C05/C07/C10/C11-C14 remain verified/target as reported.

### Remaining contradictions

- `C06` still contradicted: the permission table `:40-47` still conflates
  adjudicator and merger and says `pull requests: read`; canonical identities:
  adjudicator `checks: write`, `contents: read`, `pull_requests: read`
  (`root/apps.yaml:8-13`); merger `actions: read`, `checks: read`,
  `contents: write`, `pull_requests: write` (`root/apps.yaml:25-31`;
  `merger-identity.md:14-22`). Split the table per App identity.
- `C09` still mixes current/target: the root-pin claim (`:68-71`) remains
  target, not current — `current-todo.md:59` says root-pinned ledger key
  pending; `verification/ledger.py:552` says root-pinned key is a follow-up;
  workflows pass no ledger key. Partial-key refusal is current
  (`merge_pr.mjs:969-971`; `scripts/ledger_record.py`), so label root-pin
  explicitly target.
- `C07` live bypass gap remains: page rule "Do not grant admin bypass" is
  target; `docs/status.md:46` says the User `always` bypass remains and
  `current-todo.md:87-88` records ruleset removal as pending.
- Target prerequisites/rollout/enforce/rollback/acceptance (`:29-36,85-127`)
  remain unmet: no root ceremony/C0 drill, no R1 observe/shadow/enforce, no
  real landing; inputs `:17-26` are placeholders.

### Eligibility and owner decisions

- Move from `blocked-decision` to `design-judged`: **no** — remaining includes
  doc contradictions (C06/C09 wording) and owner decisions (name
  repo/branch/operator/reviewer/producers/rollback owner/App installation;
  remove the live ruleset bypass), not only target/deferred.
- Owner decisions: doc owner splits the per-App permission table and marks
  root-pin as target; product/root/admission name the path-B inputs and choose
  repo/trustees/seats; repository owner authorizes removal of the `always`
  bypass only under the D1 staged sequence.

### Close verdict

- `blocked-decision` (remains open): fix C06/C09 and name owner inputs/bypass
  decision; not eligible for design-judged close.
