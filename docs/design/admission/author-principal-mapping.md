# Author-principal aliases in admission inputs

## Status

Implemented in `scripts/check_admission_inputs.py`. Live workflow wiring is a
deployment residual; see [Live workflow wiring](#live-workflow-wiring).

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

## Operator mapping

The two principals have different sources:

| Principal | Source | Trust |
|---|---|---|
| `github:<login>` | Live pull request object (`gh api repos/$GITHUB_REPOSITORY/pulls/$PR_NUMBER --jq .user.login`), lowercased | Forge-authenticated login of the account that opened the PR |
| Optional agent principal, e.g. `agent:alpha` | The `author:` key in the deployment's `change-harness.yaml` consumer config | Operator assertion, controlled by repository admins |

`change-harness.yaml` is the established consumer config; bootstrap writes its
`author:` key from `--author`, and the schema documents it as "optional author
agent identity; omit to use the PR principal at runtime". The operator mapping
is therefore:

```text
PR login L                       ->  --author "github:<lower(L)>"   (always)
change-harness.yaml author: A    ->  --author "A"                   (when set)
```

If the deployment needs more than one alias, append each one as another
`--author` value. A repository variable such as
`CHANGE_HARNESS_AUTHOR_PRINCIPALS` (comma- or newline-separated) may carry the
same list when the deployment does not commit it to `change-harness.yaml`; it
has the same trust requirements as the config file.

The alias belongs to the deployment, not to the PR. The workflow must read the
config or variable from the protected base/main tree that the gate itself is
pinned to, never from the PR head, PR body, labels, branch name, or commit
metadata. A PR that can edit its own alias list could suppress a reviewer that
would otherwise make quorum.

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

The workflows at `.github/workflows/verdict.yml:636` and
`.github/workflows/change-harness-enforce.yml:911` currently pass only the
forge login:

```text
--author "github:$AUTHOR_LOGIN"
```

They do not yet read `change-harness.yaml`'s `author:` key or a principals
variable. To use aliases in live admission, those invocations still need to:

1. Resolve `AUTHOR_LOGIN` from the live PR object as they do today.
2. Read the optional agent principal(s) from the base/main-pinned consumer
   config or the operator variable, not from the PR tree.
3. Add one `--author <principal>` argument per alias, alongside
   `--author "github:$AUTHOR_LOGIN"`.
4. Keep the existing failure rule: exit 2 or a nonzero exit with no verdict file
   is a workflow error, not a quorum shortfall.
