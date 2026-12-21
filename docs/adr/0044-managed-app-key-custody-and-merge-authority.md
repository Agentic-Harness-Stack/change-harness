# ADR 0044: Managed App key custody and merge authority

- Status: Accepted (owner direction), **Target**, 2026-12-09.
- Amends: ADR 0007 (per-deployment App identity), ADR 0041 (final-state Managed
  App), ADR 0004 (adjudicator and merger split).
- Related: ADR 0036, ADR 0042, ADR 0043, #672.

## Context

ADR 0041 proposed a project-owned Managed GitHub App for public GitHub, with
"installations and keys per deployment/environment". That is not how GitHub Apps
work: an App has one app-global private key; only installation access tokens are
per installation. The current `root/apps.yaml` already has adjudicator App
5871655 and merger App 5875157 installed on change-harness, LegacyPilot, and
doc-harness. There is no HSM/KMS, rotation, revocation, or break-glass decision.

A project-held merger key with `contents:write` is a vendor trust domain: one key
compromise could write every installed repository. The choice must be explicit.

## Decision

1. **Managed App model.** For public GitHub, the project owns a Managed App
   installed per consumer. The App private key is **app-global** and held in an
   HSM/KMS by a separate signer/publisher, never in the control plane, Remote UI,
   or the product repository. Installation access tokens are per installation
   and short-lived; there is no per-installation private key. Sharing one
   repository/build with the core does not put the key in the service process:
   the signer calls HSM/KMS and returns only short-lived installation tokens.
2. **Adjudicator/merger split.** The adjudicator App has `checks:write` and no
   `contents:write`; the merger App has `contents:write` and no `checks:write`.
   They use separate App IDs and separate keys. The adjudicator publishes the
   verdict; the merger verifies an active gate-signed permit/lease before merge and writes CONSUMED after confirmation.
3. **Vendor trust is explicit.** The project-held Managed App is a deliberate
   vendor trust domain for public GitHub. Its security review must cover HSM/KMS
   custody, key rotation/revocation, incident response, break-glass, audit, and
   per-installation isolation.
4. **Private deployments own their identity.** Self-hosted/private GitHub
   creates its own Apps; private GitLab uses a user-owned bot/token in a secret
   manager. No project key is installed on private deployments.
5. **Publisher/merge authority.** A check-run conclusion is never merge
   authority. The publisher may publish success only from a gate-signed
   permit/evidence bound to exact repo/base/head/tree; the merger verifies the
   permit and ledger consumption. No admin bypass without an incident record;
   #672 remains required.
6. **No service-held keys.** The control plane and Remote UI never hold App
   private keys, webhook secrets, root keys, reviewer keys, or private GitLab
   tokens. They request publication/signing from the separate signer; the
   browser sees none of these.

## Consequences

- ADR 0041's "keys per deployment" is corrected to one app-global key in an
  HSM/KMS with per-installation tokens.
- The Managed App becomes a reviewed vendor trust domain; private deployments
  keep their own identities.
- The adjudicator cannot merge and the merger cannot forge checks; both need
  their own security review.
- One image may contain the `ch` CLI and the server, but neither process holds
  the App private key; only the signer/HSM path signs.
- The service-authority slice moved App JWT signing and installation-token
  minting into `services/signer`; the control plane now receives only a
  short-lived installation token through `control_plane.signer_client`. The
  production path must not keep a private key in the control-plane package or
  this repository. One product repository changes build/deploy, not key
  custody.

## Alternatives

- **Consumer-owned App registration for public GitHub.** Avoids vendor-held keys
  but turns Managed onboarding into per-consumer App creation; not the Managed
  product target.
- **One project App for both checks and contents.** Rejected: one compromised key
  both judges and merges; violates the split.
- **Per-installation private keys.** Impossible for a GitHub App; only
  installation tokens are per installation.
- **Keep App keys in the control plane.** Rejected: a service compromise would
  be a global merge/check compromise.

## Review record

The App-key technical contradiction and the publisher authority were the top
security findings. This ADR resolves them at the design level; the HSM/KMS
custody, rotation, and break-glass runbooks still need the service security
review before production credentials.
