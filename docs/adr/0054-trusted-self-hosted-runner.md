# Trusted self-hosted runner path for the admission gate

Status: Proposed, 2026-12-21.

## Context

The admission gate currently assumes the same caller-selected runner for both
untrusted PR evidence and trusted verify/merge jobs (`change-harness-enforce.yml`
takes only `inputs.runner`). A repository maintainer without hosted-runner
budget cannot deploy a compliant trusted path: the shared ECS runner runs PR
head code and is explicitly untrusted, while every verdict/merge job needs
trusted execution and admission credentials.

## Decision

1. **Split caller runner selection.** `change-harness-enforce.yml` accepts an
   optional `trusted_runner` JSON label array. `inspect`, `verify`, `merge`,
   and `root-approval-upload` use `trusted_runner` when provided and fall back
   to `runner` for compatibility; only `test` stays on `runner` (untrusted).
   `consumer_init.py` renders `--trusted-runner` into the verdict caller only
   (both the workflow_run and root-approval-upload jobs), omits it when no
   selection was made, preserves an existing selection on regeneration, and
   requires an explicit `--trusted-runner same` to downgrade it.
2. **Trust is property-based, not platform-name-based.** A self-hosted runner
   may be used as `trusted_runner` only when all of these hold:
   - it never executes PR head code;
   - it is a dedicated isolated host or an approved strong sandbox (VM/microVM
     or equivalent user-space-kernel sandbox), not the shared ECS untrusted
     host;
   - it is scheduled only through a GitHub runner group restricted to the
     consumer repository and the pinned trusted reusable workflow
     (`change-harness-enforce.yml`), so an arbitrary PR workflow cannot target
     its labels; labels alone do not isolate a privileged host;
   - no untrusted runner shares its filesystem, workspace, caches, network, or
     credentials;
   - it is non-root, short-lived/ephemeral where possible, and provisioned
     with only the admission secrets required by its job;
   - its isolation and credentials are verified by the deployment doctor and
     recorded in the deployment evidence.
3. **Keep the shared ECS prohibition.** The ECS runner in
   `docs/operations/gate/ecs-runner.md` remains untrusted compute for tests,
   docs, benchmarks, and hidden phases. It must never be selected as
   `trusted_runner`, must never hold admission keys, and must never publish
   required checks or merge.
4. **Provide a gate-independent migration path.** Changing a consumer's
   runner selection is a C0/configuration change in that consumer. The product
   must support an explicit bootstrap/upgrade procedure that does not depend on
   the old verdict check (ADR 0049 direction), with operator-visible preflight
   and post-checks. Until that procedure lands, consumers use the minimal
   single-owner profile or an already-trusted runner for the transition.
5. **No long-lived credentials on the untrusted test job.** The trusted
   trusted `inspect` and `classify` jobs check out the pinned harness; `inspect`
   verifies raw evidence OIDC and `classify` computes authoritative subject
   metadata and risk classification on trusted compute. `classify` transfers
   the pinned harness checkout (including required Git history) to `test` as
   an encrypted artifact whose ephemeral key is stored in a short-lived Actions
   cache scoped to the workflow run and attempt, never in job outputs, step
   env, or logs; `test` never receives the App private key, a harness token, or
   `mechanism_token`. `verify` recomputes and cross-checks the subject risk and
   tree on trusted compute before signing. The untrusted test job executes PR
   code; its reports remain untrusted input and deployments that need
   authoritative test reporting must run that job in an isolated
   worker/sandbox separately from admission keys.
6. **UI and doctor roles.** `ch ui` and `ch doctor` may validate and display
   the split-runner configuration and isolation evidence; they remain
   non-signing, non-merging surfaces. The doctor check parses the generated
   caller's actual `runner`/`trusted_runner` inputs, accepts isolated hosted
   defaults, and warns when a self-hosted consumer has no separation or falls
   back to the same untrusted selector.

## Consequences

- Existing callers are backward compatible: omitting `trusted_runner` uses the
  old single-runner behavior.
- A maintainer can select separate untrusted and trusted runners without
  editing the reusable workflow internals.
- Shared ECS runners remain untrusted; a dedicated isolated runner or hosted
  runner is still required for admission authority.
- Self-hosted trusted labels are not a security boundary by themselves. The
  deployment must configure and verify runner-group/workflow scheduling
  restrictions before selecting a self-hosted `trusted_runner`; a label any
  pull-request workflow can request remains untrusted compute.
- Follow-up work: gate-independent upgrade bootstrap, doctor/UI isolation
  checks, and deployment templates for isolated trusted runners.
