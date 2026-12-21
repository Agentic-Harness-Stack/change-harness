# ADR 0049: Upgrade bootstrap is independent of the gate it replaces

- Status: Proposed, **Target**, 2026-12-10. This ADR changes no v0.1
  behaviour until the owner accepts it and the implementation ships.
- Related: ADR 0007 (root is per deployment), ADR 0013 (C0 approval), ADR 0028
  and ADR 0031 (lost root), ADR 0033 (external establishment record), ADR 0034
  (pin move is a principal action), ADR 0037 (no-root reference bootstrap),
  ADR 0040 (v0.1 authority), ADR 0041/0043 (hosted control plane), ADR 0045
  (local-first evidence), ADR 0046 (root lifecycle), ADR 0047 (verifier
  provenance), ADR 0048 (evidence collection).

## Context

A consumer pins the reusable change-harness workflows by commit:

```yaml
uses: Agentic-Harness-Stack/change-harness/.github/workflows/change-harness-pr.yml@<pin>
```

Changing that pin is a deployment-configuration change, but it edits
`.github/workflows/**`, which this product classifies as C0. C0 requires the
consumer's current root key. That couples an **upgrade** to the **authority the
upgrade may need to replace**:

- if the consumer's root key is lost after use, every pin move is blocked;
- if the pinned gate has a defect, the fix is a C0 pin move, and the broken gate
  must approve its own replacement;
- an emergency rollback, a harness release-key rotation, or a re-onboarding
  hits the same shape.

ADR 0033 and ADR 0034 recognised the pin deadlock. ADR 0040 quarantined the
rescue/establishment path in v0.1; ADR 0046 proposes a versioned, thresholded,
expiring root lifecycle, but it assumes a valid root and checkpoint. Neither
defines how a deployment replaces a broken or unreachable pinned gate when the
old root cannot act. The result is a general bootstrap problem, not a LegacyPilot
problem: every consumer that loses its root after use, pins a defective
harness, or needs an out-of-band upgrade can reach it.

The product has no consumer data in its tree after the v0.1 quarantine; the fix
must keep it that way.

## Decision

### 1. Two authorities, two key sets

A deployment has two distinct authorities:

- **Root authority**: root/policy/gate trust, C0, root rotation and recovery.
  Keys, thresholds, expiry, and recovery follow ADR 0046. The root key is not
  the upgrade key.
- **Deployment/upgrade authority**: the right to select a **product-audited
  release** and move the consumer's pin. It is held by a **deployment owner
  key**, enrolled at onboarding and stored by the consumer, not by the product.
  It cannot change `root/**`, the policy, the trust root, or the gate logic; it
  can only move the pin to a commit the product has released and audited.

Losing the root key does not lose the deployment owner key. Losing the
deployment owner key does not grant root authority. Both can be thresholded;
the deployment owner key may be 1-of-1 with a recorded risk acceptance in
small deployments and 2-of-N in Standard/Regulated profiles.

### 2. Product-signed release manifest

The product publishes a signed release manifest:

```text
change-harness/release-manifest/v0.1
{
  "releases": [
    {"commit": "<40-hex>", "workflow_digest": "sha256:...",
     "min_consumer_caller": "sha256:...", "notes": "..."}
  ],
  "version": 1,
  "expires": "<RFC 3339>"
}
```

It is signed by the product release key. The consumer stores the release
public key and the manifest (or its digest) in its own repository at onboarding.
The product does not store consumer identities.

A pin move may target only a commit named by a manifest the consumer has
accepted. The manifest gives the deployment owner a bounded choice: audited
product code, not arbitrary commits.

### 3. Deployment pin record

The owner records the move in a consumer-owned, signed record:

```text
.change-harness/trust/pin-<from>-<to>.json
{
  "schema": "change-harness/deployment-pin/v0.1",
  "deployment": "<canonical owner/name>",
  "from": "<40-hex>",
  "to": "<40-hex>",
  "release_manifest": "sha256:<manifest-digest>",
  "workflow_digests": {"change-harness-pr.yml": "sha256:...",
                       "change-harness-verdict.yml": "sha256:..."},
  "nonce": "<unique>",
  "owner_key_id": "<key id>",
  "reason": "upgrade|rollback|bootstrap|release-key-rotation",
  "created_at": "<RFC 3339>"
}
```

The record is signed over its exact bytes by the deployment owner key. It is a
principal action outside the gate being replaced, bounded to the exact two
`uses:` lines and the selected manifest commit. It is single-use: the nonce and
`from`/`to` pair are checked against the consumer history.

### 4. Independent bootstrap verifier

The product ships a **bootstrap verifier** that does not execute the old pinned
gate. It verifies:

