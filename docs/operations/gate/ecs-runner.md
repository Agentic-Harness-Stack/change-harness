# ECS self-hosted runner for change-harness heavy phases

Status: operational. `scripts/install_ecs_runner.py` installs a keyless,
non-root, ephemeral GitHub Actions runner on a systemd host (an EC2 instance,
including an ECS EC2 container instance, or a plain Linux VM). There is still
no ECS controller, task definition, runner image, autoscaling policy, or
scheduled heavy workflow in this repository.

This runbook does not change gate semantics, does not create a second trusted
path, and is not required for the `verify` or `merge` cadence. The runner is
untrusted compute for tests, docs, benchmarks, and hidden phases only.

## Scope

Use the ECS runner for heavy, non-authoritative work only:

- benchmark, soak, load, fuzz, and long-running compatibility checks;
- `daily` / `weekly` profile phases that are reported but do not gate a merge;
- unsigned SBOM, license, and coverage generation;
- docs builds that are too heavy for the normal hosted runner.

Never run these there:

- the verdict, permit, or merge jobs (`verdict.yml`, `scripts/permit_issue.py`,
  `gate/github/merge_pr.mjs`, `scripts/trusted_evidence.py`);
- anything with `environment: admission` or a `CHANGE_HARNESS_*` secret;
- root key ceremony, key generation, signing, or secret provisioning
  (`scripts/bootstrap.py`, `scripts/root_*`);
- any job that publishes a required check or claims admission authority.

One distinction is easy to miss: `evidence.yml` is deliberately hosted, not on this runner;
the script it invokes is `scripts/ci_evidence.py`, which produces **raw
measurement only** and needs no secrets. `scripts/trusted_evidence.py` is the
trusted, secret-bearing verifier and never runs on the ECS runner. The two
scripts are not interchangeable; a raw-evidence step on ECS does not cross the
trust boundary described below.

The installer enforces part of this: it refuses labels that imply a privileged
role and refuses a `--token-env` name that looks like `CHANGE_HARNESS_*` or
other key material. That check is a guardrail, not the security boundary.

## Trust boundary

The ECS runner executes pull-request head code, so it is untrusted compute. It
produces raw measurement artifacts only. A result from it is not evidence for
admission until a main-controlled trusted runner re-verifies the exact head and
tree. Never publish a verdict check from the ECS runner and never give it a
signing key.

The trusted path stays in `docs/design/verification/trusted-verifier.md`: raw evidence is
produced without secrets, and the verdict, permit, and merge run from `main` on
the trusted runner. The ECS runner must not blur that boundary.

Only one credential is permitted on this host: a short-lived repository-scoped
runner registration token, injected at boot. It is not an admission credential.
Never provide `CHANGE_HARNESS_APP_*`, evidence, permit, root, seat, or agent
keys, and never mount an admission environment secret.

## Installer

Files:

- [`scripts/install_ecs_runner.py`](../../../scripts/install_ecs_runner.py):
  dependency-free Python 3 installer with `--dry-run`, `--repo`, `--token-env`,
  `--runner-version`, and `--labels`.
- [`deploy/systemd/github-actions-runner.service`](../../../deploy/systemd/github-actions-runner.service):
  hardened unit template rendered by the installer.

The installer is idempotent enough to upgrade in place: it re-registers with
`--replace` and rewrites the unit. It never copies keys and never prints the
token value.

### 1. Get a short-lived registration token

Run this on a trusted admin workstation, not on the runner:

```bash
export REPO=owner/repo
export RUNNER_REGISTRATION_TOKEN="$(
  gh api -X POST "repos/$REPO/actions/runners/registration-token" --jq .token
)"
```

The token is valid for about one hour and is scoped to runner registration for
this repository. Do not write it to disk, commit it, or add it to the
repository environment. For an organization runner use
`orgs/$ORG/actions/runners/registration-token` and register the runner at the
organization instead; keep it scoped to the doc-harness repository only.

### 2. Dry run first

`--dry-run` needs no root, no token, and no network. It prints the resolved
configuration, the ordered steps, the rendered systemd unit, and the generated
registration script:

```bash
python3 scripts/install_ecs_runner.py --dry-run --repo "$REPO" \
  --runner-sha256 "$RUNNER_SHA256"
```

Optional flags:

```text
--token-env RUNNER_REGISTRATION_TOKEN   env var holding the token
--runner-version 2.327.1                 pinned actions/runner release
--runner-sha256 <sha256>                 required archive digest
--labels self-hosted,linux,x64,ecs
--runner-user gh-runner                  dedicated non-root account
--runner-dir /opt/actions-runner         install and work directory parent
--work-dir /opt/actions-runner/_work     explicit work directory
--runner-name doc-harness-ecs-a          stable name for --replace
--persistent                             disable --ephemeral for a dev host
```

Pin the archive digest from the `actions/runner` release notes, or compute it
once on a trusted host:

