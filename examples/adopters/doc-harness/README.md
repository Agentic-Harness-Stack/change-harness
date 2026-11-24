# doc-harness adopter example

Status: example only. Not a gate contract and not a supported install path.

This directory shows the smallest Change Harness configuration a documentation
project can start from. It deliberately contains no gate policy. Change Harness
owns gate rules, risk classification, permits, and evidence. A doc-harness
deployment owns only its verification profile and, optionally, the paths it
treats as its own truth documents.

## Files

| File | Role | Required |
|---|---|---|
| `change-harness.yaml` | Minimal adopter parameters. | yes |
| `ownership.example.json` | Optional protected-path overlay for doc-harness truth docs. | no |
| `README.md` | Rollout guidance. | n/a |

## `change-harness.yaml`

| Parameter | Value | Meaning |
|---|---|---|
| `mode` | `shadow` | Evaluate and report; never block a merge. |
| `autonomy` | `R1` | Keep the first rollout at the R1 ceiling while the wiring is proven. |
| `author` | `kilocode` | The agent that bootstraps the integration. It is not a reviewer. |
| `reviewers` | two seats | Two independent reviewer seats; the role contract still forbids self-review and requires independence. |
| `profile` | `auto` | Derive the phase set from the effective verification profile instead of pinning commands here. |

There is no `policy` or `policy_overlay` key on purpose. Add an overlay only when
a path genuinely belongs to doc-harness and is not already covered by the
Change Harness C0 set. The usual deployment does not need one.

## `ownership.example.json` (optional)

This file is optional and must be treated as an overlay source, never as the
whole policy of a deployment. It is written as a complete policy document so
the generic loader (`change_harness.policy.load_policy`) can validate it. Copy
only the `c0` entries you actually need into your effective policy.

It protects only doc-harness truth documents:

- `GOVERNANCE.md`
- `AGENTS.md`
- `docs/process/**`
- `packages/doc-harness-contracts/**`
- `schema/**`

It intentionally does not mention another project's truth documents. Do not add
`PROJECT-PANORAMA` / `PROJECT-MAP` paths, `root/**`, workflow pins, lockfiles, or
another deployment's protected list. Those belong to that deployment or to the
Change Harness gate policy, not to a doc-harness overlay.

## Rollout: bootstrap, then shadow, then enforce

1. **Bootstrap.** Create this deployment's own root of trust and verification
   profile. Never copy another repository's root, keys, or `gates.lock`. Root
   and seat private keys stay offline and out of doc-harness. Start with no
   gate authority for agents.
2. **Shadow.** Run with `mode: shadow`. Shadow output is advisory: it records the
   predicted risk and evidence gaps but does not block, approve, or merge. Use it
   to repair path classification and ownership before anything depends on it.
   Keep the two reviewer seats independent of the author and of each other.
3. **Enforce.** Promote to enforcement only after shadow evidence is stable, the
   reviewer seats are wired, and the deployment's root approves the policy
   change. Raise `autonomy` by a policy change, not by editing this example.

## Why doc-harness does not own gate rules

Change Harness owns the gate: C0 classification, exact-tree and evidence checks,
permit issuance, the ledger, and merge authority. Those rules are deliberately
not configurable from an adopter YAML file; a doc-harness change cannot grant
itself authority by editing a local list. A doc-harness deployment owns only:

- its verification **profile** (which phases run at which cadence), and
- an optional **ownership** overlay for its own truth documents.

This split is the point of the example. The example is intentionally smaller
than a full policy because adding gate rules here would move authority into the
wrong repository.

## Heavy phases

Benchmarks, soak runs, and other heavy phases can use an ECS self-hosted runner.
That runner is untrusted compute: it must stay non-root, ephemeral, keyless, and
must never run privileged merge or verify jobs. See
[`docs/operations/ecs-runner.md`](../../../docs/operations/ecs-runner.md).

## Validation

`make test` includes `tests/test_adopter_examples.py`, which loads
`ownership.example.json` through the generic policy loader and checks that the
minimal YAML keeps only the bootstrap parameters.