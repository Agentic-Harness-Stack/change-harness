# Private Gerrit self-hosted operation

Status: **Phase A partial, not exercised against a live Gerrit.** Canonical
gitweb/remote/`.gitreview` parsing, read-only capability preflight (tool and
`ch gerrit preflight`), read-only Forge queries, `/a/` review addressing,
XSSI/CA handling, lifecycle observations, durable SQLite event keys, the
authenticated `GerritPollingWorker` library wired to
`ControlPlaneService.handle_event` for capability-proven `Verified` labels,
manual/preflight local-UI guidance, gateway-token verification, and an offline
sandbox exist at this HEAD. A long-running scheduler/`stream-events` process,
Checks publisher, the private CI evidence job, and Phase B automatic submit
remain target. See
[ADR 0055](../../adr/0055-private-gerrit-event-authenticity-and-provenance.md).

The reference deployment is a private instance such as
`https://gerrit.example.test` serving project `team/project`. A gitweb summary
URL (`.../gitweb?p=team%2Fproject.git;a=summary`) is a web page, not a clone
remote or REST root: canonical project is `team/project`, and the web origin
is `https://gerrit.example.test`.

## 1. Design boundary

- **Phase A (default):** authenticated read-only event collection → re-read
  current change/patchset/target branch HEAD → gate → publish Checks or
  `Verified`. Gerrit's native submit requirement or a human submit remains the
  landing authority. The control plane does not submit.
- **No unauthenticated push event trust:** Gerrit has no native webhook HMAC.
  Use authenticated outbound HTTPS polling/reconciliation, or optional SSH
  `stream-events` with pinned host keys. If a push route is unavoidable, only
  accept it through a trusted gateway that injects
  `X-Change-Harness-Gateway-Token` (or mTLS); the token is checked before event
  parsing.
- **Enforcement is proven, not assumed:** preflight must observe a matching
  Checks or label submit requirement. Missing capability reports blockers and
  no write/claim is allowed.
- **Base-binding limitation:** a Gerrit `Verified` vote or revision check is
  revision-scoped; it does not bind the target branch HEAD after the branch
  advances. The Phase A worker refuses to publish when the patchset's parent
  base is not the current target branch HEAD, and re-verification requires a
  rebase/new patchset. Already-issued Gerrit votes may need withdrawal by the
  operator or a server-side rule; exact base binding needs Phase B.

## 2. Read-only preflight (do this first)

Run from a host that can reach the private Gerrit and has the internal CA:

```bash
export CHANGE_HARNESS_GERRIT_USERNAME=change-harness-bot
export CHANGE_HARNESS_GERRIT_HTTP_PASSWORD='<from deployment secret store>'
PYTHONPATH=src python3 -m change_harness.cli gerrit preflight \
  --web-url 'https://gerrit.example.test/gitweb?p=team%2Fproject.git;a=summary' \
  --base-url 'https://gerrit.example.test' \
  --change '<numeric change number>' \
  --checker-uuid 'change-harness:verdict' \
  --ca-bundle /etc/ssl/certs/corporate-ca.pem \
  --json
```

The standalone equivalent is `PYTHONPATH=src python3 tools/gerrit_preflight.py`
with the same options.

The tool only performs `GET` requests. It inspects the authenticated account,
server version, project config, labels, submit requirements, and the Checks
plugin. It never votes, comments, submits, or prints credentials. Exit code
`0` means no reported blockers; `1` means blockers were found; `2` means input
or transport failure. A sample target report must not mutate
`team/project`.

To inspect a clone checkout instead, omit `--web-url` and use `--remote` or let
`.gitreview` supply project/SSH facts; pass `--base-url` for REST calls. An
explicit `provider: gerrit` and `gerrit:` block in `change-harness.yaml` can
bind private hostnames that contain no `gerrit` string. Consumer configuration
must not contain credentials.

## 3. Local console preflight

The local identity page for a Gerrit repository shows a manual-preflight
guidance card and a "运行只读 Gerrit 预检" button. The button calls
`GET /api/v1/repos/{repo_id}/gerrit-preflight`, which runs the same read-only
capability probe using local process environment credentials and the
`gerrit:` block in `change-harness.yaml` (project, web base, label, optional
checker UUID). It returns capability/blocker status without exposing
credentials, never accepts credentials from the browser, and rejects query
parameters. A repository not configured for Gerrit gets
`ui.gerrit_preflight.not_configured` and no probe.

## 4. Accounts and secrets

Use separate service accounts:

