# gh-aw ECS Self-Hosted Runner Guidance

Status: Phase 0 advisory guidance (2026-11-25). This document describes a
candidate topology for running the gh-aw reviewer on Amazon ECS. It does not
approve the topology, deploy it, or grant signing, quorum, permit, or merge
authority.

Related: [gh-aw integration design](../../design/hosts/gh-aw-integration.md) §7 and §10,
[gh-aw adoption runbook](gh-aw-adoption.md), [ADR 0008](../../adr/0008-gh-aw-agent-execution-adoption.md),
and the gh-aw self-hosted runner constraints.

## 1. Supported topology

| Topology | Phase 0 status | Reason |
|---|---|---|
| **EC2 Docker** on ECS (EC2 launch type, one ephemeral task per instance) | Candidate, advisory only | EC2 gives the runner a real Docker daemon and a writable job-scoped scratch volume. The task can bind the host Docker socket, but that socket is root-equivalent on the instance, so the instance must be single-tenant and disposable. |
| **ARC DinD** on EKS with EC2 nodes | Candidate, preferred for isolation | ARC with a Docker-in-Docker sidecar (`runner.topology: arc-dind`) keeps the agent inside a rootless runner container and avoids handing the runner the host Docker socket. EKS nodes are EC2, never Fargate. |
| ECS on **Fargate** | **Unsupported** | Fargate has no systemd, no Docker socket, no privileged containers, and no host bind mounts. The gh-aw default Docker agent runtime cannot start there. |
| **Cloud Hypervisor** on ECS / self-hosted | **Not available** | Cloud Hypervisor requires a GitHub-hosted Ubuntu x86_64 runner with `RUNNER_ENVIRONMENT=github-hosted` and `/dev/kvm`. It is not self-hosted, not supported on ARC DinD, and not supported on ECS. |

Do not mix topologies in one runner pool. A workflow that selects the ECS pool
must not silently fall back to a GitHub-hosted runner or to Cloud Hypervisor.

Phase 0 constraints:

- **Fargate unsupported for systemd/Docker socket**: ECS Fargate has no systemd, no Docker socket, no privileged containers, and no host bind mounts.
- **Cloud Hypervisor not self-hosted**: it is available only on GitHub-hosted Ubuntu x86_64 with `/dev/kvm`; ECS and ARC DinD are not eligible.
- **No root/App/evidence/permit keys** on the runner; **signer/merge/verify stay hosted**.
- The runner is non-root and ephemeral, uses `$RUNNER_TEMP`, sets both runs-on + runs-on-slim, and treats firewall/sudo availability as fail closed.

### 1.1 EC2 Docker

- Use ECS with the EC2 launch type and an Auto Scaling group that keeps one
  runner task per instance. Do not co-schedule unrelated workloads on the same
  instance.
- Make the runner container non-root. The Docker socket bind is still
  root-equivalent for the host; treat Docker access as a host compromise
  boundary, not as a sandbox.
- Prefer a dedicated, replaceable instance per job. If the instance is reused,
  drain and terminate it after the job so stale containers, `/tmp`, and Docker
  state cannot leak into the next run.
- Keep the task role empty except for the minimum needed to pull images and
  write logs. Do not attach AWS credentials, GitHub App private keys, or
  change-harness signing material.
- Mount a writable job-scoped scratch volume and point the runner's `_temp`
  directory at it. Do not rely on a shared `/tmp` that survives jobs.

### 1.2 ARC DinD

- Set `runner.topology: arc-dind` when `DOCKER_HOST` points at a DinD sidecar,
  for example `tcp://localhost:2375` or `tcp://dind:2375`.
- The runner container and the DinD sidecar must share `/home/runner/_work`.
  Use a daemon-visible tool cache such as `/tmp/gh-aw/tool-cache`, not
  `/opt/hostedtoolcache`.
- ARC DinD workflows are rootless: do not add `sudo`, `apt-get install`, or
  other host package bootstrap steps.
- Do not combine `runner.topology: arc-dind` with
  `sandbox.agent.runtime: cloud-hypervisor`.
- Run ARC on EKS nodes backed by EC2. Fargate nodes cannot provide the Docker
  socket or the privileged DinD sidecar this topology needs.

