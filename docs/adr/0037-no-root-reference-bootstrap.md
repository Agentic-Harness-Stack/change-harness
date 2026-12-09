# ADR 0037: No-root bootstrap for the reference repository

- Status: Accepted (owner bootstrap), 2026-12-08; **Current/transitional**;
  expires at root ceremony/cutover per ADR 0042; #672 was closed without
  applying the control, so the ruleset still lacks the verdict/root-approval
  check.
- Related: ADR 0036, #661, #672, `root/authority.yaml`.

## Context

The reference repository currently has no active root private key. The public
trustees bundle and `root/gates.lock` exist, but no holder can produce the
offline signature. The `main protection` ruleset is active, but #672's
required verdict/root-approval check is absent, so that check is advisory here;
#672 was closed without applying the control. The project still needs to land
the minimal-C0 transition (#661) to shrink C0 and pin policy material.

## Decision

Until a root key is provisioned for this repository:

- C0 changes in this repository are merged by the repository owner using the
  normal CI checks and review; the owner records the bootstrap in the PR.
- This repository does not claim the C0 root-approval path was exercised.
  Consumer deployments with their own root and the universal floor still do.
- `policies/change-harness.policy.json` keeps C0 as the intended model;
  `ch observe` may still report C0/BLOCKED. The owner override is an explicit
  bootstrap exception, not a new auto-merge tier.
- #661 is the first change under this exception.
- This ADR is superseded when a root private key is installed and root approval
  is exercised; at that point C0 merges require the signature again.

## Consequences

- The reference repo can keep moving without an offline key, but its own merge
  history is not proof of the root path. The consumer/universal-floor path
  remains the product proof.
- #672 was closed without applying the control; the required
  verdict/root-approval check and merge queue remain target, so the gap is
  still open.
- No policy or test change is made by this ADR; it is a bootstrap record.

## Alternatives considered

- **Generate a new root key now.** Deferred: the owner has no key and does not
  want one at this stage.
- **Demote the self-policy to R3.** Rejected: it would erase the target model
  instead of recording the exception.
- **Merge without a record.** Rejected: it would leave the README and ADR 0036
  claims false.