- **adjudicator:** read project/changes, read labels/submit requirements, and
  vote the configured label or publish Checks. It must not merge.
- **merger (Phase B only, not yet implemented):** separate account with submit
  permission; must not vote the verdict label.

Credentials are HTTP username + HTTP password (or token) injected from the
deployment secret store or environment. Never place them in
`change-harness.yaml`, git remotes, the local console browser, logs, or CI
variables visible to fork patchsets. Rotate on schedule and after exposure;
there is no automatic rotation at this HEAD.

Control-plane environment names:

- `CHANGE_HARNESS_PROVIDERS=gerrit` (explicit; hostname alone is not enough)
- `CHANGE_HARNESS_EXPECTED_PROJECT=team/project`
- `CHANGE_HARNESS_GERRIT_BASE_URL=https://gerrit.example.test`
- `CHANGE_HARNESS_GERRIT_USERNAME` and
  `CHANGE_HARNESS_GERRIT_HTTP_PASSWORD`
- `CHANGE_HARNESS_GERRIT_WEBHOOK_TOKEN` only when a trusted gateway fronts a
  push route; otherwise prefer polling with no inbound listener.
- `CHANGE_HARNESS_GERRIT_CA_BUNDLE` for the internal CA in the polling worker.
- `CHANGE_HARNESS_GERRIT_STATE` durable SQLite event-store path required by
  `GerritPollingWorker` when no store is injected.
- `CHANGE_HARNESS_GERRIT_CHECKER_UUID` (or `--checker-uuid` for preflight)
  when a Checks submit requirement is the proven surface; must match the
  Gerrit-configured checker UUID.

For an internal CA, construct `UrllibTransport(ca_bundle=...)` in the
deployment wiring (the preflight tool also accepts `--ca-bundle`). TLS
verification is never disabled.

## 5. Verdict publication

The authenticated review path is
`POST /a/changes/{change}/revisions/{revision}/review`, not `/changes/...`.
The publisher must use the numeric change number and exact patchset revision
observed from Gerrit, include a binding message with repo/base/head/tree
evidence, and re-read the change after writing. `unknown` maps to a blocking
value (`-1`), never a neutral vote that could unblock a submit requirement.

Checks plugin is preferred when preflight proves a matching `checks~...`
submit requirement and a configured checker UUID (`SCHEME:ID`, for example
`change-harness:verdict`) matches the checker provisioned by the Gerrit admin.
The publisher posts `CheckInput` to
`POST /a/changes/{change}/revisions/{revision}/checks` with state `SUCCESSFUL`
for pass and `FAILED` for fail/unknown. Checkers are provisioned out-of-band
because the Checks plugin requires the `Administrate Checkers` global
capability; the adjudicator only needs permission to post checks. Otherwise
`Verified` (or the configured label) is used only if the label is defined and
referenced by a submit requirement. Otherwise the result is `not_enforceable`
and no write is attempted. The deprecated Checks plugin has no base-binding
guarantee either; branch updates still require re-verification.

## 6. Event modes and reconciliation

- **Poll (default):** `control_plane.gerrit_worker.GerritPollingWorker` uses
  outbound authenticated HTTPS queries of open changes and target branch HEAD,
  re-reads each change, proves capability read-only, and calls
  `ControlPlaneService.handle_event`. It publishes Checks when the Checks
  surface and matching checker UUID are proven, otherwise the `Verified` label;
  it blocks when neither surface is proven or when the checker UUID is
  missing/mismatched. After a successful write it re-reads the label or Checks
  result and reports `verification_failed` if the expected value is absent.
  The worker skips non-`NEW`, WIP, and private changes, blocks changes with a
  topic or a detected relation chain (single-change evaluation only), and
  blocks when the patchset base does not match the current target branch HEAD.
  `poll_once` is single-shot and `poll_forever(interval_seconds=...)` provides
  a bounded/callable loop. The supervised process entrypoint is

  ```bash
  PYTHONPATH=src:services/control-plane/src \
    CHANGE_HARNESS_GATE_MODULE='deploy.gate:gate' \
    python -m control_plane.gerrit_worker_main \
      --gate-module 'deploy.gate:gate' --interval 30 --branch main
  ```

  It loads the deployment-owned gate callable (`module:attribute`), builds the
  HTTPS transport/`HostClient`/`ControlPlaneService`/worker from `Settings.from_env()`,
  emits one compact JSON report per poll, stops cleanly on SIGTERM/SIGINT after
  the current poll, and closes the durable event store. Use `--once` for a
  canary or supervisor smoke test. The actual gate module and CI evidence
  verifier are deployment-owned.