### 1.3 Runner registration

Use a short-lived, repository-scoped runner registration token minted by a
small controller or by the GitHub App that manages the runner group. The token
is a bootstrap credential, not admission authority. Do not commit it, bake it
into the image, write it to logs or artifacts, or reuse it after registration.
The task must hold no root key, App private key, evidence key, permit key,
merger key, or cosign signing key.

## 2. Workflow contract

Set both `runs-on` and `runs-on-slim`. Framework jobs (activation,
safe-outputs, unlock, and similar generated jobs) default to hosted
`ubuntu-slim`, so setting only `runs-on` leaves those jobs on GitHub-hosted
runners. Use the same runner group or label set for both fields.

```yaml
runs-on: [self-hosted, linux, x64, gh-aw-ecs]
runs-on-slim: [self-hosted, linux, x64, gh-aw-ecs]
```

For ARC DinD, keep the explicit topology marker in the workflow:

```yaml
runner:
  topology: arc-dind
```

Requirements for the Phase 0 reviewer job:

- `permissions: contents: read`; no write permission in the agent job.
- No `pull_request_target`.
- No secrets in the agent job, post-steps, or custom scanning steps.
- `network.allowed: []` for a reviewer that only reads repository content
  through the GitHub proxy. Add a domain only when the job genuinely needs it.
- Write transient state, tool downloads, and outputs under `$RUNNER_TEMP`, and
  quote the variable in shell. Do not hardcode `/home/runner` or write to
  `/usr/local` or the toolcache.
- Run as the runner user, non-root. Do not install to system-wide paths.
- The runner must be ephemeral: one job per runner registration, then discard
  the task or instance.
- Use `${{ steps.sanitized.outputs.text }}` for untrusted event text. Never
  interpolate `${{ github.event.* }}` directly into a `run:` script.

Example scratch handling:

```bash
workdir="$(mktemp -d "${RUNNER_TEMP%/}/gh-aw-review.XXXXXX")"
trap 'rm -rf "$workdir"' EXIT
```

### 2.1 Egress firewall and sudo must fail closed

The gh-aw egress firewall may need privileged setup. For this repository the
safe rule is:

- Do not grant general passwordless sudo to the runner user.
- If the firewall needs privilege, provide only a fixed, reviewed helper and a
  narrow sudoers entry for that exact command.
- If the firewall cannot be enabled, fail the job. Do not accept gh-aw's
  documented fallback that disables egress filtering, and do not encode a
  silent "firewall off" path in the workflow.
- A job that cannot prove the firewall is active is not a valid Phase 0 run.

The firewall is a control, not a claim: a passing job does not prove the live
network path is filtered. Verify the negative path (a non-allow-listed host is
blocked) on each runner image revision.

## 3. Trust boundary

The ECS runner is an **untrusted execution** environment, the same as the
gh-aw reviewer plane in the design. It may read repository content and produce
a keyless report artifact and an advisory check. It is not an admission
authority.

The ECS runner must hold **no root, App, evidence, permit, merger, or signing
key**. In particular:

- No `CHANGE_HARNESS_*` secret may be present in the task definition,
  container environment, workflow job, or artifact.
- No root key, App private key, evidence key, permit key, merger key, cosign
  private key, or password is mounted, exported, or written to disk.
- The agent job must not write to GitHub. It must not merge, create a pull
  request, push a branch, or submit an APPROVE review.
- The `gh-aw-review-advisory` check is advisory only. It is not a required
  check and is not `change-harness/verdict`.

**Signer, merge, and verify stay hosted.** The main-controlled attestation
signer, the change-harness gate, required-check evaluation, merge authority,
and any operation that verifies a signature or mints a permit run on a
GitHub-hosted, main-controlled protected runner with `environment: admission`.
They never run on the ECS runner. The ECS runner produces an untrusted artifact;
the hosted signer validates its schema and subject before signing.

If a workflow needs any of these keys or authorities, it is not an ECS reviewer
workflow. Move that job to the hosted signer path or leave it unimplemented.

## 4. Dry-run and verification commands

