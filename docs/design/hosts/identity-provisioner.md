# Host Identity Provisioner

Status: current. GitHub App Manifest provisioning is implemented offline;
GitLab is contract-only; Gerrit is unsupported. The local console Step 2
“身份与凭据” wizard consumes this boundary through a loopback callback and a
local `SecretStore`; it never asks the browser for App IDs, installation IDs,
permissions, private keys, or tokens.

> Decision record: [ADR 0051](../../adr/0051-host-identity-provisioner.md).
> Code: `src/change_harness/hosts/identity.py`,
> `github_identity.py`, `gitlab_identity.py`, `gerrit_identity.py`,
> `environment_sync.py`, `github_admin.py`;
> local console: `src/change_harness/local_ui/identity_provisioner.py`,
> `api.py`, `server.py`, `assets/app.js` (unchanged frontend).
> Tests: `tests/unit/hosts/test_identity_provisioner.py`,
> `test_github_identity_provisioner.py`,
> `test_gitlab_gerrit_identity_contracts.py`,
> `test_environment_secret_sync.py`, `test_github_admin_transport.py`,
> `tests/unit/test_local_ui_identity_consent.py`,
> `tests/integration/ui/test_ui_identity_provisioning.py`,
> `tests/integration/ui/test_ui_environment_secret_sync.py`,
> `tests/ui/production/identity-wizard.spec.ts`.

## Why

Manual GitHub App setup is operator-level: create two Apps, fill permissions,
download two private keys, record two App IDs and two installation IDs. The same
procedure does not exist on GitLab or Gerrit. The provisioner layer makes the
role split and secret boundary host-neutral, then lets each host describe the
flow it actually has.

## Interface

```text
HostIdentityProvisioner
  role_profile(role) -> RoleProfile
  begin(request)      -> BeginIdentity   # consent URL + local transaction
  complete(callback)  -> IdentityResult  # exchange/callback validation
  verify(identity)    -> IdentityResult  # installation + permission check
  revoke(identity)    -> IdentityResult  # secret refs and host cleanup
```

The result schema is `change-harness/host-identity/v0.1`:

| Field | Meaning |
|---|---|
| `role` | `adjudicator` or `merger` |
| `host` | `github`, `gitlab`, or `gerrit` |
| `status` | `missing`, `consent_pending`, `created`, `installed`, `verified`, `error` |
| `metadata` | Non-secret host facts (App ID, slug, access level, scopes) |
| `secret_refs` | Pointers such as `github/adjudicator/123/private-key` |
| `permissions` | Neutral capability/level grants |
| `installation_id` | Host installation identifier when one exists |
| `consent_url` | Create/install URL the human must open |
| `callback_url` | Loopback callback for the local flow |
| `blockers` | Safe, operator-readable reasons completion is pending or failed |

`IdentityResult.to_dict()`/`to_json()` are the only serialization paths. They
reject metadata keys and values that look like PEM, GitHub tokens, GitLab
tokens, or Google access tokens. No private key, client secret, webhook secret,
or installation token is ever placed in the schema.

## Role profiles

| Capability | Adjudicator | Merger |
|---|---|---|
| `publish_verdict` | write | read |
| `merge` | none | write |
| `write_contents` | none | write |
| `read_contents` | read | read |
| `read_changes` | read | write |
| `read_metadata` | read | read |

The profile has both a required set and a hard maximum. Verification fails when
a required grant is missing *and* when an observed grant exceeds the maximum, so
an adjudicator with `contents: write` or a merger with `checks: write` cannot be
reported as healthy.

## GitHub App Manifest flow

1. `begin` generates a one-time state and S256 verifier, stores the transaction,
   and returns the prefilled create URL for the user or organization. The
   manifest disables webhooks and requests only the role's permissions.
2. The human clicks Create. GitHub redirects to the loopback `redirect_url` with
   `code` and `state`.
3. `complete` consumes the state/verifier, exchanges the code at
   `POST /app-manifests/{code}/conversions`, stores App ID/private key/client
   secret/webhook secret through `SecretStore`, and returns the install URL with
   status `created`.
4. The human clicks Install. GitHub redirects to the loopback `setup_url` with
   `installation_id` and `setup_action`; the same one-time state binds the
   callback. The result is `installed`.
