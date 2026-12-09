# Factory, Product, and Consumer Modes

Status: active product boundary (2026-12-08).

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
- **Product**: immutable release tags. Wheel/container digests, manifests,
  release notes and rollback are required. Consumers pin a release, never
  `main`.
- **Consumer**: a separate deployment with its own root, review policy,
  standing grant, reviewers and evidence. The consumer does not inherit the
  factory or managed-service root.

## Managed and self-hosted

- **Managed**: the project runs the official GitHub App and control-plane.
  The consumer only installs the App and configures the repository. Root
  private keys remain local to the consumer.
- **Self-hosted**: the consumer runs the same control-plane image/container and
  creates the App via the GitHub App Manifest flow. GitLab/Gerrit use their
  webhook/token equivalents.

Both modes use the same host-neutral `ch` core and host adapters. A managed
reviewer pool may fill R3 reviewer seats by default, but the operator can
replace it; self-hosted deployments must supply reviewers themselves.

## Consumer input contract

The consumer operator decides only:

1. install/connect mode;
2. repository and branch;
3. reviewer seats (user-owned self-supplied; no managed pool, per ADR 0041/0044);
4. local root creation;
5. enablement.

Required checks, base-ref verification, sandbox/runtime, merge mode, evidence
retention, and break-glass rules are change-harness policy defaults owned by
the project's policy/security owners. Consumers do not freely choose them.
A root-signed, time-bounded waiver is the only override.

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
