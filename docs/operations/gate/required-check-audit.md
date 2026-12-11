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
[PPTForge pilot activation](../pilots/pptforge-pilot.md).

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
PYTHONPATH=src .venv/bin/python -m unittest tests.contract.ci.test_required_check_audit -q
```

The tests cover a complete ruleset, missing verdict and root-approval checks,
wrong or missing App bindings, bypass actors, missing enforcement, malformed and
empty input, duplicate names, pending/neutral checks, branch-protection input,
and a deterministic path-free JSON report. See
[`tests/test_required_check_audit.py`](../../../tests/contract/ci/test_required_check_audit.py).

## Offline ruleset plan generator (#672)

`tools/ruleset_plan.py` is the writer-shaped counterpart to the audit. It builds
a proposed GitHub ruleset payload, validates that payload by reusing the audit
module's parser and pure audit/App-binding helpers, prints the plan, and stops.
It never calls GitHub, never reads a token or private key, and never applies the
plan. Applying the output remains a separate reviewed C0 change.

The generated payload always:

- requires `change-harness/verdict` and `change-harness/root-approval`, whether
  or not they were named in `required_checks`;
- adds `integration_id` to every check that has an App binding in
  `required_apps` (the two mandatory checks included when bound);
- sets `bypass_actors` to an empty list; retaining an actor fails validation;
- sets `strict_required_status_checks_policy: true`;
- adds the `merge_queue`, `pull_request`, `required_linear_history`,
  `non_fast_forward`, and `deletion` rules;
- targets the configured branch with `enforcement: "active"`.

Validation fails closed before printing anything. A missing verdict or
root-approval check, an App binding mismatch, any bypass actor, a missing
merge-queue, pull-request, or linear-history rule, or a disabled strict policy
prints a `FAIL (CODE)` line on stderr and exits `1`. Command-line usage errors
still exit `2`.

### Input

Explicit arguments build a plan from scratch:

```bash
python3 tools/ruleset_plan.py \
  --required-check test \
  --required-check 'quality (3.11)' \
  --required-app change-harness/verdict=123456 \
  --required-app change-harness/root-approval=123456
```

`--input-json PATH` accepts either a plan-input object or an exported ruleset /
classic branch-protection snapshot:

```json
{
  "required_checks": ["test", "quality (3.11)"],
  "required_apps": {
    "change-harness/verdict": 123456,
    "change-harness/root-approval": 123456
  },
  "remove_bypass_actors": true,
  "merge_queue": true,
  "strict": true
}
```

```bash
python3 tools/ruleset_plan.py --input-json /tmp/plan-input.json
python3 tools/ruleset_plan.py --input-json /tmp/main-protection.json
```

When the input is an existing ruleset snapshot, its required check names and
`integration_id` bindings are carried into the plan, so observed names such as
the quality matrix and the exact `base-ref` check do not have to be guessed.
Bypass actors are dropped. `--required-check` and `--required-app` may add or
override entries on top of either input form. The flags `--keep-bypass-actors`,
`--no-merge-queue`, and `--no-strict` exist only to prove the fail-closed path;
using any of them exits `1` without a plan.

The repository does not commit the live ruleset export. Export the current
ruleset immediately before generating a plan, and treat a stale export as
untrusted. Output is deterministic JSON with sorted keys and contains no paths,
timestamps, environment values, tokens, or secrets.

### What remains for live application

This tool stops at the proposed payload. A live change still needs:

1. a fresh export of the current ruleset (for example
   `GET /repos/{owner}/{repo}/rulesets/{id}`) while the IDs and check names are
   still current;
2. review of the generated diff against the live ruleset, especially the App
   `integration_id` for the adjudicator that publishes
   `change-harness/verdict` and `change-harness/root-approval`;
3. root approval, because a ruleset change is C0; there is no admin or `always`
   bypass in the plan;
4. applying the payload through the reviewed GitHub API/UI path, not through
   this tool;
5. re-exporting the applied ruleset and re-running
   `tools/required_check_audit.py` with `--expected-app`, then recording that
   report as the #672 evidence.

The tests for the planner are:

```bash
PYTHONPATH=src .venv/bin/python -m unittest tests.contract.authority.test_ruleset_plan -q
```

They cover a plan that passes the audit, missing verdict and root-approval
checks, wrong and missing App bindings, retained bypass actors, missing merge
queue and strict policy, missing pull-request/linear-history rules,
deterministic output, CLI input forms, and path-free/no-secret output. See
[`tests/test_ruleset_plan.py`](../../../tests/contract/authority/test_ruleset_plan.py).

## Offline ruleset diff (#672)

`tools/ruleset_diff.py` is the review step between the live-snapshot audit and
the proposed plan. It reads two exported JSON documents and reports what would
change: required checks, App bindings, bypass actors, merge queue, strict
policy, and enforcement. It never calls GitHub, never reads a token or private
key, never writes a ruleset, and never applies the desired document.

```bash
python3 tools/ruleset_diff.py \
  --current main-protection.json \
  --desired main-protection-plan.json \
  --json
