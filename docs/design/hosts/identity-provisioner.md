# Host Identity Provisioner

Status: current. GitHub App Manifest provisioning is implemented offline;
GitLab is contract-only; Gerrit is unsupported. The local console Step 2
“身份与凭据” wizard consumes this boundary through a loopback callback and a
local `SecretStore`; it never asks the browser for App IDs, installation IDs,
permissions, private keys, or tokens.

> Decision record: [ADR 0051](../../adr/0051-host-identity-provisioner.md).
> Code: `src/change_harness/hosts/identity.py`,
> `github_identity.py`, `gitlab_identity.py`, `gerrit_identity.py`;
> local console: `src/change_harness/local_ui/identity_provisioner.py`,
> `api.py`, `server.py`, `assets/app.js`.
> Tests: `tests/unit/hosts/test_identity_provisioner.py`,
> `test_github_identity_provisioner.py`,
> `test_gitlab_gerrit_identity_contracts.py`,
> `tests/unit/test_local_ui_identity_consent.py`,
> `tests/integration/ui/test_ui_identity_provisioning.py`,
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

Local-only limitation: this HEAD has no OS keychain/vault integration in the
local console. `LocalSecretStore` is a local file-backed `SecretStore` fallback;
production/remote deployment should inject a keychain, vault, or signer-backed
store. The remaining platform actions are explicit: click Install on GitHub,
copy/import the private key into the `admission` environment secret (never the
browser), configure the environment branch/bypass/secrets, and import reviewer
public keys. `ch protection refresh` is only a secondary recheck after those
actions and is never presented as an install/registration action.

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
