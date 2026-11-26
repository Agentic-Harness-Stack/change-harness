# `mechanism_token`: when it is required

Four reusable workflows check out the private `change-harness` repository and
authenticate the read with `secrets.mechanism_token || github.token`:

- `.github/workflows/change-harness-pr.yml`
- `.github/workflows/change-harness-enforce.yml`
- `.github/workflows/change-harness-verify.yml`
- `.github/workflows/change-harness-verdict.yml`

The secret is declared `required: false` because that fallback is real for a
public upstream: `github.token` can read the workflow repository when it is
visible to the caller.

**In a consumer whose upstream is private, `github.token` cannot read
`job.workflow_repository`.** It is scoped to the calling repository and has no
permission there, so the fallback fails at the `.change-harness` checkout and
the gate cannot start. Passing the secret is then a precondition, not an
option -- and nothing in the current code detects the difference, because a
missing secret and a deliberately empty one are the same value at runtime.

## What to pass

Create a fine-grained PAT with `Contents: read` on the private upstream only,
store it as a repository or environment secret named `MECHANISM_TOKEN`, and
pass it from each generated caller:

```yaml
    secrets:
      mechanism_token: ${{ secrets.MECHANISM_TOKEN }}
```

`scripts/consumer_init.py` already writes that block (`render_pr_workflow`,
`render_verdict_workflow`). A caller written by hand must add it; omitting the
`secrets:` block does not fail validation, it fails the checkout.

The token is read-only and is never printed. Do not reuse a token that can
write to either repository: the checkout step persists no credentials
(`persist-credentials: false`), and the workflows only ever read.