```

`--current` and `--desired` accept a ruleset detail export or classic
branch-protection JSON. `--desired` may also be a `ruleset_plan.py` input spec;
the diff renders it into a candidate ruleset without applying it. `--json`
emits a deterministic report with sorted keys and no paths, timestamps,
environment values, or secrets. Exit codes are `0` for a safe diff, `1` for an
unsafe diff or malformed/missing input, and `2` for command-line usage errors.

The report is safe only when the desired document still passes the audit. The
`unsafe` list fails closed on:

- `UNSAFE_REMOVE_VERDICT` and `UNSAFE_REMOVE_ROOT_APPROVAL` — a mandatory
  blocking check would disappear;
- `UNSAFE_ADD_BYPASS_ACTOR` and `UNSAFE_CHANGE_BYPASS_ACTOR` — a standing
  bypass would appear or become more permissive;
- `UNSAFE_STRICT_CHECKS_DISABLED` — strict required status checks would be
  turned off;
- `UNSAFE_MERGE_QUEUE_REMOVED` — the merge queue rule would be removed;
- `UNSAFE_ENFORCEMENT_INACTIVE` — active enforcement would regress;
- `UNSAFE_APP_BINDING_DRIFT` — the verdict/root-approval App binding would
  change or disappear.

The report also carries `added_checks`, `removed_checks`, `changed_checks`,
`apps`, `bypass_actors`, `merge_queue`, `strict_policy`, `enforcement`, and a
`desired_audit` block. Any diff is evidence for review only; applying the
desired payload is still a separate C0 change with root approval, followed by a
fresh export and `tools/required_check_audit.py --expected-app` run.

The tests are:

```bash
PYTHONPATH=src .venv/bin/python -m unittest tests.contract.authority.test_ruleset_diff -q
```

They cover a current ruleset that is missing the verdict/root-approval checks,
a desired plan that passes the audit, removal of the mandatory checks, added
bypass actors, App binding drift, disabled strict checks, a removed merge
queue, an enforcement regression, plan-spec desired input, malformed and missing
input, and deterministic path-free/no-secret output. See
[`tests/test_ruleset_diff.py`](../../../tests/contract/authority/test_ruleset_diff.py).

## Reviewed ruleset apply/rehearsal (#672)

`scripts/ops/ruleset_apply.py` is the reviewed rehearsal path between the diff and a
live C0 ruleset change. Checking and packaging are offline: those modes import
no HTTP client, read no token or private key, and never call GitHub. A live
write goes through the reviewed `GitHubRulesetAdapter` in
`scripts/ops/github_ruleset_adapter.py`, which is constructed only for an explicit
`--apply` with every required flag. `apply_ruleset()` itself never creates an
adapter, reads a token, or reads the environment.

### Check and package

```bash
python3 scripts/ops/ruleset_apply.py \
  --current main-protection.json \
  --desired main-protection-plan.json \
  --check --json

python3 scripts/ops/ruleset_apply.py \
  --current main-protection.json \
  --desired main-protection-plan.json \
  --package review-package.json
