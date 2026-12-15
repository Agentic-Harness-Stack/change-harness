# ADR 0051: Host-neutral identity provisioning for onboarding

- Status: Accepted (owner direction), 2026-12-14.
- Implementation: partial. GitHub App Manifest adapter implemented offline;
  GitLab contract-only; Gerrit unsupported.
- Related: ADR 0004 (adjudicator/merger split), ADR 0006 (local agent boundary),
  ADR 0041/0043/0044 (Managed App and hosted-service target).

## Context

The onboarding guide requires an operator to create two GitHub Apps by hand,
transcribe permissions, download private keys, record App IDs and installation
IDs, and install each App. That is operator-level work, easy to get wrong, and
it does not generalize: GitLab has bot/service-account tokens, and Gerrit has
service accounts with HTTP credentials and label permissions.

The role split is load-bearing. The adjudicator publishes the verdict with
`checks: write` and must not merge or write contents. The merger writes contents
and merges, and must not publish verdicts. Any helper that produces credentials
must preserve that split rather than offering one broad token.

## Decision

1. **One host-neutral contract.** `change_harness.hosts.identity` defines
   `HostIdentityProvisioner` with `role_profile`, `begin`, `complete`, `verify`,
   and `revoke`. Adapters return `BeginIdentity`/`IdentityResult`; they never
   return private keys or tokens. The two canonical profiles are
   `adjudicator` (publish verdict, read contents/changes/metadata; no merge, no
   contents write) and `merger` (merge, contents write; no verdict write).
2. **Shared result schema.** `change-harness/host-identity/v0.1` carries role,
   host, status (`missing`, `consent_pending`, `created`, `installed`,
   `verified`, `error`), non-secret metadata, permission grants, installation
   ID, consent URL, callback URL, blockers, and *secret references*. Result
   construction rejects metadata that looks like raw key or token material;
   secret bytes go only to an injected `SecretStore`.
3. **GitHub uses the App Manifest flow.** The adapter generates a role-specific
   manifest (adjudicator: `checks: write`, `contents: read`; merger: `contents:
   write`, `pull_requests: write`, `checks: read`), builds the prefilled create
   URL, exchanges the callback code for App ID/private key/client secret/
   webhook secret, stores them behind references, and returns the install URL.
   Installation still requires a human click: GitHub has no install API. The
   adapter does not claim otherwise.
4. **Callback security is local.** The create URL and install URL carry an
   unguessable one-time state. The local consent store consumes state once,
   enforces a TTL, and requires the S256 verifier for the manifest callback.
   Redirects are loopback-only (`127.0.0.1`, `localhost`, `::1`, explicit port).
   GitHub's manifest conversion endpoint does not consume PKCE; the verifier is
   a local loopback binding and is documented as such.
5. **Verification is injected.** App JWT signing and installation-token minting
   stay outside this package. A signer-backed `InstallationInspector` returns
   non-secret permission metadata; the adapter compares it with the role profile
   and rejects missing or overbroad grants. Without an inspector the status
   stops at `installed` with a blocker, rather than claiming `verified`.
6. **GitLab is a contract, not a fake flow.** The adapter models a dedicated
   bot/service account, project or group access token (`api` scope), protected
   variable/secret storage, merge-request webhook, and commit status. It states
   the platform limitation: token scopes cannot separate status publication
   from merge authority, so separation requires distinct bot identities, roles,
   and protected branches.
7. **Gerrit is unsupported.** The adapter models the service-account/HTTP
   credential and `Verified`/`Submit` labels, and every operation reports that
   no live implementation exists. It has no manifest or install flow.

## Alternatives

| Alternative | Why rejected |
|---|---|
| GitHub-only helper with hard-coded GitHub fields | Does not generalize to GitLab/Gerrit; the onboarding problem returns for the next host. |
| One App with checks + contents write for both roles | One compromised identity judges and merges; violates ADR 0004/0044. |
| Return the private key to the caller so the UI can save it | Puts key material in the UI/browser/log path; conflicts with ADR 0006/0044. One-time delivery to a secret store is the boundary. |
| Claim the manifest flow also installs the App | False: GitHub exposes no install endpoint. The status stops at `created` and the docs say a human click remains. |
| Treat GitHub PKCE as an OAuth exchange | The manifest conversion endpoint does not accept PKCE; claiming otherwise would be a security fiction. |

## Consequences

- Onboarding can prefill both Apps without an operator retyping permissions,
  while the install clicks remain explicit.
- The result schema is safe to persist or display; secret managers own material.
- GitLab and Gerrit consumers get an honest capability contract instead of an
  unusable copy of the GitHub flow.
- The GitHub adapter is implemented and unit-tested but not live-verified at
  this HEAD; `live_support` is `implemented_unverified`.
- Production verification still requires the signer/HSM path from ADR 0044.
