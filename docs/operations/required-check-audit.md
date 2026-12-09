# Required-check audit (#672)

Status: **read-only audit**. The tool described here does not write a ruleset,
call GitHub, change a pin, or authorize a merge. It reports whether an exported
GitHub ruleset or branch-protection JSON makes the verdict/root-approval check a
real required check.

Issue #672 recorded that the reference `main protection` ruleset did not require
the C0 verdict/root-approval check and still allowed an `always` bypass. The
issue was closed by the Phase 0 documentation index, not by a live ruleset
change. The enforcement gap is still measurable; this page records what must be
true before PPTForge runs in enforce mode and how to audit the snapshot offline.

## What must be true before PPTForge enforce

The audit tool checks the first three items. The remaining items stay manual
or belong to the separate activation checklist in
[PPTForge pilot activation](pptforge-pilot.md).

1. **Active enforcement.** The ruleset targets the protected branch with
   `enforcement: "active"`. Classic branch protection instead needs
   `enforce_admins.enabled: true`.
2. **The verdict is required and App-bound.** Required status checks include
   `change-harness/verdict`, produced by the per-deployment adjudicator App. When
   `--expected-app NAME/ID` is supplied, the verdict entry must carry that
   `integration_id`/`app_id`; a missing binding fails the audit.
3. **The root-approval check is required when the deployment emits one.** Pass
   `--required change-harness/root-approval` (the alias `root-approval` is also
   accepted) when a separate root-approval check exists. It must be present and
   carry the expected App binding. A deployment that does not emit a separate
   check still needs the verdict to evaluate C0 root approval.
4. **No standing bypass.** Any `bypass_actors` entry fails the audit. A
   `bypass_mode` of `always` or `pull_request` can skip required checks, and an
   offline snapshot cannot prove that an incident record exists. Break-glass is a
   recorded incident, not a permanent actor in the ruleset.
5. **No empty, duplicate, pending, or neutral-only checks.** Unknown or blank
   names, duplicate contexts, incomplete status, and non-`success` conclusions
   fail closed. A ruleset with no required status checks fails.
6. **PPTForge-specific checks remain as reviewed.** The `quality (3.11)`,
   `quality (3.12)`, and `quality (3.13)` matrix, and the exact observed
   `base-ref` check name, stay required. `render-preview` stays advisory, the
   hidden suite stays disabled, force-push and deletion stay blocked, and linear
   history plus a pull request remain required.
7. **Auto-merge and the merge queue are enabled.** The author agent enables
   auto-merge after the required checks exist; only the merger App merges. The
   audit tool does not inspect merge-queue rules.
8. **C0 root approval stays outside the auto-merge path.** A C0 change never
   merges through the verdict alone. The root principal remains the only
   break-glass actor, and every use is recorded.

Do not guess a reusable-workflow check name. Run the caller once, record the
exact name GitHub reports, and use that observed name in the ruleset. The audit
tool can require any additional name with `--required NAME`; it does not derive
workflow check names.

## Live blockers measured on 2026-12-09

`GET /repos/Agentic-Harness-Stack/change-harness/rulesets/27826412` returned the
reference `main protection` ruleset:

- `enforcement: active`, target `branch`, condition `~DEFAULT_BRANCH`;
- required status checks: `test`, `test-311`, `ledger-integrity`, all with
  `integration_id: 15368` (GitHub Actions);
- `change-harness/verdict`: **not required**;
- root-approval check: **not required**;
- `bypass_actors`: **User 206904126, `bypass_mode: always`**;
- no `merge_queue` rule;
- `required_approving_review_count: 0`;
- `strict_required_status_checks_policy: false`.

The classic branch-protection endpoint returns `404 Branch not protected`; this
repository uses rulesets only. The reference ruleset therefore still fails the
audit and must not be cited as evidence that #672 is enforced. Any change that
adds the required checks, removes the bypass, or enables the merge queue is a
C0/ruleset change with its own root approval; this tool never makes that change.

## Tool contract

```bash
python3 tools/required_check_audit.py \
  --ruleset main-protection.json \
  --required test \
  --required change-harness/root-approval \
  --expected-app change-harness-adjudicator/123456 \
  --json
```

Arguments:

| Argument | Meaning |
|---|---|
| `--ruleset PATH` | GitHub ruleset detail JSON or classic branch-protection JSON, already exported to disk. Missing, empty, unreadable, or malformed input fails closed. |
| `--required NAME` | Additional check that must be present. Repeatable. `change-harness/verdict` is always required. `change-harness/root-approval` (or `root-approval`) configures the optional root-approval check. |
| `--expected-app NAME/ID` | App binding for the verdict and root-approval checks. `ID` is the GitHub App `integration_id`/`app_id`. The name is checked only when the input carries App name or slug metadata; GitHub rulesets normally carry only the ID. |
| `--json` | Emit the deterministic JSON report instead of text. |

Exit codes are `0` for a passing audit, `1` for a failed audit (including
malformed or missing input), and `2` for command-line usage errors. The JSON
report is emitted on both pass and failure. It contains no absolute paths,
timestamps, environment values, or secrets, and its keys, check lists, and error
lists are sorted for stable replay.

Required-check entries may carry optional `status`, `conclusion`, and `state`
fields when the snapshot includes observed check results. The audit accepts only
`status: completed` and `conclusion`/`state: success`; `pending`, `neutral`,
`skipped`, and other non-success values fail. Plain ruleset JSON from GitHub has
no status fields, so the audit checks configuration there rather than pretending
to prove a runtime result.

## The audit is not a ruleset writer

This tool is evidence only, in the same class as the other read-only
`tools/` audits:

- it makes no network request and calls no GitHub API;
- it writes no ruleset, workflow, pin, policy, or branch-protection state;
- it reads no token, private key, or secret;
- it does not decide admission and does not replace the verdict, the root, or
  the ledger;
- it cannot prove that the exported snapshot matches the live repository at
  merge time, so re-export and re-run it before relying on the result.

Applying a fix is a separate reviewed C0 change. Add the check to the ruleset,
pin the emitting App, remove the standing bypass, and record the evidence; then
re-run this audit against the fresh export.

## Tests

```bash
PYTHONPATH=src .venv/bin/python -m unittest tests.test_required_check_audit -q
```

The tests cover a complete ruleset, missing verdict and root-approval checks,
wrong or missing App bindings, bypass actors, missing enforcement, malformed and
empty input, duplicate names, pending/neutral checks, branch-protection input,
and a deterministic path-free JSON report. See
[`tests/test_required_check_audit.py`](../../tests/test_required_check_audit.py).
