# Root policy: draft the risk classification a tree will be gated by

Status: active (2026-12-08). The command is `ch root policy`; this page is its
runbook. Background: [ADR 0014](../adr/0014-consumer-risk-policy-ownership.md)
(the consumer owns its classification) and
[ADR 0023](../adr/0023-live-root-placeholder-scope.md) decision 3
(`root/policy.json` is not a scaffold placeholder, and its absence is not a
failure).

## When you need this command

A tree is classified by the first policy the gate can discover, in this order:

1. `policies/change-harness.policy.json`, if it is a file;
2. otherwise the single `policies/*.policy.json`, if there is exactly one.

`ch bootstrap` already writes `policies/consumer.policy.json` (an overlay that
`extends: universal`, per ADR 0014) so that **a freshly bootstrapped consumer
classifies out of the box** and does not need this command:

```
$ ch bootstrap --repo owner/name
$ python -c "from change_harness.audit import _discover_policy; ..."
discovered: policies\consumer.policy.json
```

You need `ch root policy` when **neither** of those is true of your tree, or
when the shipped overlay is too coarse for the layout you actually have:

- a tree that did not go through `ch bootstrap` (hand-wired workflows, an
  older consumer, a repository the harness only partially manages);
- a repository with several `policies/*.policy.json` files, where discovery
  returns `None` and nothing classifies;
- a consumer that wants its directories classified one by one instead of
  inheriting the floor and adding demotions.

Point the gate at what it wrote with the explicit override whenever discovery
would not find it: `ch observe --policy <path>` and `ch why --policy <path>`
both take the file directly (`--policy` is required for `why`).

## What the command does

`ch root policy` **drafts** a policy; it does not apply a decision on your
behalf. Three properties matter:

1. **The draft comes from the directories that exist.** Discovery is shallow on
   purpose: it takes the first two path components of the repository's own
   directories and buckets the conventionally named ones (`deploy`, `infra`,
   `migrations` → R3; `src`, `lib`, `api` → R2; `tests`, `docs` → R0). Nothing
   is inferred from file contents, git history, or a network call, so the same
   tree always yields the same draft.
2. **The draft is validated before it is shown.** It is checked against
   `spec/v0.1/policy-profile.schema.json` and then actually loaded through
   `load_policy()`. Either failure aborts with the offending field named and
   **nothing on disk**. A draft that cannot be loaded is not written at all,
   rather than written and explained.
3. **Nothing is written without `--apply`.** Without the flag the draft is
   printed as JSON for review, which is what you want on the first run.

The flags, and the defaults that matter:

| Flag | Default | What it changes |
|---|---|---|
| `--root PATH` | nearest ancestor holding `change-harness.yaml` or `.git` | which tree is scanned |
| `--apply` | off (print only) | write the draft |
| `--out PATH` | `<root>/root/policy.json` | where `--apply` writes |
| `--profile NAME` | the repository directory name | the profile name recorded in the policy |
| `--default-risk {R0,R1,R2,R3,C0}` | `R1` | the class of a path no rule matches |
| `--force` | off | replace an existing policy file (refused by default) |
| `--schema PATH` | the shipped `spec/v0.1/policy-profile.schema.json` | validate against a different schema |
| `--json` | off | print the draft and the paths as JSON |

### Why `default_risk` is `R1`

`R1` is the strictest tier that still admits a review-only path. `C0` would
make every path the drafter did not enumerate undefined-until-edited, which is
the failure this command exists to prevent; `R2` would block a typo fix in an
unlisted file. Raise it with `--default-risk` when the repository is more
sensitive than that.

## Run it

```bash
# 1. Look at the draft. Nothing is written.
ch root policy

# 2. Read the printed policy. The interesting lines are `default_risk` and
#    whichever of c0/r1/r2/r3 got the directories you actually care about.

# 3. Write it to root/policy.json.
ch root policy --apply

# 4. Confirm what now exists.
ch root policy --json
```

The JSON form is the one to record: it reports `exists`, the `output` path, and
the `policy` document it just validated (`"ok": false` with a
`"field"` when validation fails), so a reviewer can diff the draft against the
file on disk without re-running the derivation.

`--force` is for the second and later drafts. The first `--apply` will not
silently overwrite a policy someone reviewed, and the refusal names the file.

## What it deliberately does not do

- **It does not sign, and it is not a root artifact.**
  `root/policy.json` is a policy document, validated by `load_policy()` at gate
  time. Signing is for `root/trust-policy.json` (`ch root sign`), which is a
  different file with a different job. Do not sign this one and do not put it
  in the trust policy.
- **It does not change the discovery order.** If `policies/change-harness.policy.json`
  or a single `policies/*.policy.json` exists, that is what the gate loads
  unless you pass `--policy`. Writing `root/policy.json` alongside one of those
  does nothing on its own — check discovery first.
- **It does not cover paths you have not created.** A directory added later is
  classified by `default_risk` until a later `ch root policy --force` run picks
  it up. Keeping `default_risk` at `R1` is what makes that safe: an
  unclassified path is reviewed, not auto-merged.
- **It does not choose your autonomy ceiling.** The draft records the ceiling
  it reads from the tree; changing it is an authority change
  (`root/authority.yaml`), made on purpose.

## What `ch doctor` will and will not say

Decision 3 of ADR 0023 is why this file is absent from a fresh tree's audit
set: `ch doctor` reports the scaffold's `REPLACE_WITH_` placeholders as FAIL,
and `root/policy.json` is not one of them. Its absence is not a placeholder
failure and `ch doctor` will not tell you to run this command. The signal is
narrower: a tree where discovery finds no policy gets no classification, and
`ch observe --policy root/policy.json` is then the way to make it deliberate.