- the release manifest signature and expiry;
- `to` is in the manifest and the workflow digests match;
- the pin record signature, owner-key enrollment, nonce, and exact diff;
- `to` is at or above `from` and the consumer's caller digest is compatible;
- the target commit's own manifest/chains agree.

It emits a fixed check name (`change-harness/bootstrap`) and never issues a
normal verdict or permit. It is not a root authority and cannot change
`root/**`, the policy, or the gate beyond the selected pin.

The consumer ruleset requires `change-harness/bootstrap` for a **pin-move
shape** (only the two `uses:` lines plus the signed pin record/trust files). The
owner enables this verifier/check once at onboarding as a bounded setup action.
After that, upgrades are automatic owner-key actions; the old gate is not asked
to approve its replacement.

### 5. Flow

1. The product releases a manifest commit and publishes its signature.
2. The deployment owner selects a released commit, writes the pin record, and
   opens the pin-move PR.
3. `change-harness/bootstrap` verifies the manifest, record, nonce, and exact
   diff; the ruleset admits the pin move without the old verdict.
4. The new harness executes and resumes the normal verdict/merge path.
5. The consumer may rotate the pin again only with a new signed record and a
   new manifest selection.

A direct edit, a free-form owner bypass, a commit not in the manifest, a changed
workflow digest, or a record reuse is refused.

### 6. Lost root after use

The deployment owner key can move the pin to a harness that supports an
accepted establishment/root-lifecycle path (ADR 0033/0034 or ADR 0046). The root
rotation itself still requires the establishment/root authority; the upgrade
authority does not mint root authority. If v0.1 keeps the ADR 0040 quarantine,
the owner can still upgrade the harness and re-onboard; the product does not
claim automatic root recovery. What changes is that **a lost root no longer
bricks upgrades**, and a broken pinned gate no longer has to approve its own
replacement.

### 7. Security analysis

- The pin move is bounded to a product-signed manifest commit, exact workflow
  bytes, and a one-time owner record; it cannot install arbitrary code.
- The root/policy/gate trust is unchanged; the deployment owner key cannot alter
  `root/**`, the policy, or the trust root.
- No consumer data enters the product: the manifest/release key are product
  data; the pin record, owner key, and deployment identity are consumer data.
- Replay, downgrade, rollback-without-record, cross-deployment substitution,
  and workflow-digest drift are refused.
- Residual risk: a compromised deployment owner key can select any audited
  release (bounded choice), and a compromised root key can change root trust.
  Both are the deployment's trust roots; thresholds/HSM per ADR 0046 reduce the
  impact. A compromised product release key can sign a malicious manifest; the
  product release key must have its own HSM/threshold and expiry.

## Consequences

- A consumer can upgrade a broken or unreachable pinned gate without the old
  root key, using a bounded, signed, auditable owner action.
- The consumer ruleset needs a one-time bootstrap verifier setup; after that,
  pin upgrades are not C0 root approvals.
- The product must publish and sign release manifests and ship the bootstrap
  verifier; the v0.1 no-root wording must say that upgrades are independent of
  root recovery, not that upgrades require a root.
- ADR 0046 remains the root lifecycle; this ADR is the deployment upgrade
  lifecycle. They share keys only through explicit enrollment.

## Alternatives

- **Keep pin moves under C0 root approval (status quo):** rejected; a lost root
  or a broken gate deadlocks upgrades, and the gate is asked to approve its own
  replacement.
- **Re-onboard/redeploy for every upgrade:** rejected as the only path; it
  loses continuity and history.
- **Free-form owner bypass:** rejected; unbounded and unauditable.
- **Product-hosted registry as the runtime gate dependency:** rejected; it
  breaks the hermetic gate. A registry may mirror manifests, not decide.
- **Root manifest alone (ADR 0046):** insufficient; a valid root/checkpoint may
  not exist when the pin or gate is broken; the upgrade authority must be
  separate.

## Implementation and acceptance

This is a design decision, not an implementation claim. It changes no v0.1
authority until the owner accepts it. Implementation requires:

- the release manifest schema and product release-key ceremony;
- the bootstrap verifier and its fixed check name;
- the consumer onboarding runbook (owner key enrollment, manifest public key,
  one-time ruleset setup);
- tests for manifest signature/expiry, nonce replay, downgrade, exact diff,
  workflow-digest drift, owner-key rotation, lost-root upgrade, and a broken
  old gate;
- a migration path for consumers already pinned to a broken commit;
- a statement of the v0.1/current vs target status and the ADR 0040/0046
  interaction.

A deployment owner key is not a root key. This ADR does not grant root recovery;
it removes the circular dependency between a pin upgrade and the gate it
replaces.