Run these from a disposable checkout. They are read-only with respect to the
live admission system; they do not sign, mint a permit, merge, or dispatch a
workflow. `gh aw compile --dry-run` is a compilation profile, not run access or
authorization.

### 4.1 Static and unit checks

```bash
python tools/gh_aw/check_workflow.py .github/workflows/doc-harness-reviewer.md --json
python -m unittest tests.integration.gh_aw.test_gh_aw_ecs_doc -v
```

Both must pass. The static checker must report `ok: true`; the unit test only
checks this runbook's required constraints and does not contact AWS or GitHub.

### 4.2 Compile and lock drift

```bash
gh aw version
gh aw compile --strict --validate
git diff --exit-code -- .github/workflows .github/aw
gh aw compile .github/workflows/doc-harness-reviewer.md --dry-run
```

- `gh aw version` must be a fixed, reviewed release. Do not use `latest`,
  `main`, or an unpinned extension install as the pin.
- `gh aw compile --strict --validate` must succeed. It does not execute the
  compiled workflow.
- `git diff --exit-code` must be clean: source and committed lock agree.
- `--dry-run` must succeed and must not be treated as a dispatch, upload, or
  authorization. If it writes a diagnostic lock, keep it in the disposable
  checkout and do not commit it.

### 4.3 ECS runner probe

Run this manually as a read-only probe on a candidate runner image. It is not
wired into CI and does not prove the topology is approved.

```bash
set -eu
test "$(id -u)" -ne 0
test -n "${RUNNER_TEMP:-}"
test -w "$RUNNER_TEMP"
case "$RUNNER_TEMP" in /tmp|/tmp/*) echo "RUNNER_TEMP must not be shared /tmp" >&2; exit 1;; esac
if env | grep -E '^(CHANGE_HARNESS_|REVIEWER_KEY|COSIGN_|SIGNING_|PRIVATE_KEY)'; then
  echo "signing or admission material is present" >&2
  exit 1
fi
if command -v docker >/dev/null 2>&1; then
  docker info >/dev/null
fi
```

For the ARC DinD topology, also verify the sidecar contract:

```bash
test "${DOCKER_HOST:-}" = "tcp://localhost:2375" || test "${DOCKER_HOST:-}" = "tcp://dind:2375"
docker info >/dev/null
```

For the egress negative probe, run it inside the agent job with the real
`network.allowed` list; a non-allow-listed host must fail:

```bash
if curl --max-time 5 -fsS https://example.com >/dev/null 2>&1; then
  echo "egress firewall is not blocking a non-allow-listed host" >&2
  exit 1
fi
```

Read-only ECS checks (replace placeholders):

```bash
aws ecs describe-services --cluster "$CLUSTER" --services "$SERVICE" \
  --query 'services[].launchType' --output text
aws ecs describe-task-definition --task-definition "$TASK_DEFINITION" \
  --query 'taskDefinition.{networkMode:networkMode,volumes:volumes,containers:containerDefinitions[].{name:name,user:user,privileged:privileged,readonlyRootFilesystem:readonlyRootFilesystem,environment:environment}}'
```

The service must report `EC2`, never `FARGATE`. The task definition must show a
non-root `user`, no admission or signing environment variables, and no writable
mount that contains key material. These checks are evidence of configuration,
not proof of runtime behavior.

## 5. Non-claims

This runbook does **not** claim or provide:

- a deployed ECS, EKS, ARC, or EC2 runner;
- Fargate support, systemd on Fargate, or a Docker socket on Fargate;
- Cloud Hypervisor on ECS or any self-hosted runner;
- root, App, evidence, permit, merger, or signing keys on the runner;
- a signer, merge authority, required check, or verification step on ECS;
- quorum, permit, or merge authority in Phase 0;
- that the egress firewall is active or effective on a live runner;
- that any command in this document has been executed against live AWS,
  GitHub, or admission infrastructure;
- ADR, root, or C0 approval for the gh-aw integration;
- production readiness, cost approval, or an R1 readiness change.

The authoritative controls remain the design, ADR, root/C0 process, the
GitHub-hosted signer, and the change-harness gate. This document is Phase 0
operational guidance only.
