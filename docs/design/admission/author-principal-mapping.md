# Author-principal aliases in admission inputs

## Status

Implemented in `scripts/check_admission_inputs.py` and wired into the live
admission workflows as an explicit opt-in; see
[Live workflow wiring](#live-workflow-wiring). The overlay is **off by default**:
admission stays author-agnostic unless the deployment sets the repository
variable `CHANGE_HARNESS_AUTHOR_OVERLAY=true`. Multiple aliases and a
`CHANGE_HARNESS_AUTHOR_PRINCIPALS` list remain unimplemented; the current
config path still supplies at most one alias.

This is an optional deployment policy. ADR 0009 keeps admission author-agnostic:
the gate does not need an author to decide a change, and an author alias is not
evidence of identity or independence. Aliases exist so an operator can prevent a
known author principal from counting toward its own quorum.

## Semantics

`--author` is repeatable. Each value is one principal:

```text
check_admission_inputs.py ... \
  --author "github:octocat" \
  --author "agent:alpha"
```

`evaluate(..., authors=[...])` takes the same values. Matching rules:

- A `github:<login>` principal is compared with the login lowercased. The
  `github:` prefix is not changed, and no other prefix is case-folded.
- Every other principal, including `agent:<name>` and `human:<name>`, matches
  exactly. `agent:Alpha` does not match `agent:alpha`.
- Each attestation whose principal matches any supplied author principal is
  removed before quorum and its id is listed in the sorted `author_excluded`
  array.
- Each excluded attestation produces one `AUTHOR_EXCLUDED` rejection. The
  detail names the matched author principal, so two attestations excluded by
  two aliases carry distinct rejection metadata:

```json
"author_excluded": ["att-alpha", "att-beta"],
"rejections": [
  {
    "attestation_id": "att-alpha",
    "code": "AUTHOR_EXCLUDED",
    "detail": "principal matches author principal agent:alpha"
  },
  {
    "attestation_id": "att-beta",
    "code": "AUTHOR_EXCLUDED",
    "detail": "principal matches author principal agent:beta"
  }
]
```

Omitting `--author` preserves the old behavior: no attestation is excluded on
author grounds and `author_excluded` is empty. Passing an empty list
programmatically is also a no-op.

When a value is supplied it is validated before any input is read. Empty or
whitespace-only values, control characters, leading or trailing whitespace,
values longer than 256 characters, secret-like values (private keys, GitHub
tokens, cloud keys, bearer tokens, JWTs), and a bare `github:` with no login all
fail with exit status 2 (`InputError`). There is no partial application: one bad
alias rejects the whole invocation.

## Opt-in and operator mapping

The overlay is enabled only by the repository variable
`CHANGE_HARNESS_AUTHOR_OVERLAY`. The value is normalized case-insensitively:

| Value | Overlay |
|---|---|
| unset or empty | **off** (author-agnostic default) |
| `false`, `off`, `0` | off |
| `true`, `on`, `1` | on |
| anything else | refused; the admission step exits 1 |

When the overlay is on, the two principals have different sources:

| Principal | Source | Trust |
|---|---|---|
| `github:<login>` | Live pull request object (`gh api repos/$GITHUB_REPOSITORY/pulls/$PR_NUMBER --jq .user.login`), lowercased | Forge-authenticated login of the account that opened the PR |
| Optional agent principal, e.g. `agent:alpha` | The `author:` key in the deployment's `change-harness.yaml` consumer config | Operator assertion, controlled by repository admins |

`change-harness.yaml` is the established consumer config; bootstrap writes its
`author:` key from `--author`, and the schema documents it as "optional author
agent identity; omit to use the PR principal at runtime". The operator mapping
is therefore:

```text
CHANGE_HARNESS_AUTHOR_OVERLAY=true
PR login L                       ->  --author "github:<lower(L)>"
change-harness.yaml author: A    ->  --author "A"                   (when set)
```

When the overlay is off, the workflows pass **no** `--author` value and do not
read the config `author:` key. The base admission path remains author-agnostic,
so no attestation is excluded on author grounds. Current implementation
supports one main-pinned config `author` value; multiple config aliases and a
`CHANGE_HARNESS_AUTHOR_PRINCIPALS` list are **target**, not implemented.

The alias and the opt-in belong to the deployment, not to the PR. The workflow
must read the config or variable from the protected base/main tree that the gate
itself is pinned to, never from the PR head, PR body, labels, branch name, or
commit metadata. A PR that can edit its own alias list could suppress a reviewer
that would otherwise make quorum. Treat changes to the variable or the config
key as a root/operator policy change.

## Deployment requirement and compensating control

Enabling the overlay is a deployment decision, not a base-contract default.
Before relying on self-review exclusion, set the repository variable
`CHANGE_HARNESS_AUTHOR_OVERLAY=true` (Settings -> Secrets and variables ->
Actions -> Variables) and keep the variable and the main branch protected. An
existing deployment that relied on the previous unconditional wiring must set
the variable or accept the documented weaker policy.

With the overlay off, every R1/R2/R3 admission step emits:

- a `::warning` annotation visible on the check run, and
- an "Author overlay disabled" section in the job step summary.

Both state that admission is author-agnostic and self-review exclusion is **not
enforced**. This recorded disclosure is the compensating detective control; it
does not enforce anything. The deployment must either enable the overlay or
enforce author/reviewer separation outside admission (for example with
CODEOWNERS, ruleset-required reviewers, seat rotation, or an organizational
employment policy) and record the explicit risk acceptance. Do not describe a
deployment with the overlay off as enforcing self-review prevention.

## Trust boundary

- `github:<login>` is forge-authenticated, but it proves only which account
  opened the PR. It is not a statement about who wrote the diff, and it is not a
  reviewer credential.
- The agent alias is an operator assertion. Nothing cryptographically binds
  `agent:alpha` to the GitHub login, so exclusion is only as trustworthy as the
  config that supplies it. An attacker who can change that config can suppress
  any matching attestation, including a genuine reviewer.
- An alias must be a principal that is registered in the root-signed seat
  registry and that can actually appear on attestations. An alias that no
  attestation carries has no effect. An alias that matches a registered
  reviewer removes that reviewer from quorum.
- Because the mapping is asserted, not attested, `author_excluded` is a
  self-review policy signal, not evidence that the excluded principal wrote the
  change. Deployments that need an auditable author-to-agent binding must
  enforce it outside admission, as ADR 0009 requires.
- Treat changes to the config key or variable as a root/operator policy change:
  protect the branch and the variable, review the diff, and never accept the
  value from an untrusted contributor or an agent's PR.

## Live workflow wiring

`.github/workflows/verdict.yml` and
`.github/workflows/change-harness-enforce.yml` read
`CHANGE_HARNESS_AUTHOR_OVERLAY` from repository variables in their
`Resolve admission quorum inputs` step. The overlay branch runs only when the
value is `true`, `on`, or `1`:

- Resolve the forge login from the live PR object and append
  `--author "github:<login>"`.
- Read the main-pinned `change-harness.yaml` (the workflow checks out
  `ref: main`) and append `--author <alias>` when the `author:` key is set.
- Pass the accumulated `AUTHOR_ARGS` to `check_admission_inputs.py`.

With the overlay off (unset/empty/`false`/`off`/`0`), neither the PR login nor
the config alias is read and no `--author` value is passed; the step records the
warning and step summary described above. An unrecognized non-empty value is
refused instead of being treated as either state.

The optional repository variable `CHANGE_HARNESS_AUTHOR_PRINCIPALS` is still not
read; only the single config `author:` alias is implemented.

- Keep the existing failure rule: exit 2 or a nonzero exit with no verdict file
  is a workflow error, not a quorum shortfall.