```bash
curl -fsSL -o /tmp/runner.tgz \
  https://github.com/actions/runner/releases/download/v2.327.1/actions-runner-linux-x64-2.327.1.tar.gz
sha256sum /tmp/runner.tgz
```

### 3. Install

```bash
export RUNNER_VERSION=2.327.1
export RUNNER_SHA256="<sha256 from the release notes>"

sudo --preserve-env=RUNNER_REGISTRATION_TOKEN \
  python3 scripts/install_ecs_runner.py \
    --repo "$REPO" \
    --runner-version "$RUNNER_VERSION" \
    --runner-sha256 "$RUNNER_SHA256"
```

The installer performs these steps and fails closed before the first one if the
token is missing or the caller is not root:

1. creates the `gh-runner` system user with a `nologin` shell unless it exists;
2. creates `/opt/actions-runner` and `/opt/actions-runner/_work` owned by it;
3. downloads the pinned archive, verifies the digest when supplied, and
   extracts it;
4. writes `config-runner.sh` (mode `0700`) that reads `$RUNNER_TOKEN` from the
   environment, so the token never appears in the file or in process arguments;
5. runs `config.sh` as `gh-runner`; the installer default is still the legacy
   `self-hosted,linux,x64,doc-harness,heavy`, so pass
   `--labels self-hosted,linux,x64,ecs` explicitly to match the live repo
   variable. It also passes `--unattended --replace --ephemeral`;
6. renders the unit, runs `systemctl daemon-reload`, and enables and starts
   `github-actions-runner.service`.

The systemd unit runs as `gh-runner` with a read-only system, a writable
runner directory, `NoNewPrivileges=true`, an empty capability set, and no
secret environment file. `--ephemeral` means the runner accepts one job and
exits; the unit uses `Restart=on-failure` so a successful one-job task ends
instead of restarting.

### 4. Verify

```bash
systemctl status github-actions-runner.service --no-pager
journalctl -u github-actions-runner.service -n 50 --no-pager

gh api "repos/$REPO/actions/runners" \
  --jq '.runners[] | {name, status, busy, labels: [.labels[].name]}'
```

The runner must show `online`, idle, and exactly the expected labels. It must
not show `admission`, `verify`, `merge`, or any key-related label.

## Workflow selection

Select the runner explicitly and never rely on an implicit match:

```yaml
runs-on: [self-hosted, linux, x64, ecs]
```

A minimal advisory job:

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
    runs-on: [self-hosted, linux, x64, ecs]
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

## ECS task lifecycle

- Prefer one ECS task per job on the EC2 launch type, where systemd is
  available. Bake the installer and the runner archive into the AMI, fetch a
  fresh registration token at boot, run the installer, execute one job, upload
  raw artifacts, and terminate the task and instance.
- The runner must not persist its workspace, caches, or registration across
  tasks. Treat `_work` and the whole disk as disposable.
- Do not reuse an instance that already executed a job. Termination is the
  cleanup boundary; a best-effort script inside the job is not a security
  boundary.
- On Fargate there is no systemd. The systemd path in this installer does not
  apply; use the rendered `config_script` from `--dry-run` as the container
  entrypoint with a pre-extracted runner archive instead.
- No inbound access except the runner control channel. Restrict egress to the
  package mirrors and artifact endpoints the phase needs. Keep no route to the
  admission environment, control plane, or secret storage.

## Upgrade

Use a new short-lived registration token and pin the new version and digest.
`config.sh --replace` re-registers the same name.

```bash
export RUNNER_REGISTRATION_TOKEN="$(
  gh api -X POST "repos/$REPO/actions/runners/registration-token" --jq .token
)"
sudo systemctl stop github-actions-runner.service
sudo --preserve-env=RUNNER_REGISTRATION_TOKEN \
  python3 scripts/install_ecs_runner.py \
    --repo "$REPO" \
    --runner-version 2.328.0 \
    --runner-sha256 "<new sha256>"
sudo systemctl status github-actions-runner.service --no-pager
```

For an immutable ECS image, prefer replacing the task and instance rather than
upgrading in place. Never keep an old runner generation registered and idle.

## Cleanup

Deregister first, then remove the service and account:

```bash
export RUNNER_REMOVAL_TOKEN="$(
  gh api -X POST "repos/$REPO/actions/runners/remove-token" --jq .token
)"
sudo systemctl disable --now github-actions-runner.service
sudo runuser --user gh-runner --preserve-environment -- \
  /opt/actions-runner/config.sh remove --token "$RUNNER_REMOVAL_TOKEN"
sudo rm -f /etc/systemd/system/github-actions-runner.service
sudo systemctl daemon-reload
sudo userdel gh-runner
sudo rm -rf /opt/actions-runner
```

If the host is gone, delete the stale registration from a trusted machine:

```bash
gh api "repos/$REPO/actions/runners" \
  --jq '.runners[] | select(.name | startswith("doc-harness-ecs")) | .id' |
while read -r id; do gh api -X DELETE "repos/$REPO/actions/runners/$id"; done
```