5. `verify` asks an injected signer-backed inspector for installation
   permissions and repository selection, compares them to the role maximum, and
   returns `verified` or `error`.

GitHub does not provide an endpoint that installs an App onto a repository.
The adapter therefore never moves from `created` to `installed` on its own. The
capability descriptor sets `install_automation: false` and the result carries a
blocker saying a human click is required.

The manifest conversion endpoint does not use PKCE. The verifier is an S256
loopback binding: it proves the callback belongs to the process that started the
flow, but it is not presented as GitHub OAuth PKCE. `state` is consume-once,
TTL-bound, and compared in constant time; redirects are accepted only on
`127.0.0.1`, `localhost`, or `::1` with an explicit port.

## Host comparison

| Host | Identity kind | Create/consent | Verdict surface | Merge authority | Live support |
|---|---|---|---|---|---|
| GitHub | App Manifest | GitHub create + install clicks | check-run | separate merger App | implemented, offline-tested; not live-verified |
| GitLab | Bot/service account + project/group token | Manual token, webhook, protected variable | commit status | separate bot + protected branch | contract-only |
| Gerrit | Service account + HTTP credentials | Manual service account | `Verified` label/comment | `Submit` permission | unsupported |

### GitLab

The contract asks for a dedicated bot/service account, an `api`-scoped project
or group access token, a protected variable or secret-manager entry, a
merge-request webhook, and commit-status publication. Adjudicator and merger are
separate bots. The contract is honest about the limitation: GitLab token scopes
are broad, so the split is enforced by bot identity, project role, and protected
branches, not by a `checks:write` equivalent.

### Gerrit

The contract models a service account with HTTP credentials. The adjudicator
votes `Verified` and comments; the merger has `Submit` authority and is not a
`Verified` voter. No App manifest, install callback, or token exchange exists,
so every operation returns an unsupported blocker instead of a fake flow.

## Secret handling

| Rule | Implementation |
|---|---|
| No raw material in results | `IdentityResult` has only `SecretReference` values |
| No raw material in logs | `ManifestConversion` and `IdentityCallback` hide secret-bearing fields from `repr`; errors use fixed safe text |
| Storage is injected | `SecretStore`; production must use keychain/vault/signer custody |
| Failures roll back | If the second/third secret write fails, earlier writes are deleted and the result is `error` |
| Revocation is explicit | `revoke` deletes references and, when an admin port exists, the installation; missing admin capability is a blocker, not a success claim |

## Admission environment secret sync

`change_harness.hosts.environment_sync` owns the host-neutral preview/confirm
state machine for the `admission` environment and the legacy ten
`CHANGE_HARNESS_*` environment secrets, plus optional minimal GitHub Actions
provider/reviewer secrets and non-secret variables derived from
`.change-harness/reviewer-plan.json` through
`change_harness.hosts.reviewer_providers`. Host access is behind the
`EnvironmentAdminTransport` protocol. The local production implementation,
`GhCliGitHubAdminTransport`, uses an already-authorized local `gh` login:
`gh auth status` checks authentication, `gh api -i --input -` sends non-secret
environment/branch-policy payloads on stdin, `gh secret set NAME --env
admission --repo OWNER/REPO` receives the secret value on stdin, and
`gh variable set NAME --env admission --repo OWNER/REPO` receives the
non-secret variable value on stdin. It never calls `gh auth token`, reads or
returns a token, puts a secret value in `argv`, or echoes subprocess output.
Errors contain only fixed text and HTTP statuses.

The local console API is backend/domain only; no frontend asset changed:

| Route | Behavior |
|---|---|
| `GET /api/v1/repos/{repo_id}/identity/environment` | Opaque read-only status document `change-harness/environment-sync-status/v0.1`; local metadata/SecretStore availability only, no network/token read, no secret values. |
| `POST .../identity/environment/sync` with `{"preview": true}` | Read-only preview `change-harness/environment-secret-sync/v0.1` plus a short-lived HMAC `preview_token` bound to repo and non-secret plan digest. No transport write is called. |
| `POST .../identity/environment/sync` with `{"preview": false, "preview_token": "..."}` | Rebuilds the plan, checks the token/digest, refuses stale plans, then creates/updates the environment and branch policy and sets the mapped secrets. |

