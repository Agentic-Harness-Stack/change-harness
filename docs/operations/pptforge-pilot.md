# PPTForge pilot activation

Status: **not live**. This page is the activation checklist for the PPTForge
pilot. Final target: the first live PPTForge PR runs the final policy at **R0**,
then R1/R2/R3 canaries; no first live R3 without explicit risk acceptance
(ADR 0042). The base-ref reusable workflow and the PPTForge caller are still
templates; nothing here runs until a maintainer performs the reviewed changes
below. No check is required, no auto-merge is configured, and no R3 claim is
made by this document.

Scope: the GitHub path for PPTForge, with the repository's existing
`quality (3.11/3.12/3.13)` matrix preserved, a trusted `base-ref` job added, and
the `change-harness/verdict` check as the merge authority. `render-preview`
stays advisory. The trust model is in
[Host Adapters and Control Plane](../design/host-adapters.md) and
[`adapters/github/README.md`](../../adapters/github/README.md).

## Preconditions

- A full 40-character audited Change Harness commit exists. Never pin a branch,
  tag, or short SHA.
- PPTForge's base branch owns the tests and test configuration the pilot will
  trust. The base commit must expose a `test`/`dev` extra or a
  `requirements-dev.txt`/`requirements-test.txt`/`requirements.txt`, or the
  runner image must preinstall the test dependencies.
- The PPTForge root kit is reviewed: root, review policy, three reviewer seats,
  standing grant, and `root/verification.json`. The provider document must say
  `provider: base-ref`, `command: python -m pytest`,
  `workflow: .github/workflows/base-ref.yml`, and `hidden_suite: disabled`.
- Reviewer identities, App ids, and keys are provisioned outside this repository.
  No private key, token, password, or secret value belongs in the PPTForge tree,
  the base-ref workflow, the caller, or an agent context.

The example inputs are
[`examples/pptforge/change-harness.yaml`](../../examples/pptforge/change-harness.yaml)
and [`examples/pptforge/profiles/r3.json`](../../examples/pptforge/profiles/r3.json).
They are copyable templates, not live configuration. They show the R3 target;
the first R0 canary uses an R0 ceiling and is raised only by a reviewed policy
change after its evidence exists.

## Activation checklist

### 1. Publish the harness workflow commit

- [ ] Copy `adapters/github/base-ref.yml` to the harness repository's
      `.github/workflows/base-ref.yml` in a separate reviewed change. This is a
      workflow change: it alters the workflow digest and needs the corresponding
      root-owned pin update in the same change.
- [ ] Audit the resulting harness commit and record its full 40-character SHA.
- [ ] Confirm the workflow requests `contents: read` only, declares no secrets,
      creates no GitHub App check, and publishes advisory evidence only.

### 2. Pin the PPTForge caller

- [ ] Copy `adapters/github/pptforge-caller.yml` to PPTForge's
      `.github/workflows/base-ref.yml`.
- [ ] Replace the forty-zero placeholder with the audited full harness commit
      SHA. Do not use `@main`, a tag, or a short SHA.
- [ ] Keep `pull_request_target`: GitHub loads the caller from PPTForge's base
      branch, so a pull request cannot edit the caller or choose another
      reusable workflow.
- [ ] Confirm the caller passes `base-ref`, `head-sha`, and the literal trusted
      `test-command: python -m pytest`. Never interpolate pull request data into
      the command.
- [ ] Confirm the caller and the reusable workflow add no secrets, no
      `secrets: inherit`, no App credential, and no check or attestation write
      permission.

### 3. Confirm base-owned test metadata

- [ ] On the PPTForge base branch, confirm the dependency metadata the reusable
      workflow reads exists. The workflow installs only base-owned metadata and
      never installs or builds the head package.
- [ ] Confirm the head code is reached through `PYTHONPATH` and that the base
      overlay replaces `tests/`, `profiles/`, `change-harness.yaml`,
      `pytest.ini`, `tox.ini`, `setup.cfg`, and `conftest.py`. The base copy is
      re-applied after dependency installation, and the head pytest table in
      `pyproject.toml` is neutralized.