- **SSH stream-events (optional):** `control_plane.gerrit_stream_source`
  launches a strict non-interactive SSH command (`BatchMode=yes`,
  `StrictHostKeyChecking=yes`, required absolute `known_hosts`, optional
  absolute identity file, no password auth), reconnects with backoff, runs
  startup reconciliation on connect, and feeds lines through
  `GerritStreamParser` into `GerritPollingWorker.handle_observation`. Run it via
  `python -m control_plane.gerrit_worker_main --source stream` with
  `CHANGE_HARNESS_GERRIT_SSH_HOST`, `..._SSH_USER`,
  `..._SSH_KNOWN_HOSTS`, optional `..._SSH_PORT`/`..._SSH_IDENTITY`.
  `GerritStreamParser` ignores unsupported event types and reports malformed
  lines without echoing payloads. `--once` caps at one stream session and
  `--max-sessions` bounds reconnect attempts for canary testing.
- **Gateway push (optional):** only with the gateway token/mTLS boundary
  above.

Durable deduplication uses the observation `event_key`
(`kind|project|change-or-branch|patchset|revision`). Supported lifecycle
observations include `patchset-created`, `change-abandoned`, `change-restored`,
`change-merged`, and `ref-updated`; every action must re-read current Gerrit
state and reject superseded revisions. `change_harness.hosts.gerrit_poller`
provides the pure `GerritReconciler` for re-reading open changes and branch
heads into the event store; the scheduler/control-plane worker that calls it
and routes new observations into the gate is still target.

## 7. CI evidence and Phase B

Use a protected Jenkins/Zuul/local runner for base-owned tests: fetch the
trusted target branch and `refs/changes/xx/nnn/ps`, overlay base-owned tests,
profile, configuration, and dependency metadata onto the head tree, run
without secrets, and post signed evidence through an authenticated channel.
The template notes and Jenkins example are in
[`templates/hosts/gerrit/README.md`](../../../templates/hosts/gerrit/README.md);
they are not an active job. `Jenkinsfile.example` pins SHA/ref checks and the
base-ref test stage but still requires a protected Jenkins instance and a real
signed-evidence publisher. GitHub Actions/OAuth/App Manifest are not
prerequisites for this path.

Phase B groundwork now exists as an opt-in library path:
`merger.GerritSubmitHost` reads the current patchset/tree, submits with its own
merger credentials using `wait_for_merge`, re-reads `MERGED` status and the
target branch head/tree, and never creates checks or votes. Because Gerrit's
REST commit response may omit a tree, deployments can inject a
`tree_resolver(commit_sha)` (for example via Git commit objects); the resolver
is required when the REST response lacks tree fields. The core Merger requires
a signed permit plus a configured `expected_adjudicator_principal` matching
the permit's `adjudicator_principal` for Gerrit; a missing/mismatched principal
still fails closed. Topic/relation-chain groups remain rejected in Phase A.

A 2026-12-23 private-lab validation (Docker Gerrit 3.10, project
`demo/change-harness`, local deterministic reviewer stub) closed the R1 path:
root-signed single-seat registry + DSSE attestation/quorum → signed
DecisionReceipt → cosign-signed R1 v0.2 candidate-tree permit → strict
in-container Node/cosign gate verification → `Verified +1` publication →
independent `change-harness-merger` account auto Submit → `MERGED` branch/tree
readback → signed LandingReceipt and `LocalLedger` state `RECEIPTED`. Negative
cases rejected mismatched heads/principals and unsigned permits. This is
lab-mechanism evidence only (deterministic stub, ephemeral keys, no real model
review or production root custody); production permit/principal issuance
wiring remains target.

## 8. Offline verification

```bash
PYTHONPATH=src python3 tools/gerrit_sandbox.py --matrix --json --require-pass
PYTHONPATH=src python3 -m unittest \
  tests.unit.hosts.test_gerrit_remote \
  tests.unit.hosts.test_gerrit_forge \
  tests.unit.hosts.test_gerrit_observations \
  tests.integration.hosts.test_gerrit_sandbox -v
```

The sandbox simulates gitweb parsing, lifecycle observations, fail-closed
mapping, durable dedupe, label/Checks/not-enforceable capability probes, and
XSSI decoding without contacting Gerrit. Live write smoke tests must use a
dedicated test project/change with explicit operator approval, never
`team/project` production data.
