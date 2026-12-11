# Factory, Product, and Consumer Modes

Status: active product boundary (2026-12-08).

> Managed mode is the final-state target (ADR 0041/0044), not live in v0.1; the
> reference repository remains the R0-only factory. There is no managed reviewer
> pool in either the current or target model.

`change-harness` is developed as a factory, released as a product, and consumed
as an independent deployment. The three modes have different trust rules.

## Roles

Consumer-side roles:

| Role | Uses the console | Responsibility |
|---|---|---|
| Consumer operator | yes | install/connect, choose repo, configure reviewers/grant, create root, enable checks |
| Reviewer / author | no | produce attestations and changes; receive verdicts |
| Change-harness maintainer | managed service only | operate the official App/control-plane |
| Self-hosted platform admin | advanced deployment only | run the control-plane and host adapters |

There is no separate "ordinary user" console. The consumer operator is the
only person who operates the control plane; advanced deployment controls are
folded into the same flow.

## Modes

- **Factory**: `change-harness` `main`. Fast development, direct pushes and
  admin bypass are allowed; the repository does not claim it is protected.
- **Product (target)**: immutable release tags. Wheel/container digests,
  manifests, release notes and rollback are required. The current `v0.1.0.dev0`
  release reports `immutable: false` and has no tag ruleset or rollback path;
  consumers pin an audited commit SHA today. Consumers pin a release, never
  `main`, once the target is live.
- **Consumer**: a separate deployment with its own root, review policy,
  standing grant, reviewers and evidence. The consumer does not inherit the
  factory or managed-service root.

## Managed and self-hosted

- **Managed (final-state target, not live in v0.1):** the project owns the
  Managed App and hosted control-plane in this same product repository (one
  version/release/SBOM/chart; ADR 0041/0043); the consumer installs the App and
  configures the repository. Root private keys remain local to the consumer.
  The local `ch ui` console is distinct from the service Remote UI.
- **Self-hosted (target):** the consumer runs the control-plane image/container
  and creates its own App via the GitHub App Manifest flow. The manifest flow is
  target; current App setup is manual. GitLab is token-backed; Gerrit is
  shape-only and has no HMAC/shared-token authenticity yet.

Both modes use the same host-neutral `ch` core and host adapters. There is **no
managed reviewer pool**: reviewers and their keys/tokens/runners are user-owned
(ADR 0041/0044); self-hosted deployments supply reviewers themselves.

## Consumer input contract

The target consumer operator decides only:

1. install/connect mode;
2. repository and branch;
3. reviewer seats (user-owned self-supplied; no managed pool, per ADR 0041/0044);
4. local root creation;
5. enablement.

Required checks, base-ref verification, sandbox/runtime, merge mode, evidence
retention, and break-glass rules are change-harness policy defaults owned by
the project's policy/security owners. Current `consumer_config` still accepts
merge mode/runtime/protections and `ch policy calibrate` adds consumer-owned
risk policy; narrowing to five decisions is target. A root-signed, time-bounded
waiver is target, not implemented.

## Root custody

- Public root documents live in the consumer repository.
- Private root keys are generated locally or by an external/offline signer; an
  OS keychain is a convenience seal, not a boundary against a same-user agent
  (ADR 0006/0042), and production roots use high-assurance custody.
- Managed control-plane and Remote UI read public root documents and draft
  repo/reviewer/grant requests; the root signs grants. They never hold root,
  reviewer, App, or GitLab keys (ADR 0043).

## Policy gaps

A consumer scenario not covered by policy is handled by adding a rule, test,
parity case and release in `change-harness`; it is not a permanent consumer
bypass.
