# ECS self-hosted runner for doc-harness heavy phases

Status: operational guidance, not implemented automation at this HEAD. There is
no ECS controller, image build, or autoscaling job in this repository yet.

This runbook describes how to use an Amazon ECS-hosted GitHub Actions
self-hosted runner for heavy doc-harness verification phases. It does not change
gate semantics, does not create a second trusted path, and is not required for
the `verify` or `merge` cadence.

## Scope

Use the ECS runner for heavy, non-authoritative work only:

- benchmark, soak, load, fuzz, and long-running compatibility checks;
- `daily` / `weekly` profile phases that are reported but do not gate a merge;
- unsigned SBOM, license, and coverage generation;
- docs builds that are too heavy for the normal hosted runner.

Never run these there:

- the verdict, permit, or merge jobs (`verdict.yml`, `scripts/permit_issue.py`,
  `scripts/merge_pr.mjs`, `scripts/trusted_evidence.py`);
- anything with `environment: admission` or a `CHANGE_HARNESS_*` secret;
- root key ceremony, key generation, signing, or secret provisioning
  (`scripts/bootstrap.py`, `scripts/root_*`);
- any job that publishes a required check or claims admission authority.

## Trust boundary

The ECS runner executes pull-request head code, so it is untrusted compute. It
produces raw measurement artifacts only. A result from it is not evidence for
admission until a main-controlled trusted runner re-verifies the exact head and
tree. Never publish a verdict check from the ECS runner and never give it a
signing key.

The trusted path stays in `docs/design/trusted-verifier.md`: raw evidence is
produced without secrets, and the verdict, permit, and merge run from `main` on
the trusted runner. The ECS runner must not blur that boundary.

## Runner labels

Register the runner with labels that make its role explicit:

```text
self-hosted, linux, x64, doc-harness, doc-harness-heavy, ephemeral
```

Then select it explicitly:

```yaml
runs-on: [self-hosted, linux, x64, doc-harness-heavy, ephemeral]
```

- Do not register `doc-harness-verify`, `doc-harness-merge`, or `admission`
  labels. A job must not be able to drift onto this runner by label overlap.
- Keep the runner scoped to the doc-harness repository or organization. Do not
  share it with unrelated repositories.
- Registration tokens are short-lived and issued by a trusted control plane.
  Never commit a personal access token or a registration token to the repository
  or bake it into an image.

A label is routing, not isolation. Enforce one-job instances in the ECS service
or runner controller; do not rely on the job to clean up after itself.

## Host and container hardening

- **Non-root.** Run the Actions runner as a dedicated unprivileged user. No
  `sudo`, no passwordless escalation, no root-owned workspace, and no
  agent-accessible shell on the host.
- **No host access.** No Docker socket, no host bind mounts, no privileged
  containers, no nested Docker. Drop all Linux capabilities, set
  `no-new-privileges`, and use the default seccomp/AppArmor profile. Use a
  read-only root filesystem with a writable `tmpfs` workspace.
- **Ephemeral.** Start one task per job, register, run, upload raw artifacts,
  deregister, and terminate. Keep no persistent disk, shared cache, or reusable
  workspace. The task image must be rebuilt from a pinned base; never reuse a
  runner that already executed a job.
- **Network.** No inbound access except the runner control channel. Restrict
  egress to the package mirrors and artifact endpoints the phase actually needs.
  The runner must have no route to the admission environment, the control plane,
  or secret storage.
- **No root keys.** Root, evidence, permit, seat, and agent private keys never
  enter the ECS task, its image, its environment, its logs, or its filesystem.
- **No secrets at all.** Do not mount or inject `CHANGE_HARNESS_*`, cloud
  credentials, GitHub App keys, signing keys, or long-lived tokens. If a phase
  truly needs cloud read access, use workload identity with read-only scope and
  keep the job keyless; otherwise do not run that phase here.

## Example wiring

```yaml
name: heavy-advisory

on:
  schedule:
    - cron: "0 3 * * 1"
  workflow_dispatch:

permissions:
  contents: read

jobs:
  benchmark:
    runs-on: [self-hosted, linux, x64, doc-harness-heavy, ephemeral]
    timeout-minutes: 120
    steps:
      - uses: actions/checkout@<pinned-sha>
      - name: Run heavy phase
        run: make bench
      - name: Upload raw artifact
        uses: actions/upload-artifact@<pinned-sha>
        with:
          name: heavy-raw
          path: reports/
```

This workflow is advisory. It has no `environment`, no secrets, no
`id-token: write`, and no App key. Do not add it to branch protection as an
admission check, and do not feed its artifact into a verdict without re-running
the trusted path from `main`.

## Failure and cleanup

- A failed heavy phase fails only that advisory job. Never fall back to a runner
  that holds secrets, and never move a privileged merge or verify job onto ECS.
- If a task cannot deregister or terminate, stop scheduling on that capacity and
  treat the orphan as an incident. Do not reuse the instance.
- Treat runner logs, caches, and workspaces as untrusted input. Do not copy them
  into the admission environment.
- Termination is the only reliable cleanup. A best-effort script inside the job
  is not a security boundary.
- No partial merges: the ECS runner cannot issue, consume, or advance a permit.

## Non-claims

This document does not provide:

- an ECS capacity provider, autoscaling policy, or runner image;
- a scheduled heavy-phase workflow;
- a trusted evidence producer on ECS;
- permission to run merge, verify, signing, or secret provisioning there.

Related: [verification profiles](../design/verification-profile.md),
[runtime contract](../design/runtime-contract.md),
[trusted verifier](../design/trusted-verifier.md),
[workflow boundary guard](workflow-boundaries.md),
[bootstrap](bootstrap.md).