# doc-harness adopter example

Status: example only. Not a gate contract and not a supported install path.
For the executable path, use the
[doc-harness quickstart](../../../docs/operations/start/doc-harness-quickstart.md).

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

The verification profile lives at
[`profiles/doc-harness.json`](../../../profiles/doc-harness.json). It is a real
R0 docs profile (`static`, `docs`, `lint`, `link`, `build`) with `tests` added
for R1. It has no benchmark phase in `verify` or `merge`.

## `change-harness.yaml`

| Parameter | Value | Meaning |
|---|---|---|
| `mode` | `shadow` | Evaluate and report; never block a merge. |
| `autonomy` | `R0` | Start at the docs-only ceiling. R1-R3 stay closed. |
| `author` | omitted | Optional. Omit it to use the pull-request principal, or set the author (for example `author: kilo`). It is not a reviewer. |
| `reviewers` | `[]` | Optional for shadow and R0. Enforcement needs one independent reviewer seat; R1 and above need the configured quorum. |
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

1. **Bootstrap.** Copy the R0 profile and run `scripts/consumer_init.py` with
   `--mode shadow --autonomy R0 --profile auto`. Never copy another repository's
   root, keys, or `gates.lock`. Root and seat private keys stay offline and out
   of doc-harness. Start with no gate authority for agents.
2. **Shadow.** Run with `mode: shadow`. Shadow output is advisory: it records the
   predicted risk and evidence gaps but does not block, approve, or merge. Use it
   to repair path classification and ownership before anything depends on it.
3. **Enforce.** Promote to R0 enforcement only after shadow evidence is stable,
   an independent reviewer seat is wired, and the deployment's root approves the
   policy change. Raise `autonomy` by a policy change, not by editing this
   example.

The five commands and the `root: reference` (same-deployment pilot) versus
`root: own` (production) choice are in the
[quickstart](../../../docs/operations/start/doc-harness-quickstart.md).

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

Benchmarks and other heavy phases belong in `merge`, `daily`, or `weekly` only
when the deployment's cadence explicitly requires them. They are absent from the
shipped `verify` and `merge` cadences. If a project needs a benchmark in its
merge cadence, use an ECS self-hosted runner: it is untrusted compute, must stay
non-root, ephemeral, keyless, and must never run privileged merge or verify jobs.
See [`docs/operations/gate/ecs-runner.md`](../../../docs/operations/gate/ecs-runner.md).

## Validation

`make test` includes `tests/test_adopter_examples.py`, which loads
`ownership.example.json` through the generic policy loader and checks the
minimal YAML, and `tests/test_doc_harness_quickstart.py`, which loads the R0
profile and checks that the quickstart keeps the repository-rule writes in
`consumer-apply` rather than manual settings steps.