```

`--check` passes only when the desired document:

- requires `change-harness/verdict` and a root-approval check;
- binds both to the same positive adjudicator App `integration_id` (and to the
  expected App when `--expected-app NAME/ID` is supplied);
- keeps `strict_required_status_checks_policy: true` and the `merge_queue`
  rule;
- carries no `bypass_actors`;
- keeps `enforcement: active` and the current protected-branch conditions; and
- produces a diff with no `unsafe` finding and a passing desired audit.

Any missing or weakened item is a refusal, never a warning. Exit codes are `0`
for a passing check or package, `1` for an unsafe change or malformed/missing
input, and `2` for command-line usage errors or an offline apply refusal.

`build_apply_request(current, desired, confirm=True)` returns the deterministic
GitHub ruleset update body (`name`, `target`, `enforcement`, `conditions`,
`bypass_actors`, `rules`) after the same check passes. `confirm` must be exactly
`True`; any other value raises `CONFIRMATION_REQUIRED` before a write-shaped
request exists. Read-only export fields such as `id`, `source`, and timestamps
are dropped.

The review package is deterministic JSON with no paths, timestamps,
environment values, or secrets. It contains:

- `current_digest` and `desired_digest` — `sha256:` over each canonical
  writable ruleset body;
- `diff` and `audit` — the full offline reports;
- `request` — the `PUT` body a reviewed adapter would receive;
- `rollback` — the captured current body, its digest, and the rollback steps.

### Reviewed GitHub adapter

```bash
python3 scripts/ops/ruleset_apply.py \
  --current main-protection.json \
  --desired main-protection-plan.json \
  --apply --confirm \
  --github-repo owner/repo \
  --ruleset-id 27826412 \
  --token-env GH_RULESET_TOKEN
```

`--apply` refuses with `OFFLINE_ADAPTER_REQUIRED` unless `--github-repo`,
`--ruleset-id`, `--token-env`, and `--confirm` are all present. The token is
read only from the variable named by `--token-env`; a missing or empty variable
is `MISSING_TOKEN`. The command prints only request/result metadata (`method`,
`ruleset_id`, `url`, `status`, body digests); it never prints the token, never
places it in the URL, and never logs request headers.

`GitHubRulesetAdapter(transport=..., base_url=..., repo=..., ruleset_id=...,
token_provider=...)` exposes `get()` and `update(body)`. `get()` returns the
exported ruleset; `update(body)` sends the reviewed `PUT` and returns metadata.
Requests carry `Accept: application/vnd.github+json`,
`X-GitHub-Api-Version: 2022-11-28`, a change-harness `User-Agent`, and
`Authorization: Bearer <token>`. `429` and `5xx` responses retry with bounded
exponential backoff, honoring `Retry-After`; a 4xx fails closed without a
retry; timeouts and transport errors fail closed after the bounded retries. The
transport is injectable, so tests and rehearsals make no network call.

Programmatic callers can inject `GitHubRulesetAdapter` or any object with
`apply(request)` or `update_ruleset(request)` into `apply_ruleset()` or
`main(..., adapter=..., transport=...)`; without an explicit adapter both
refuse. Tests patch `socket` and `urllib.request.urlopen` to fail if anything
tries a network call.

### What remains for live application

1. Re-export the live ruleset and confirm its digest matches
   `current_digest`; treat a stale export as untrusted.
2. Obtain C0 root approval for the ruleset change. The plan contains no admin
   or `always` bypass.
3. Provision a token for the reviewed administration principal with repository
   ruleset write access, export it only in the variable passed to
   `--token-env`, and keep that variable out of shell history and CI logs.
4. Run the reviewed `--apply --confirm` command with `--github-repo` and
   `--ruleset-id`, then re-export and run
   `tools/required_check_audit.py --expected-app NAME/ID`; record that report
   as the #672 evidence.
5. Rehearse the rollback body in the review package before the change, and
   record the rollback evidence if it is ever used. A rollback is another
   reviewed C0 apply, not an unreviewed write.

The tests are:

```bash
PYTHONPATH=src .venv/bin/python -m unittest \
  tests.unit.hosts.test_github_ruleset_adapter \
  tests.contract.authority.test_ruleset_apply -q
```

They cover exact adapter URL/body/headers, `200`/`204` success, fail-closed
`4xx`, retried `429`/`5xx`, timeouts, missing token and confirmation, a safe
plan, an unsafe or weakened plan, no network calls, no token leakage, an
explicitly injected adapter, deterministic path-free/no-secret output, and the
review package's digests, diff, audit, and rollback plan. See
[`tests/test_github_ruleset_adapter.py`](../../../tests/unit/hosts/test_github_ruleset_adapter.py)
and [`tests/test_ruleset_apply.py`](../../../tests/contract/authority/test_ruleset_apply.py).