## Hard constraints

- **Non-root.** The runner runs as `gh-runner` with no `sudo`, no passwordless
  escalation, and no root-owned workspace. The installer refuses a root user.
- **No admission keys.** Root, App, evidence, permit, seat, and agent private
  keys never enter the task, image, environment, logs, or filesystem.
- **No privileged labels.** Do not register `admission`, `verify`, `merge`, or
  key-related labels. The installer rejects labels with those role parts so a
  privileged job cannot drift onto this runner by label overlap.
- **No long-lived credential.** Only a short-lived registration token is
  allowed, and only at boot. Never bake it into an image.
- **No admission secrets.** Do not inject `CHANGE_HARNESS_*` or cloud
  credentials into heavy jobs. If a phase truly needs cloud read access, use
  workload identity with read-only scope and keep the job keyless.
- **Untrusted output.** Runner logs, caches, and workspaces are untrusted input.
  Do not copy them into the admission environment.

## Failure handling

- A failed heavy phase fails only that advisory job. Never fall back to a runner
  that holds secrets, and never move a privileged merge or verify job onto the
  ECS runner.
- `401` or `Not configured` in the service log usually means the registration
  token expired; stop the service, fetch a new token, and re-run the installer.
- A unit that will not start because `.runner` is absent means registration did
  not complete; inspect the `runuser` step and the token environment name.
- If a task cannot deregister or terminate, stop scheduling on that capacity and
  treat the orphan as an incident. Do not reuse the instance.
- No partial merges: the ECS runner cannot issue, consume, or advance a permit.

## Non-claims

This repository still does not provide:

- an ECS capacity provider, task definition, autoscaling policy, or runner
  image;
- a scheduled heavy-phase workflow;
- a trusted evidence producer on ECS;
- permission to run merge, verify, signing, or secret provisioning there.

Related: [verification profiles](../../design/verification/verification-profile.md),
[runtime contract](../../design/architecture/runtime-contract.md),
[trusted verifier](../../design/verification/trusted-verifier.md),
[workflow boundary guard](workflow-boundaries.md),
[bootstrap](../start/bootstrap.md).

## When a job fails, check the step before the code

This host reaches `api.github.com` quickly and `github.com` slowly, sometimes taking
several seconds to complete a handshake and occasionally failing outright. That
asymmetry matters because `actions/checkout` is the only step that talks to
`github.com`; everything after it uses the API or local files.

So the first question about a red job is not "what did this change break" but "which
step failed":

| Failed step | Meaning | Action |
|---|---|---|
| `actions/checkout` | Transport. The runner could not fetch the tree. | Re-run. Do not change code. |
| Any later step | The change, or the environment that step creates. | Read the log; it is about the code. |

Two signals confirm the transport reading:

- another job in the *same* run checked out successfully on the same runner;
- the annotation reads `Connection timed out`, `Empty reply from server`, or
  `RPC failed; curl 7`.

A checkout failure proves nothing about the change, so treating it as a defect sends
you looking for a bug that is not there. Equally, a later-step failure is not
transport, and re-running it wastes a cycle - the distinction has to be made from the
step name, every time.

### Settings applied to the runner host

`git` is configured for the `ghr` user with a longer tolerance, because the link is
slow rather than absent:

```
http.retry          3      retry a dropped transfer
http.lowSpeedTime   300    tolerate 5 minutes of slow throughput
http.lowSpeedLimit  100    ...rather than the default cutoff
http.postBuffer     524288000
```

These reduce how often a slow handshake becomes a hard failure. They do not make the
link fast, and a checkout can still fail; when it does, re-run.

## Trusted runner split (ADR 0054)

`change-harness-enforce.yml` now accepts an optional `trusted_runner` input for
`inspect`, `classify`, `verify`, `merge`, and `root-approval-upload`; only the
untrusted `test` job continues to use `runner`. The trusted `inspect`/`classify`
jobs verify evidence and compute subject metadata/risk; `classify` transfers
the pinned harness checkout as an encrypted artifact (including required Git
history) with an ephemeral run-scoped key in Actions cache, so `test` receives
no App/private-key, harness token, or mechanism token. Omitting
`trusted_runner` preserves the previous single-runner behavior; generated
callers omit the input until explicitly selected and preserve it on rerun.

This runbook's ECS runner remains **untrusted compute** and must never be
selected as `trusted_runner`: it executes PR head code and is not an admission
host. A self-hosted `trusted_runner` deployment must satisfy the isolation
properties in ADR 0054 (dedicated isolated host/strong sandbox, no PR code, no
shared filesystem/network/caches, non-root, restricted credentials, verified
by doctor/deployment evidence). Its runner group must also be restricted so
only the pinned `change-harness-enforce.yml` reusable workflow in the consumer
repository can target its labels; an unrestricted self-hosted label can be
requested by any pull-request workflow and is not a trust boundary. See
`docs/adr/0054-trusted-self-hosted-runner.md`.
