# ADR 0007: The root of trust belongs to each deployment

> **Current-state note (2026-12-11):** the reference repository has no active
> root; consumer adoption/marker rejection/live seat names remain target and are
> not current enforcement. ADR 0041/0044 App identity is also target. See the
> 2026-12-10 audit page for the current divergence.

## Status

Accepted. Applies to `root/`, to the CI paths that read it, and to how consuming projects onboard. **ADR 0040 (2026-12-09):** the reference repo has no active root; consumer deployments ship their own root; ADR 0035 is rejected as written. It does not change the solo 1-of-1 model, the C0 set, or the R0-only containment. **ADR 0041/0044:** qualifies per-deployment App identities for a project-owned Managed App installed per consumer, with separate adjudicator and merger Apps and one app-global private key in an HSM/KMS signer; private deployments retain their own App/bot identity.

## Context

Change Harness is delivered as an engineering artifact: code, schemas, policies, ceremony scripts, validators, and documentation. Consuming projects such as LegacyPilot and doc-harness adopt it to gate their own repositories.

The repository also ships a live root. That root is correct for this repository and wrong for every consumer:

| Fact | Where |
|---|---|
| Adjudicator App `5871655` and merger App `5875157`, installed on `Agentic-Harness-Stack/change-harness`, `Agentic-Harness-Stack/LegacyPilot`, and `Agentic-Harness-Stack/doc-harness` | `root/apps.yaml:3-4`, `root/apps.yaml:15-17`, `root/apps.yaml:22-23`, `root/apps.yaml:35-37` |
| One solo trustee `ralf003`, key `root-2026-01`, with a specific fingerprint | `root/trustees.yaml:5`, `root/trustees.yaml:7-9` |
| Trust anchors signed by that root key | `root/trust-policy.json`, `root/trust-policy.bundle` |
| Gate pins computed over this repository's own gate scripts and workflows | `root/gates.lock:17`, `root/gates.lock:34-35` |
| Verifier key pins tied to keys held in this deployment's environment | `root/gates.lock:29-31` |
| Workflows that read `root/**` through fixed relative paths | `.github/workflows/verdict.yml:138-139`, `.github/workflows/verdict.yml:315-317`, `.github/workflows/ci.yml:31` |
| Layout assumption that the repository root is two levels above `gates.lock` | `scripts/check_trust_policy.py:251` |

For a consumer, inheriting those files fails in three distinct ways:

- **Unexercisable root.** The consumer does not hold the private key behind `root/trustees.public.pem`, so its C0 authority cannot be exercised, while the tree still presents a valid, signed trust policy. The gate reports authority that nobody can use.
- **Stale pins.** `gate_scripts_digest` and `gate_workflows_digest` describe Change Harness's files. The consumer's first legitimate change fails the gate, and the cheapest-looking fix is to weaken the check instead of running a ceremony.
- **Foreign App identity.** `root/apps.yaml` names Apps installed on `Agentic-Harness-Stack` repositories. A consumer either cannot use them or installs an adjudicator it does not control and lets it write `verdict` checks on its own pull requests.

The template made this worse: `root/trustees.example.yaml` carried the factory's trustee id and key id, teaching inherited values as the default.

The underlying mistake is category confusion. A root key, a trustee list, a gate pin, and an App installation are deployment state. They were stored and described as if they were part of the shippable artifact, so "copy the repository" silently became "inherit someone else's constitutional authority".

## Implementation status (2026-12-11)

- `root/apps.yaml` names only the reference repository; LegacyPilot/doc-harness
  installation entries were removed. WorkBuddy is a community example, not a
  default consumer seat.
- Managed App HSM/KMS custody remains ADR 0044 target, not current.
- A valid self-hosted marker is rejected by `init_consumer_root`/pilot preflight,
  not by every `ch doctor` check.

## Decision

1. **The root is per deployment.** Every consuming project runs its own root ceremony, produces its own `trustees`, `authority`, `apps`, `gates.lock`, `trust-policy.json` and `trust-policy.bundle`, and signs with its own offline root key.
2. **The shippable surface is templates, schemas, scripts, and docs.** `root/*.example.*` files, `spec/` schemas, `scripts/ceremony/root_ceremony.ps1`, `scripts/ceremony/root_sign_policy.ps1`, `scripts/root_registry.py`, `scripts/check_trust_policy.py`, and the runbooks are the artifact. A signed trust policy and a populated `gates.lock` are not.
3. **This repository's live root is a self-hosting instance.** It is marked by `root/self-hosted.json`, it is never a default for another repository, and the marker must never appear in a consumer tree.
4. **Root resolution becomes explicit and fail-closed.** Tooling takes the root directory from configuration or an argument. A missing or incomplete root is an error, not a fallback to a checked-in default.
5. **App identities are per deployment.** The consumer creates, installs, and keys its own adjudicator and merger Apps on its own repositories. No App id, client id, or installation id is shipped as a default.
6. **Templates carry no real identity.** Example files use placeholders only.

## Migration

Ordered so that each step is independently verifiable:

1. This ADR and the consumer onboarding runbook (`docs/operations/start/consumer-root.md`).
2. Explicit root directory in `scripts/check_trust_policy.py` and in both workflows; remove the `<gates>/../..` inference.
3. `scripts/init_consumer_root.py` scaffolds a root from templates and never reads or writes private key material.
4. Templates completed and schema-validated; `scripts/doctor.py` checks the self-hosted marker in this repository and rejects it in a consumer tree.

## Consequences

- A consumer can no longer "just copy" a working gate. Onboarding starts with a ceremony. That is the point: an unexercised root is not authority.
- The factory keeps R0 auto-merge for its own documentation without implying that consumers inherit that ceiling.
- After step 2, a consumer who copies live `root/**` fails closed instead of silently verifying the factory's trust anchors.
- Onboarding cost rises: one offline ceremony, two App registrations, one environment with ten secrets, and one rule-set edit.
- Two classes of file become permanently distinguishable: `*.example.*` (shipped) and live root artifacts (per deployment). Documentation, `doctor`, and tests can enforce the distinction.

## Non-goals

- Does not change the 1-of-1 threshold, key rotation, revocation, or freeze.
- Does not lower C0 or open R1-R3.
- Does not create consumer keys or App registrations on the consumer's behalf.
- Does not move the root off the consumer's own forge or into this project.