- [ ] Run the local preflight described in [Local evidence](#local-evidence)
      against a representative base/head pair before changing the ruleset.

### 4. Required checks

Configure the ruleset to require exactly the checks the repository produces:

- [ ] `quality (3.11)`, `quality (3.12)`, and `quality (3.13)` from the existing
      PPTForge matrix.
- [ ] The check produced by the `base-ref` caller job. Confirm the exact name
      GitHub reports for the reusable workflow before making it required; do not
      guess it from the workflow file.
- [ ] `change-harness/verdict`, pinned to the adjudicator App id.
- [ ] Keep `render-preview` advisory. Do not make it required.
- [ ] Require a pull request and linear history; block force-push and deletion.
- [ ] Keep the root principal as the only break-glass bypass actor; do not add an
      App bypass actor.

### 5. Auto-merge

- [ ] Enable repository auto-merge and, if the repository uses it, the merge
      queue.
- [ ] The author agent enables auto-merge or enqueues the pull request after the
      required checks exist. The merger identity performs the merge. R3 is never
      a manual merge click.
- [ ] Do not rely on auto-merge for R1/R2/R3 until the first R0 PR has merged
      through this path and the ledger shows `CONSUMED` then `MERGED`.

## First R0 PR

Open a docs-only pull request and verify the whole path:

1. The `quality` matrix, `base-ref`, and `change-harness/verdict` checks appear.
2. `base-ref` runs the base tests against the head code and publishes
   `base-ref-result`. Its summary is advisory evidence; the verdict is the
   authority.
3. The verdict reports success only when the policy, tests, and evidence agree.
4. Auto-merge queues the pull request and the merger identity merges it.
5. The ledger records `CONSUMED` and then `MERGED` with the expected head and
   tree bindings.

If any item is false, stop and apply [Rollback](#rollback). Do not describe the
pilot as active.

## R1, R2, R3, and C1

- **R1** is a tests-only change. It must still pass the base overlay, the full
  quality matrix, and the verdict. A pull request that weakens or deletes a test
  cannot remove the base-owned copy; base-ref runs the base test.
- **R2** is an ordinary source change. It keeps the full phase set and must
  produce the same check and ledger evidence as R1.
- **R3** is release, deploy, infrastructure, or another high-risk path. It
  requires the R3 profile, the merge queue, and the full evidence set; it is
  never merged by a human click while the pilot is active.
- **C1** is not a risk class in this policy. A change labelled `C1` must be
  refused or escalated by the root, never treated as R1. Treat any `C1` mapping
  as a policy defect. If an external plan uses `C1` as a checkpoint name, map it
  to a real R0-R3 class before classification; it is not a risk label here.
- **C0** is root approval. It never auto-merges. See the counterexample below.

Run the canaries in order: first R0, then R1, then R2. Do not jump to R3 on the
strength of a docs-only canary.

## C0 counterexample

Open a pull request that touches a C0 path, for example `root/**` or
`.github/workflows/**`:

- The verdict must fail or return `action_required` with a specific C0/root
  reason, not a generic error.
- No permit is consumed and no merge occurs, even if the base-ref tests pass.
- Close the pull request and delete its branch. Record the rejection reason with
  the other evidence; do not merge it through a bypass.

## Break-glass

Break-glass is an incident, not a normal path.

- Only the root principal may bypass the ruleset.
- A root-signed, time-bounded waiver or an admin bypass must record the reason,
  the expiry, the affected pull request, and the approver.
- An App outage or a missing verdict is blocking. Do not merge by disabling the
  required check silently.
- Never edit base-owned tests, the caller, or the workflow pin to make a change
  pass.
- Restore the required checks and the normal verdict path immediately after the
  incident, and keep the audit record.

## Evidence

Retain, redacted where needed:

| Evidence | What it proves |
|---|---|
| Harness commit SHA and PPTForge caller diff | Which workflow and pin ran |
| Workflow run ids and conclusions | `quality`, `base-ref`, and `verdict` outcomes |
| Check-run ids, names, conclusions, and App | Required-check identity and verdict authority |
| `base-ref-result` summary artifact | Base/head inputs, command, and advisory result |
| `tools/base_ref_sandbox.py --json` report | Local reproduction of the overlay, digests, and exit code |
| Ledger `CONSUMED`/`MERGED` sequence and tree binding | Permit consumption and exact merged tree |
| Rejection reason for the C0 counterexample | Fail-closed behaviour |

The local sandbox is evidence only. It makes no network calls, forwards no
secrets, installs nothing, and removes its temporary workspace, but it does not
isolate the test command at the OS level and it does not authorize a merge.
Install the test dependencies in the interpreter that runs the sandbox first.

## Local evidence

Run the harness tests and a representative local preflight:

```bash
PYTHONPATH=src .venv/bin/python -m unittest tests.test_base_ref_sandbox -q

python tools/base_ref_sandbox.py \
  --base /path/to/pptforge-base \
  --head /path/to/pptforge-head \
  --test-command "python -m pytest" \
  --policy /path/to/root/verification.json \
  --json
```

Use `--require-pass` in a gate when a non-zero exit must block. A SHA pair may be
used instead of directories with `--repo /path/to/local/checkout`; resolution is
local only.

## Rollback

1. Stop auto-merge and the merge queue for the pilot. Do not merge anything new
   while the rollback is in progress.
2. If `base-ref` is the failing check, remove it from the required checks in a
   reviewed ruleset change and restore the previous required-check set. Keep
   `change-harness/verdict` blocking unless the incident is the verdict path
   itself.
3. Revert the PPTForge caller to its previous state. The reusable workflow stays
   a harness template until it is deliberately re-activated.
4. Set the consumer to `mode: shadow` and `autonomy: R0` while the incident is
   open. Keep the verdict advisory; do not delete the evidence.
5. If the pin or a key is implicated, revoke the pin and rotate the affected
   App/evidence/permit material through the root process.
6. Record the rollback reason, the affected runs, the restored ruleset, and the
   checks re-verified after rollback.

## Remaining activation steps

This page documents the plan only. Still required before any live claim:

- the harness-owned `.github/workflows/base-ref.yml` does not exist at this
  HEAD; the file in `adapters/github/` is a template;
- the PPTForge caller still carries the placeholder SHA and is not in PPTForge;
- no required check, auto-merge, ruleset, or App change has been made;
- no R0, R1, R2, or R3 canary has run for PPTForge;
- `root/verification.json`, the root-signed registry, and the standing grant are
  not in place for PPTForge.

Until those steps are complete and evidenced, the pilot is **not live**.
