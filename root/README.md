# Root of trust

`root/` is the constitutional layer of Change Harness.

**This directory is one deployment instance.** It is the self-hosting root of the
Change Harness repository itself, marked by `self-hosted.json`. It is not a template
and must not be copied into another project: the private key behind `trusted-*.pub`
and `trust-policy.bundle` is not yours, `gates.lock` pins this repository's files, and
`apps.yaml` names Apps installed on `Agentic-Harness-Stack` repositories. Each
consuming project runs its own ceremony — see [ADR 0007](../docs/adr/0007-root-is-per-deployment.md)
and [Consumer root onboarding](../docs/operations/start/consumer-root.md).

Only `*.example.*` files are shippable templates, and
`scripts/init_consumer_root.py --out <your-repo>` copies just those.

- It is C0: changes require the root principal.
- It contains public keys, signed policy bundles, gate pins, and revocations when present; `revocations/` is not present in the current tree.
- Private keys are never committed; the solo trustee key is offline.
- The v0.1 model is 1-of-1 (solo).
- The schema supports a later upgrade to 2-of-3 without changing the model.

## Files

- `trustees.yaml`: root principals and threshold.
- `authority.yaml`: seats, authority classes, autonomy ceiling, risk classes.
- `trust-policy.json` / `trust-policy.bundle`: root-signed trust policy.
- `gates.lock`: pinned gate/schema/public-key digests.
- `trusted-evidence.pub` / `trusted-permit.pub`: verifier keys.
- `standing-grants.example.json`: example C0-scoped grant, not a live root artifact.
- `lightweight-policy.example.json`: template for the lightweight GitHub-hosted layout; a consumer's root-signed `lightweight-policy.json` replaces the split `trust-policy.json` + `gates.lock` — see [Lightweight enforce](../docs/design/history/lightweight-enforce.md).