Only `preview`, `preview_token`, and optional `branch` are accepted; any
secret-like field is rejected. The protected branch is `change-harness.yaml`'s
`branch` (falling back to `main`); `environment.deployment_branch` must equal it,
the environment name must be `admission`, and the workspace repo, configured
repo, git remote, and authenticated GitHub repo must agree. `branch` input that
does not match the protected branch is refused. The environment is configured
with `can_admins_bypass: false` and custom deployment branch policy
`protected_branches: false`, `custom_branch_policies: true`, then branch
policies converge to exactly the protected branch (missing added, others
removed). Placeholder/missing `root/apps.yaml` identities, incomplete identity
records, missing repo visibility, and missing/placeholder required App secrets
refuse the operation.

Secret mapping is exact and never invented:

| Names | Source |
|---|---|
| `CHANGE_HARNESS_APP_ID`, `CHANGE_HARNESS_INSTALLATION_ID`, `CHANGE_HARNESS_MERGER_APP_ID`, `CHANGE_HARNESS_MERGER_INSTALLATION_ID` | Non-placeholder `root/apps.yaml`, checked against persisted local identity records when present. |
| `CHANGE_HARNESS_APP_PRIVATE_KEY`, `CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY` | Local `SecretStore` refs from the identity record, or canonical `github/<role>/<app_id>/private-key` refs. |
| `CHANGE_HARNESS_EVIDENCE_KEY`, `CHANGE_HARNESS_EVIDENCE_PASSWORD`, `CHANGE_HARNESS_PERMIT_KEY`, `CHANGE_HARNESS_PERMIT_PASSWORD` | Local `SecretStore` refs (`change-harness/admission/evidence-key`, `evidence-password`, `permit-key`, `permit-password`) when present; otherwise reported in `missing_secrets`. |
| `CHANGE_HARNESS_KILO_API_KEY` (only when a `kilo-cloud` GitHub Actions seat is configured) | Local `SecretStore` ref `change-harness/provider/kilo-api-key` (or injected provider reference override); workflow runtime env `KILO_API_KEY`. |
| `CHANGE_HARNESS_WORKBUDDY_API_KEY` (only when a `workbuddy-code-cli` GitHub Actions seat is configured) | Local `SecretStore` ref `change-harness/provider/workbuddy-api-key` (WorkBuddy personal `ck_...`); workflow runtime env `CODEBUDDY_API_KEY`. |
| `CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY` (one per `runner_location=github-actions` seat) | Local reviewer key ref `reviewer/<repo_id>/<seat>/private-key`; `<SEAT>` is uppercase with non-alphanumerics replaced by `_`. Missing keys are blockers. |
| Variable `CODEBUDDY_INTERNET_ENVIRONMENT=internal` (for `workbuddy-code-cli` GitHub Actions seats) | Non-secret provider-preset region variable; written to the same environment through `set_environment_variable`; included in preview/status/audit without any secret value. |

Responses carry only names, sources, availability, safe reasons, actions, and a
plan digest over non-secret fields. Secret values remain in memory between the
local secret store read and the transport write; previews, errors, logs, reprs,
`root/apps.yaml`, and the non-secret `environment-sync-*.json` audit record
under the state directory never contain values. Required App secrets (the six
App values), selected provider API credentials, and GitHub Actions reviewer
private keys must be available before confirm writes anything; missing groups
are reported as explicit blockers without inventing values. Missing or
placeholder signing secrets are skipped and reported; confirmation then returns
`status: partial`, `complete: false`, and the remaining names rather than
inventing values. Reviewer plans without provider/runner fields keep the exact
legacy ten-secret mapping. Re-running with the same state converges idempotently:
environment/branch writes disappear when already correct and all available
secrets/variables are re-set through GitHub's idempotent set operation because
secret values cannot be read back. `protected`, `verified`, and
`protection_claimed` are always `false`; only `ch protection refresh` can verify
protection.

Provider credentials are stored only through the local SecretStore (the
`POST /api/v1/repos/{repo_id}/actions/provider-credentials` backend action
accepts `provider` and `api_key` and returns only provider, GitHub secret name,
runtime env name, and reference). The plan schema rejects API-key values and
`ck_`/`sk_`-like material; Enterprise/Agent/Session provider fields are required
only for the optional `workbuddy-managed-agent` provider and are rejected for
`workbuddy-code-cli`.

## Limits

