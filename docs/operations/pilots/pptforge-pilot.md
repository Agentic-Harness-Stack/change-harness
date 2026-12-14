# PPTForge pilot activation

Status: **not live; this is the true-release gate.** `v0.3.2` is a consumer
setup preview, not a true release. Change Harness is not considered released
until the PPTForge deployment below is complete and the protection evidence is
recorded in [the v0.3 release gate](../../releases/v0.3.md). The product target
supports R3, and PPTForge has two truthful consumer tracks:

- the **R3 final-state track**, where a real R3 change (release, deploy,
  infrastructure, or another high-risk path) runs the final R3 policy; and
- the **Phase B R2 track**, where PPTForge has no effective R3 path and deploys
  an enforced R2 ceiling using the [Phase B kit](../../../examples/pptforge/phase-b/README.md)
  and the `ch policy calibrate` preview/plan workflow.

The R2 track is consumer policy, not a product limitation and not an R3 claim.
The 2026-12-09 plan set the first live PPTForge PR at R3; the 2026-12-10 owner
clarification allows the R2 deployment while keeping the release freeze until
PPTForge has a real R3 change live (ADR 0042).

The harness-owned base-ref reusable workflow is activated in this branch; the
PPTForge caller is still a template. Nothing here runs in PPTForge until a
maintainer merges and audits the harness commit, pins the caller, and performs
the reviewed changes below. No check is required, no auto-merge is configured,
and no R3 claim is made by this document.

Scope: the GitHub path for PPTForge, with the repository's existing
`quality (3.11/3.12/3.13)` matrix preserved, the trusted `base-ref` provider
wired through the caller, and the `change-harness/verdict` check as the merge
authority. `render-preview` stays advisory and is never a required check. The
hidden suite stays disabled. These properties hold on both tracks; the track
changes the consumer's risk ceiling and verification profile, not the gate
boundary. The trust model is in
[Host Adapters and Control Plane](../../design/hosts/host-adapters.md) and
[`templates/hosts/github/README.md`](../../../templates/hosts/github/README.md).

## Consumer tracks

### R2 Phase B track (no R3 path)

The [Phase B kit](../../../examples/pptforge/phase-b/README.md) is the supported
consumer-policy path when PPTForge truthfully has no R3 path. Its
`consumer.policy.json` sets `risk_ceiling: R2`, keeps `default_risk: C0`, files
`src/pptforge/**` at R2, `tests/**` at R1, and `.github/workflows/**`,
`root/**`, `policies/**`, and `ops/**` at C0. It lowers universal's R3 docs
entries to R0 with explicit `demotions`, so the effective policy has no R3
path. `ch policy calibrate` previews and can write `profile`, `risk_overrides`,
`demotions`, `risk_ceiling`, `default_risk: C0`, and additive `c0`; `packages`
and tier lists remain direct overlay fields the plan cannot express.

Run B1-B5 in the Phase B README. B5 deliberately exercises R0 docs, R1 tests,
and R2 source changes and must not open an R3 release/deploy/infrastructure
pull request. The R2 canary makes no R3 claim and does not lift the release
freeze.

### R3 final-state track

Use the R3 examples and the R3 activation flow below when PPTForge has a real
R3 change. Do not relabel the R2 kit or lower the R3 example and call it R3.

## Preconditions

Every item below is required before the first live pull request on either
track. Do not substitute a trial or advisory rollout.

- The per-deployment PPTForge root exists and is the only trust anchor; no
  factory root or another deployment's root is reused.
- Two separate per-deployment GitHub Apps are installed and authorized: an
  adjudicator App (`checks: write`, no `contents: write`) that publishes
  `change-harness/verdict`, and a merger App (`contents: write`, no
  `checks: write`) that performs the merge and writes the ledger. They never
  share credentials. The caller and the base-ref workflow are not the verdict
  producer.
- The root principal plus three user-owned reviewer seats (root + 3 user-owned
  reviewers) are registered. The three reviewers are independent principals with
  their own keys, model tokens, runners, and costs; no managed reviewer pool is
  part of the deployment. C0 changes require the root, not a reviewer quorum
  alone.
