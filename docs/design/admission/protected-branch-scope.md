# Protected branch scope

Status: current single-branch scope; multi-branch is a future extension.

## Decision

- A repository has **one protected branch** in the current product.
- The default is the repository's detected default branch, shown as `main` for
  PPTForge. The primary Prepare page pre-fills an explicit
  `branch:` from `change-harness.yaml`, else the detected branch, else `main`;
  the operator may edit it.
- The primary Prepare page owns one editable “保护分支（base branch）” input.
  The optional setup-candidate section consumes that same draft value and does
  not render a second branch control.
- The protected branch is the base for the generated
  `change-harness.yaml` `branch`/`environment.deployment_branch`, the ruleset,
  base-ref caller, admission environment deployment branch, merge queue,
  required checks, permits, and protection evidence. The verification profile
  carries no branch key, so it cannot become a second source.
- An omitted or empty input falls back to the configured/detected/default
  branch. A malformed value fails closed. A value that contradicts an explicit
  existing `change-harness.yaml` branch fails closed instead of silently
  rewriting the protection target.

## Why not all branches

Feature branches are normally integrated into the protected branch and are not
themselves the protection target. Protecting every branch would create multiple
base-ref callers, rulesets, environments, evidence domains, and rollback
authorities, and would make “已受保护” ambiguous. A branch wildcard such as
`release/*` is not treated as protection of every matching branch.

## Future multi-branch extension

A later version may add an explicit list of protected branches. Each entry must
be a separate protection unit with its own:

- base-ref caller and ruleset;
- admission environment/secret policy and deployment-branch binding;
- required-check set and observed-check names;
- permit, ledger, canary, protection snapshot, and rollback evidence.

Evidence must never be reused across branches. Multi-branch support is not
implemented in the current setup/ruleset generator; the current UI exposes one
editable protected branch only.

## Acceptance for multi-branch

A multi-branch release is ready only when the UI can add, inspect, and remove
each branch's protection unit, and the protection snapshot reports every
branch independently. Until then, the product truthfully reports one protected
branch.
