# Host Adapters and Control Plane

Status: v0.1 experimental skeleton; the target service/Remote UI is a separate package/runtime in the same product repository (ADR 0041/0043), not live.

> See [ADR 0038](../../adr/0038-control-plane-boundary.md) and
> [directory-structure.md](../architecture/directory-structure.md): the host adapters are a
> pure library boundary; the FastAPI skeleton in `services/control-plane` is an
> experimental, optional service and not a gate dependency. The pure adapters
> now live in `src/change_harness/hosts/`; the service keeps webhook dispatch
> and settings and retains `control_plane.hosts.*` as a compatibility shim.
> Server/UI parts are not v0.1.

## Boundary

```text
ch core (host-neutral)
  policy / verify / evidence / r3 / root contract
  hosts/github.py, hosts/gitlab.py, hosts/gerrit.py, hosts/webhook.py

services/control-plane
  webhook dispatch / settings / status payloads / auth+tenant+credentials / single-tenant SQLite + Remote UI preview
  webhooks/__init__.py, settings.py, clients.py

templates/hosts/
  host-specific templates (GitHub base-ref reusable workflow/caller)
```

The core never imports a forge SDK. Host adapters normalize a webhook into
`change_harness.host_contract.HostEvent` and turn a `Decision` into a
host-specific status payload. The control plane does not merge code.

Identity provisioning is a separate onboarding boundary, not part of webhook
handling. [identity-provisioner.md](identity-provisioner.md) defines the
host-neutral `HostIdentityProvisioner` and result schema. The GitHub adapter
performs the App Manifest exchange through an injected HTTP transport and an
injected secret store; the install click remains manual. GitLab is contract-only
and Gerrit is unsupported. None of those adapters is a required check or a merge
authority.

## Host mapping

| Host | Event | Verdict surface | Merge execution |
|---|---|---|---|
| GitHub | `pull_request`, `merge_group` | check-run `change-harness/verdict` | merger App direct squash merge; auto-merge/merge queue target. `activate/enqueue` carry `entry_ref`/permit digest; `landing` carries `(attempt, fencing_token)`. The host must reject a stale fence or record weaker coverage. |
| GitLab | merge request webhook | commit status only | MR approval/merge train target |
| Gerrit | patchset/lifecycle observation or `ref-updated` (authenticated source required) | Checks or `Verified` label; enforcement must be preflight-proven | self-hosted submit remains authority; Phase B merger target |

GitHub/GitLab webhook secrets are verified with constant-time comparisons.
Gerrit has no native webhook HMAC: the push route accepts only a trusted
gateway token/mTLS, while polling and SSH `stream-events` are the preferred
authenticated sources. Adapters build request bodies but do not perform
network writes yet; private Gerrit preflight/capability probing is partial (see
[ADR 0054](../../adr/0055-private-gerrit-event-authenticity-and-provenance.md)
and the [private Gerrit runbook](../../operations/providers/gerrit-private.md)).

Every status payload includes a `decision_external_id` binding over
repo/base/head/head tree (when supplied)/check name/verdict/risk/evidence
digests. GitHub carries it as `external_id` and its check run is accepted only
when authored by the configured adjudicator App/installation, matching the
signed report and candidate head. GitLab and Gerrit have no equivalent
authenticated App identity in their status/label API, so their payloads carry
the binding string for audit only and are explicitly unsupported for App-bound
verdict acceptance by the merger until an equivalent author identity exists.
The PR-controlled shadow workflow publishes only `change-harness/shadow` with
`neutral`; it never emits the verdict context.

## Base-ref verification

Base-ref tests are the consumer's own tests from the trusted base commit. The
default execution path is host CI, not a duplicate control-plane test run:

1. A protected base workflow checks out the base SHA and the head SHA.
2. Base tests/configuration overlay the head workspace.
3. The trusted test command runs against head code without secrets.
4. The trusted workflow publishes evidence; the **gate/trusted publisher**
   verifies a gate-signed permit/evidence for the exact repo/base/head/tree
   before publishing the verdict. The **target** control plane never creates a
   green verdict from an injected decision; the current experimental
   `ControlPlaneService` still trusts the injected gate and is not allowed to
   publish production verdicts (ADR 0042/0043/0044).

`templates/hosts/github/base-ref.yml` has an active harness copy; the PPTForge
caller remains a template. Copyable templates are not the active workflow until
copied and pinned to an audited SHA.

## Remote UI and local root helper

The final-state Remote UI (separate hosted service, ADR 0041/0043) handles
OAuth, repository selection, evidence/audit, and **drafts** reviewer/grant
requests. The root signs grants; the UI cannot approve or merge. It never
receives GitHub App private keys, consumer root keys, reviewer keys, or
private GitLab tokens.

The local helper (`ch`/local UI) generates or uses an external/offline root
signer, signs root documents, and uploads public documents. A same-user OS
keychain is a convenience seal, not a boundary against a local agent
(ADR 0006/0042). The Remote UI only displays a one-time command/flow and
refreshes state.

## Security defaults

> Final-state target defaults, not current reference-repo enforcement. The live
> `main protection` ruleset requires only `test`, `test-311`, and
> `ledger-integrity`, with an `always` bypass and no `change-harness/verdict`
> check (#672 was closed without applying the control).

- Required checks: `quality (3.11/3.12/3.13)`, `base-ref`, and
  `change-harness/verdict`; `change-harness/root-approval` applies to
  C0/root changes; `render-preview` stays advisory.
- Merge: host-native auto-merge, never manual for R3.
- Hidden suites are optional and only enabled when the owner commits to
  maintaining them; base-ref tests are the default.
- App outage: verdict is blocking; root-signed waiver or admin bypass is an
  incident with an expiry and audit record.