- A full 40-character audited Change Harness commit exists. Never pin a branch,
  tag, or short SHA.
- PPTForge's base branch owns the tests and test configuration the pilot will
  trust. The base commit must expose a `test`/`dev` extra or a
  `requirements-dev.txt`/`requirements-test.txt`/`requirements.txt`, or the
  runner image must preinstall the test dependencies.
- The PPTForge root kit is reviewed: root, review policy, the root plus three
  reviewer seats, standing grant, and `root/verification.json`. The root
  authority ceiling matches the chosen track (R2 Phase B or R3). The provider
  document must be a `change-harness/verification-provider/v0.1` document that
  says `provider: base-ref`, `command: python -m pytest`,
  `workflow: .github/workflows/base-ref.yml`, and `hidden_suite: disabled`.
  Base-ref is the trusted verification provider; hidden tests remain disabled.
- C0 root approval is wired and never auto-merges. Repository auto-merge and the
  merge queue are enabled for the declared ceiling (R2 or R3), and only the
  merger identity performs the merge.
- Only the root principal holds break-glass. The break-glass and rollback steps
  below are rehearsed before enforcement.
- Reviewer identities, App ids, and keys are provisioned outside this repository.
  No private key, token, password, or secret value belongs in the PPTForge tree,
  the base-ref workflow, the caller, or an agent context.

The R3 example inputs are
[`examples/pptforge/change-harness.yaml`](../../../examples/pptforge/change-harness.yaml)
and [`examples/pptforge/profiles/r3.json`](../../../examples/pptforge/profiles/r3.json).
They are copyable final-state templates, not live configuration. They show the
R3 enforce policy, the base-ref provider, the preserved quality matrix,
`render-preview` as advisory, and `hidden_suite: disabled`. The profile is a
`change-harness/verification-profile/v0.1` document with
`autonomy_ceiling: R3`, and the provider is a
`change-harness/verification-provider/v0.1` document. They are the inputs for a
real R3 change; they are not the Phase B R2 inputs. Do not copy these inputs
while lowering `mode` or `autonomy` and call the result R3; a consumer with no
R3 path uses the Phase B kit instead.

The R2 Phase B inputs are
[`examples/pptforge/change-harness.r2.yaml`](../../../examples/pptforge/change-harness.r2.yaml),
[`examples/pptforge/phase-b/consumer.policy.json`](../../../examples/pptforge/phase-b/consumer.policy.json),
[`examples/pptforge/profiles/r2.json`](../../../examples/pptforge/profiles/r2.json),
and the caller/ruleset/reviewer-plan files in the same kit. They are templates
with an R2 ceiling, no effective R3 path, and no live App ids or root keys.

## Guided root and reviewer setup

The tools already separate the human root ceremony from the mechanical steps.
Use a machine that is not the reviewer runner for the root key, and keep every
private key outside the PPTForge checkout.

### Root principal and offline key

1. Set the deployment root principal in `root/authority.yaml` and
   `root/trustees.yaml` (for the pilot, `human:ralf003`). Never use a factory or
   another deployment's principal.
2. Generate the root key. The cosign path is required for the lightweight
   policy bundle that `check_lightweight_trust.py` verifies:

   ```bash
   mkdir -p /secure/offline/pptforge
   cosign generate-key-pair --output-key-prefix /secure/offline/pptforge/root
   cp /secure/offline/pptforge/root.pub root/trustees.public.pem
   ```

   `ch root keygen` is the pure-Python alternative for a full/trust-policy tree
   or for a local registry rehearsal; it writes an encrypted JSON envelope and
   works with `ch root sign-doc`, `ch root sign-bundle`, and
   `ch root sign-registry`. The PPTForge lightweight policy is verified with a
   cosign bundle (`check_lightweight_trust.py`), so use one cosign root key for
   the whole pilot; the local envelope is not a substitute for that bundle. Do
   not mix the two root keys: one deployment has one root identity.