- The GitHub adapter is not live-verified against github.com at this HEAD.
- Permission verification depends on the signer/installation-token inspector
  from ADR 0044; this package does not hold a private key or mint a token.
- The App registration itself is not deleted by `revoke`; deleting the App is a
  manual GitHub settings action.
- GitLab and Gerrit are contracts, not live implementations, and are marked as
  such in `HostCapabilities.live_support`.


## Local console integration

The local console Step 2 renders only two primary identity actions:
`创建准入身份` (adjudicator) and `创建合并身份` (merger). Permissions, secret
names, and the host contract are read-only; the page has no App ID,
installation ID, permission-table, private-key, or token inputs.

| Step | Local console behavior |
|---|---|
| Host detection | Classify the checkout remote as `github`, `gitlab`, `gerrit`, or `unknown`. GitLab and Gerrit render adapter guidance, not a fake GitHub App/install button. |
| Begin | `POST /api/v1/repos/{repo_id}/identity/begin` with `{"role": "adjudicator"|"merger"}` calls the host-neutral provisioner and returns the GitHub Manifest create URL. Only `role`, `owner_kind`, and `owner` are accepted; secret fields are rejected. |
| Callback | `GET /identity/callback` on loopback consumes the one-time state bound to the local transaction, exchanges the manifest code through the injected `HttpTransport`, stores credentials through the local `SecretStore`, and redirects back to Step 2. Wrong, duplicate, or replayed states return `400`. |
| Auto-record | On `created`/`installed` callbacks the server atomically records non-secret slug/App ID/installation ID into `root/apps.yaml`; placeholders and `installation_id: 0` are never counted as installed. |
| Installation | The `created` result carries the GitHub install URL and a blocker; the UI turns it into `打开 GitHub 完成安装`. The human Install click is explicit because GitHub has no install API. |
| Verification | Without an injected signer/installation-token inspector, install callback stops at `installed` with a blocker. The UI shows `已安装，未验证权限` and never `已验证` or `已受保护`. |
| Local state | `LocalIdentityService` persists non-secret `IdentityResult` documents under the per-user state directory and one-time consent transactions under its `consents/` subdirectory. `LocalConsentStore` writes one JSON file per state (filename hashed from the state, directory `0700`, file `0600`) with temp-file + `fsync` + atomic replace. The S256 verifier lives only in that protected record, never in logs, results, or `identity-*.json` files, and no private key or token material is written there. TTL and one-time consumption are enforced on callback; expired records are pruned on startup/read/write and corrupt records fail closed. A console restart therefore preserves in-flight manifest/install callbacks until they expire or are consumed. |
| Secret storage | `LocalSecretStore` writes credential material outside the checkout under the state directory with `0600` files, keyed by hashed reference names. Responses, state files, and `root/apps.yaml` carry references only; tests assert marker strings never leak. |
| Environment sync | `identity.environment.sync` exposes opaque local readiness/status; `GET .../identity/environment` and `POST .../identity/environment/sync` preview/confirm the `admission` environment and mapped secrets through an injected `EnvironmentAdminTransport` (default local `gh` credential transport). Non-secret audit records and tests never carry values; missing signing secrets are reported, never invented. |

Local-only limitation: this HEAD has no OS keychain/vault integration in the
local console. `LocalSecretStore` is a local file-backed `SecretStore` fallback;
production/remote deployment should inject a keychain, vault, or signer-backed
store. The remaining platform actions are explicit: click Install on GitHub,
import any missing evidence/permit signing values into the local SecretStore and
sync the `admission` environment (preview then confirm; the browser still never
receives values), and import reviewer public keys. `ch protection refresh` is
only a secondary recheck after those actions and is never presented as an
install/registration action.

Host guidance in Step 2:

- **GitLab**: independent bot/service account per role, `api` access token,
  protected variable/secret manager, merge-request webhook, and protected
  branch/commit-status separation; no GitHub App URL or install button.
- **Gerrit**: unsupported; service account + HTTP credentials, `Verified` vs
  `Submit` separation, and no manifest or install flow.
- **Unknown remote**: explicit blocker to configure a GitHub/GitLab/Gerrit
  remote; no fabricated flow.

The admitted scope is honest: the local UI does not claim installed or verified
until the matching callback succeeds, does not count placeholders, and does not
claim protection from identity metadata alone.
