# Page audit: docs/design/permits/mechanism-token.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (v0.1 behavior notes)
Audit state: claims-extracted
Doc reader: Doc Reader (batch 1, group 1)
Code verifier: pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "`change-harness-pr.yml`, `change-harness-enforce.yml`, and `change-harness-verify.yml`: optional onboarding App token → `secrets.mechanism_token` → `github.token`." (L5-L7) | auth/order | current | candidate: reusable workflow checkout auth in the three named workflows | pending | Fallback order is directly testable. |
| C02 | "`change-harness-verdict.yml`: `secrets.mechanism_token` → `github.token`; it has no onboarding App token input." (L8-L9) | auth/order | current | candidate: change-harness-verdict.yml inputs/secrets | pending | "No onboarding App token input" is a negative schema claim. |
| C03 | "The secret is declared `required: false` because that fallback is real for a public upstream: `github.token` can read the workflow repository when it is visible to the caller." (L11-L13) | schema/behavior | current | candidate: reusable workflow secret declaration; public upstream checkout | pending | Declared `required: false` and the visibility rationale. |
| C04 | "When no onboarding App token is configured and the upstream is private, `github.token` cannot read `job.workflow_repository`." (L15-L16) | behavior/permissions | current | candidate: checkout step; token scope | pending | Permission-scope claim. |
| C05 | "It is scoped to the calling repository and has no permission there, so the fallback fails at the `.change-harness` checkout and the gate cannot start." (L16-L18) | behavior/order | current | candidate: `.change-harness` checkout step; gate start | pending | Failure point and consequence are testable. |
| C06 | "Passing the secret is then a precondition, not an option -- and nothing in the current code detects the difference, because a missing secret and a deliberately empty one are the same value at runtime." (L18-L20) | behavior/implementation-state | current | candidate: workflow/checkout auth code; empty-vs-missing secret handling | pending | Explicit current-code gap. |
| C07 | "Create a fine-grained PAT with `Contents: read` on the private upstream only, store it as a repository or environment secret named `MECHANISM_TOKEN`, and pass it from each generated caller" (L24-L26) | permission/procedure | current instruction | candidate: secret name; PAT scope; consumer workflow generation | pending | Permission scope is "read only" and upstream-only. |
| C08 | "mechanism_token: ${{ secrets.MECHANISM_TOKEN }}" (L30) | schema/snippet | current instruction | candidate: generated caller `secrets:` block | pending | Snippet shows the caller secret mapping. |
| C09 | "`scripts/consumer_init.py` already writes that block (`render_pr_workflow`, `render_verdict_workflow`)." (L33-L34) | path/function/behavior | current | candidate: scripts/consumer_init.py `render_pr_workflow`, `render_verdict_workflow` | pending | Named script and functions. |
| C10 | "A caller written by hand must add it; omitting the `secrets:` block does not fail validation, it fails the checkout." (L34-L35) | behavior/validation | current | candidate: workflow validation; checkout step | pending | Failure mode distinction is testable. |
| C11 | "The token is read-only and is never printed." (L37) | security/behavior | current | candidate: token usage; workflow logs | pending | "Never printed" is testable by log inspection. |
| C12 | "Do not reuse a token that can write to either repository: the checkout step persists no credentials (`persist-credentials: false`), and the workflows only ever read." (L37-L39) | security/behavior | current | candidate: checkout `persist-credentials`; workflow steps | pending | `persist-credentials: false` and read-only usage. |

## Scope notes

- All claims on this page are presented as current v0.1 reusable-workflow behavior or current consumer-init behavior; there is no target section.
- Ambiguity: L5-L7 lists "optional onboarding App token" first but does not name the input or step that supplies it, so the verifier must identify the onboarding token input from the workflow files.
- Ambiguity: L19-L20 says "nothing in the current code detects the difference" without naming the code location; candidate surface is the checkout/authentication path, not a specific file.
- The YAML snippet at L28-L31 is indented in the page as a caller `secrets:` block; the quote preserves only the mapping line.
- No code-agreement judgment is made in this file; Status and Evidence are left pending for the Code Verifier.