3. Record `key_id`/fingerprint in `root/trustees.yaml` and the same fingerprint
   in `root/lightweight-policy.json`. Commit only the public material.

### Three reviewer seats

Each reviewer owns a key and a runner. Run `ch reviewer add` in the PPTForge
checkout on the reviewer's own machine (or import an existing `.pub`):

```bash
ch reviewer add --root . \
  --agent pptforge-primary --seat primary_reviewer \
  --principal agent:pptforge-primary \
  --vendor openai --model-family gpt-5 --framework codex --context isolated-primary \
  --generate-key /secure/offline/pptforge/reviewers/primary
# repeat for adversarial_reviewer and contracts_reviewer with distinct
# principals, vendors, model families, frameworks, contexts, and keys
ch reviewer status --root . --write-registry
```

`--generate-key` uses the reviewer's own cosign installation and copies only
the `.pub` into `root/reviewer-pubkeys/`; the private key stays outside the
checkout. An existing key can be enrolled with
`--public-key /secure/.../reviewer.pub` instead. A partial roster is allowed
while the three seats are being enrolled; `status` fails closed until all three
seats, keys, principals, and independence dimensions are distinct.

### Root-sign the generated documents

The registry candidate is signed after all three reviewer public keys exist:

```bash
# cosign path (same root identity as step 2)
python scripts/root_sign_registry.py \
  --registry root/seat-registry.json \
  --out root/seat-registry.json \
  --key /secure/offline/pptforge/root.key \
  --key-id <root key id>

# no-cosign local path: interactive ceremony with the ch envelope from step 2.
# The output must be a new path; move it into place after the signature exists.
ch root sign-registry --store file --path /secure/offline/pptforge/root.enc \
  --registry root/seat-registry.json --out root/seat-registry.signed.json
mv root/seat-registry.signed.json root/seat-registry.json
```

Sign the standing grant and the PPTForge lightweight policy with the cosign
root identity:

```bash
ch root sign --document root/standing-grants.json \
  --key /secure/offline/pptforge/root.key \
  --key-id <root key id> --out root/standing-grants.bundle
ch root sign --document root/lightweight-policy.json \
  --key /secure/offline/pptforge/root.key \
  --key-id <root key id> --out root/lightweight-policy.bundle
```

For a full/trust-policy tree whose verifier accepts the local envelope,
`ch root sign-bundle` writes the same sidecar shape without cosign:

```bash
ch root sign-bundle --store file --path /secure/offline/root.enc \
  --document root/standing-grants.json --out root/standing-grants.bundle
```

The registry candidate generation, root signing, App installation, and ruleset
changes are separate reviewed steps. `ch root sign-registry` and
`ch root sign-bundle` refuse non-interactive stdin, so an agent cannot mint a
root signature unattended.

### Apps

Register two separate per-deployment Apps from
`apps/adjudicator.candidate.json` and `apps/merger.candidate.json`, then record
their `app_id` and `installation_id` in `root/apps.yaml` and the activation plan.
The adjudicator gets `checks: write` and no contents write; the merger gets
contents write and no checks write. The kit does not and cannot create these
identities.

## Activation checklist

### 1. Publish the harness workflow commit

- [x] Copy `templates/hosts/github/base-ref.yml` to the harness repository's
      `.github/workflows/base-ref.yml` in this reviewed change. This is a
      workflow change: it alters the workflow digest and carries the
      corresponding root-owned pin update.
- [ ] Audit the merged harness commit and record its full 40-character SHA.
- [x] Confirm the workflow requests `contents: read` only, declares no secrets,
      creates no GitHub App check, and publishes advisory evidence only.

### 2. Pin the PPTForge caller

- [ ] Copy `templates/hosts/github/pptforge-caller.yml` to PPTForge's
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
- [ ] Treat the caller as a template, not the verdict producer. It runs only the
      base-ref job; `change-harness/verdict` comes from the adjudicator App.
- [ ] Run the caller once on a pull request and record the exact check name
      GitHub reports for the reusable workflow call. Reusable-workflow check
      names can be composed from the caller job and called job names, so do not
      guess the name from the file or job name. Use only the observed name in
      the ruleset and in the consumer `required_checks` list.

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
- [ ] The check produced by the `base-ref` caller job, using the exact name
      observed from a run. Do not guess it from the workflow file.
- [ ] `change-harness/verdict`, pinned to the adjudicator App id. The merger App
      does not publish this check.
- [ ] Keep `render-preview` advisory. Do not make it required.
- [ ] Keep the hidden suite disabled; do not add a hidden-test check to the
      required set.
- [ ] Require a pull request and linear history; block force-push and deletion.
- [ ] Keep the root principal as the only break-glass bypass actor; do not add an
      App bypass actor.
- [ ] Keep C0 root approval outside the auto-merge path; a C0 change never
      merges through the verdict alone.

### 5. Auto-merge and C0 root approval

- [ ] Enable repository auto-merge and the merge queue before the first live
      pull request on either track.
- [ ] The author agent enables auto-merge or enqueues the pull request after the
      required checks exist. The merger identity performs the merge. An R3
      change is never a manual merge click.
- [ ] C0 root approval remains a separate root decision. It never auto-merges and
      is never satisfied by a reviewer quorum or a passing verdict.
- [ ] On the R3 track, the first live pull request is a real R3 change under the
      final policy; it is not an advisory or trial phase. Do not convert it to
      R2 to avoid the R3 profile. The R2 track uses the Phase B B5 canary and
      does not claim R3.

## First live PR on the R3 track

On the R3 track, open the first live pull request on a real R3 path (release,
deploy, infrastructure, or another high-risk path) and verify the whole path:

1. The `quality` matrix, the observed `base-ref` check, and
   `change-harness/verdict` appear.
2. `base-ref` runs the base tests against the head code and publishes
   `base-ref-result`. Its summary is advisory evidence; the verdict is the
   authority.
3. The verdict reports success only when the policy, the R3 profile phases, and
   the evidence agree.
4. Auto-merge queues the pull request and the merger identity merges it.
5. The ledger records `CONSUMED` and then `MERGED` with the expected head and
   tree bindings.
6. `render-preview` may run but remains advisory, and `hidden_suite` remains
   disabled.

If any item is false, stop and apply [Rollback](#rollback). Do not describe the
R3 track as active and do not fall back to an advisory path. The R2 Phase B
track instead follows B5 in the [Phase B kit](../../../examples/pptforge/phase-b/README.md);
it never describes its R2 canary as R3.

## Risk classes R0-R3, C1, and C0

R0/R1/R2/R3 are risk classes applied to every live pull request; they are not
rollout stages. A consumer's policy ceiling determines which classes it can
admit: the R3 track admits R3, and the Phase B track declares R2 and has no
effective R3 path. The R3 track does not treat an R2 change as a rehearsal for
R3, and the R2 track does not claim R3. Use disposable/sandbox repositories for
rehearsal; do not insert a trial or advisory period in PPTForge.

- **R0** is a docs-only change. It still runs through the required checks and
  the verdict when it is live.
- **R1** is a tests-only change. It must still pass the base overlay, the full
  quality matrix, and the verdict. A pull request that weakens or deletes a test
  cannot remove the base-owned copy; base-ref runs the base test.
- **R2** is an ordinary source change. Under the Phase B policy it is the
  highest admitted class and keeps the full phase set; it must produce the same
  check and ledger evidence as R1. It does not become an R3 rehearsal.
- **R3** is release, deploy, infrastructure, or another high-risk path. It
  requires the R3 profile, the merge queue, and the full evidence set; it is
  never merged by a human click while the R3 track is active. On the R3 track,
  the first live pull request uses this class; the Phase B track has no R3 path.
- **C1** is not a risk class in this policy. A change labelled `C1` must be
  refused or escalated by the root, never treated as R1. Treat any `C1` mapping
  as a policy defect. If an external plan uses `C1` as a checkpoint name, map it
  to a real R0-R3 class before classification; it is not a risk label here.
- **C0** is root approval. It never auto-merges. See the counterexample below.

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
- Rotate only the affected per-deployment App or evidence material through the
  root process; never replace it with a shared factory identity.

## Evidence

Retain, redacted where needed:

| Evidence | What it proves |
|---|---|
| Harness commit SHA and PPTForge caller diff | Which workflow and pin ran |
| Workflow run ids and conclusions | `quality`, `base-ref`, and `verdict` outcomes |
| Check-run ids, names, conclusions, and App | Required-check identity and verdict authority |
| Adjudicator and merger App ids plus installation ids | The per-deployment identities are separate |
| `base-ref-result` summary artifact | Base/head inputs, command, and advisory result |
| `tools/base_ref_sandbox.py --json` report | Local reproduction of the overlay, digests, and exit code |
| Ledger `CONSUMED`/`MERGED` sequence and tree binding | Permit consumption and exact merged tree |
| C0 root approval record | C0 never auto-merges |
| Rejection reason for the C0 counterexample | Fail-closed behaviour |

The local sandbox is evidence only. It makes no network calls, forwards no
secrets, installs nothing, and removes its temporary workspace, but it does not
isolate the test command at the OS level and it does not authorize a merge.
Install the test dependencies in the interpreter that runs the sandbox first.

## Local evidence

Run the harness tests and a representative local preflight:

```bash
PYTHONPATH=src .venv/bin/python -m unittest tests.integration.gate.test_base_ref_sandbox -q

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
4. Keep `mode: enforce` and lower `autonomy` to `R0` only through a reviewed
   policy change while the incident is open. Do not substitute an advisory path
   and do not delete the evidence.
5. If the pin or a key is implicated, revoke the pin and rotate the affected
   per-deployment App/evidence/permit material through the root process.
6. Record the rollback reason, the affected runs, the restored ruleset, and the
   checks re-verified after rollback.

## Remaining activation steps

This page documents the plan only. Still required before any live claim:

- the harness-owned `.github/workflows/base-ref.yml` is active in this branch,
  but the merged/audited harness SHA has not yet been recorded;
- the R3 PPTForge caller still carries the placeholder SHA and is not in PPTForge;
  the Phase B R2 caller is pinned separately;
- the per-deployment adjudicator and merger Apps are not installed or
  authorized for PPTForge;
- the PPTForge root, `root/verification.json`, the root-signed registry, the
  standing grant, and the root plus three user-owned reviewer seats are not in
  place;
- no required check, C0 root approval path, auto-merge, merge queue, or ruleset
  change has been made;
- the Phase B R2 kit has not been applied in PPTForge (B1-B4), and no B5 R2
  canary has run;
- no live pull request has run through either track: neither the first live R3
  PR nor the R3 track's later R0/R1/R2 canaries, and no R2 Phase B canary;
- break-glass ownership and the rollback steps have not been rehearsed.

Until those steps are complete and evidenced, the pilot is **not live**.

## R3 kit generator (dry run)

[`scripts/ops/pptforge_kit.py`](../../../scripts/ops/pptforge_kit.py) generates the unsigned
PPTForge final-state candidate root kit from deployment inputs. It is a
`ch`-independent CLI: it does not require the installed `ch` entry point, makes
no network call, reads no private key, signs nothing, and never claims the root
or R3 is live. Root review, installation, and offline signing remain separate.
The generated authority/review policy declares the R3 ceiling, so this generator
is for the R3 track; a Phase B R2 deployment uses the root authority ceiling
matching its own policy and the Phase B kit's B1-B5 sequence.

The kit has exactly seven candidate documents:

- `root/authority.candidate.json` (`change-harness/authority/v0.1`, R3 ceiling
  and C0 root requirement);
- `root/review-policy.candidate.json` (R3 2-of-3, C0 3-of-3 with root);
- `root/seat-registry.candidate.json` (three distinct reviewer seats);
- `root/standing-grants.candidate.json` (protected paths excluded);
- `root/verification.candidate.json` (`provider: base-ref`,
  `hidden_suite: disabled`);
- `apps/adjudicator.candidate.json` (unsigned GitHub App manifest:
  `checks: write`, `contents: read`, `pull_requests: read`,
  `metadata: read`, and the `pull_request` event);
- `apps/merger.candidate.json` (unsigned GitHub App manifest:
  `contents: write`, `pull_requests: read`, `metadata: read`, and no
  `checks: write`).

Dry run is the default. The plain and JSON forms describe the exact candidate
bytes and combined SHA-256 digest without touching the filesystem. Deployment
inputs may be one plan document or separate files:

```bash
python scripts/ops/pptforge_kit.py \
  --repo acme/pptforge \
  --plan kit-plan.json \
  --json
```

```bash
python scripts/ops/pptforge_kit.py \
  --repo acme/pptforge \
  --reviewers reviewers.json \
  --grant grant.json \
  --verification verification.json \
  --plan \
  --json
```

The plan document carries `repo`, `reviewers`, `grant`, and optionally
`verification`, `root_principal`, and `author_principal`. The separate files
carry the same reviewer list and grant/verification objects. Set
`root_principal` and `author_principal` (or use `--root-principal` and
`--author-principal`) to the deployment's own identities; without them the
candidate carries role principals only.

`--write` is the only mode that writes. It writes only the five
`root/*.candidate.json` names and the two `apps/*.candidate.json` App manifest
names; live `root/authority.yaml`, `root/review-policy.json`,
`root/seat-registry.json`, `root/standing-grants.json`,
`root/verification.json`, and any live `apps/` document are never replaced.
Existing non-empty candidate files are refused unless `--force` is also given.
Each write is atomic with rollback, so a failure cannot leave a partial kit:

```bash
python scripts/ops/pptforge_kit.py \
  --repo acme/pptforge \
  --plan kit-plan.json \
  --root /path/to/pptforge \
  --write
```

### App manifest candidates

The two App manifests are candidates for the GitHub manifest flow, not
registrations. They are unsigned, contain no App ID, installation ID, client ID,
client secret, webhook secret, private key, or token, and use only the
permissions and events listed above. `metadata: read` is GitHub's mandatory
permission. The adjudicator cannot write contents and the merger cannot write
checks; neither manifest uses a wildcard permission or a shared identity.

`redirect_url` and `hook_attributes.url` are explicit reserved-TLD
placeholders (`https://pptforge-<role>.invalid/...`) because a deployment's
callback and webhook endpoints are not known in the kit. Webhook delivery is
inactive. Replace the placeholders only in the human registration flow and
record the resulting App IDs and installation IDs in the activation plan; never
put a secret or private key in the manifest, this repository, or an agent
context. See [Creating the adjudicator and merger GitHub Apps](../start/github-app-setup.md)
and the [manifest parameters](https://docs.github.com/en/apps/sharing-github-apps/registering-a-github-app-from-a-manifest).

The generator fails closed unless all three reviewer specs are present and
their seats, principals, key ids, vendors, model families, frameworks, and
contexts are distinct. It also rejects weakened review rules, expired or
protected-path grants, `hidden-tests` verification, placeholders such as
`REPLACE_WITH_`, secret-looking values, private-key material, credential-bearing
or wildcard App manifests, and any adjudicator/merger permission overlap that
would let one identity both decide and merge. The tests are in
[`tests/test_pptforge_kit.py`](../../../tests/integration/pptforge/test_pptforge_kit.py).

Writing candidates does not activate anything. The deployment still needs the
reviewed root, the installed per-deployment adjudicator and merger Apps, the
three user-owned reviewer keys, root signing, required checks, and the first
live R3 evidence described above. The generator is authority-adjacent operator
tooling, so it lives under `scripts/ops/` and is pinned in
`GATE_SCRIPT_FILES`; a change to it moves `root/gates.lock` through the normal
root-owned pin path. The generator itself edits no pin or policy file.

## R3 config activation (dry run)

[`scripts/ops/pptforge_activate.py`](../../../scripts/ops/pptforge_activate.py) builds on the
kit generator and produces the consumer configuration pair for the same kit
plan. It validates the derived `change-harness.yaml` and `profiles/r3.json`
with the existing `change_harness.consumer_config` and
`change_harness.verification` loaders, makes no network call, reads no private
key, signs nothing, and never claims activation. The tool also refuses to build
an activation candidate until the root, reviewer, and App installation inputs
are complete.

The kit plan carries `repo`, `reviewers`, and `grant`; `verification`,
`root_principal`, and `author_principal` remain optional, and `config`,
`profile`, `profile_path`, or `required_checks` may replace the final-state
defaults. Activation readiness additionally requires:

- `root_principal`: the deployment's own root principal. The default
  `human:root` and any placeholder are refused.
- `registry` (or `root_registry`/`signed_registry`): a root-signed
  `change-harness/seat-registry/v0.1` candidate with exactly three bindings,
  distinct seats, principals, and public key ids, and one signature envelope.
  The planner checks that the envelope payload and digest cover the exact
  canonical registry bytes, that the signature key id is distinct from every
  reviewer key, and that the bindings match the kit. Cryptographic verification
  against the root public key stays an external root step.
- `apps`: both installed App identities, for example
  `{"adjudicator": {"app_id": 101, "installation_id": 201}, "merger": {"app_id": 102, "installation_id": 202}}`.
  All four values are required, positive, and distinct. A missing id, leading
  zeros, a placeholder, or a shared App/installation id is refused.
- three reviewer principals with three distinct public key ids, taken from the
  root-signed registry and matched against the kit/config reviewers;
- the quality matrix, an observed `base-ref` check, `change-harness/verdict`,
  and `change-harness/root-approval` for C0/root changes in the required
  checks, with `render-preview` kept advisory;
- `mode: enforce`, `autonomy: R3`, R3 auto-merge, the merge queue, C0
  root-only approval, and root-only break-glass with no App bypass.

A complete plan is therefore shaped like:

```json
{
  "repo": "acme/pptforge",
  "reviewers": [
    {
      "seat": "primary_reviewer",
      "principal": "agent:primary",
      "vendor": "vendor-a",
      "model_family": "model-a",
      "framework": "framework-a",
      "context": "context-a",
      "key_id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    }
  ],
  "grant": {"grant_id": "pptforge-r3-standing", "valid_from": "...", "valid_until": "...", "scopes": []},
  "root_principal": "human:owner",
  "root_key_id": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "apps": {
    "adjudicator": {"app_id": 101, "installation_id": 201},
    "merger": {"app_id": 102, "installation_id": 202}
  },
  "registry": {
    "schema": "change-harness/seat-registry/v0.1",
    "version": 1,
    "epoch": 0,
    "bindings": ["three complete reviewer bindings"],
    "signature": {
      "key_id": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
      "payload": "base64 of the canonical registry bytes",
      "digest": "sha256:<64 hex characters>",
      "value": "root signature"
    }
  }
}
```

The reviewers array above is abbreviated; the plan must carry exactly three
reviewers. The registry `bindings` must match the reviewers. `root_key_id` is
optional but, when present, must match the registry signature key id.

The activation document has exactly two candidate outputs:

- `change-harness.candidate.yaml` (R3 enforce, three reviewer seats, the
  preserved `quality (3.11)`/`quality (3.12)`/`quality (3.13)` matrix, a
  base-ref check, and `change-harness/verdict`);
- `profiles/r3.candidate.json` (`autonomy_ceiling: R3`, `R3` includes the
  `tests` phase, and the merge cadence can execute the full R3 set).

The activation document also carries the kit's two App manifests plus a
readiness report and a root/reviewer activation plan. The readiness report
records each required check with `status: pass`, the signed registry digest and
signature key id, the three reviewer principals/key ids, both App and
installation ids, the required-check set, R3 auto-merge, C0 root-only,
the merge queue, and break-glass. It declares `live_writes: false` and lists
the exact remaining external actions with the evidence to attach. The top-level
`checklist` renders the same actions as human checkbox lines. `--checklist`
prints them without writing any candidate:

```bash
python scripts/ops/pptforge_activate.py \
  --root /path/to/pptforge \
  --plan kit-plan.json \
  --checklist
```

The external actions and evidence are:

- offline root signs the seat registry candidate and publishes
  `root/seat-registry.json` plus its bundle through the C0/root path; attach
  the signed digest, signature key id, `cosign verify-blob` output, and the
  C0/root approval record;
- root reviews and installs `root/verification.json` with `provider: base-ref`,
  command `python -m pytest`, workflow `.github/workflows/base-ref.yml`, and
  `hidden_suite: disabled`; attach its digest and approval record;
- each reviewer owner proves its own key pair and publishes only the public
  key; attach one `agent_key_check.py` result and key id per seat, never secret
  material;
- a human creates and installs the two separate Apps; attach the App settings
  pages, installation URLs with the recorded installation ids, permission
  tables, and both distinct App ids;
- apply the ruleset required checks; attach the ruleset export/API response
  showing every required check name, the verdict check bound to the
  adjudicator App, and `render-preview` still advisory;
- enable auto-merge and the merge queue; attach the repository settings
  export, the first R3 merge-queue run, and the ledger `CONSUMED`/`MERGED`
  sequence;
- wire and exercise C0 root approval; attach a C0 counterexample pull request
  rejected with a root/C0 reason and no permit consumption;
- rehearse root-only break-glass and rollback; attach the reason, expiry,
  affected pull request, approver, and restored required-check set;
- open the first live R3 pull request; attach the workflow run ids and
  conclusions, check-run identities, the `base-ref-result` artifact, and the
  ledger tree binding.

Dry run is the default and prints the exact candidate bytes and combined
SHA-256 digest without touching the target checkout:

```bash
python scripts/ops/pptforge_activate.py \
  --root /path/to/pptforge \
  --plan kit-plan.json \
  --json
```

`--write` writes only those two candidate files. Live `change-harness.yaml`,
`profiles/r3.json`, `root/*`, key material, workflows, and policies are never
replaced. Existing non-empty candidates are refused unless `--force` is also
given. The write is atomic with rollback:

```bash
python scripts/ops/pptforge_activate.py \
  --root /path/to/pptforge \
  --plan kit-plan.json \
  --write
```

The plan fails closed unless all of the following hold:

- the config keeps `mode: enforce`, `autonomy: R3`, three reviewer seats, and
  the merge queue;
- the required checks keep all three quality matrix entries, a base-ref check,
  and `change-harness/verdict`; `render-preview` is refused as a required check
  and stays advisory;
- the profile declares `autonomy_ceiling: R3`, defines the `R3` risk map with
  `tests`, and its merge/R3 plan is executable;
- the verification provider is `base-ref` with `hidden_suite: disabled` and the
  `.github/workflows/base-ref.yml` workflow;
- the root principal, root-signed registry, three reviewer principals and key
  ids, four App/installation ids, and required check names are present,
  distinct, and free of placeholders;
- no document contains `REPLACE_WITH` placeholders, secret-looking values, or
  private-key material;
- no candidate path targets `root/`, `keys/`, `secrets/`, `.github/`, or a live
  config/profile name.

Writing the candidates is not activation. Promote them only through a reviewed
change that renames them to `change-harness.yaml` and `profiles/r3.json`, then
complete the remaining root, App, ruleset, and first live R3 steps above. The
tests are in
[`tests/integration/pptforge/test_pptforge_activate.py`](../../../tests/integration/pptforge/test_pptforge_activate.py).

This activation tool supports explicit R2 and R3 targets at this revision. An
R2 target writes `profiles/r2.candidate.json`; R3 writes
`profiles/r3.candidate.json`. Promotion to `profiles/r3.json` is the separate
reviewed change described above. The Phase B kit still uses its B1-B5 sequence;
R2 activation is no longer an implementation gap.
