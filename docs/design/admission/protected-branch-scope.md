# Protected branch scope

Status: current single-branch scope; multi-branch is a future extension.

## Decision

- A repository has **one protected branch** in the current product.
- The default is the repository's detected default branch, shown as `main` for
  PPTForge. The setup UI pre-fills the detected value; the operator may edit it.
- The protected branch is the base for the ruleset, base-ref caller, admission
  environment deployment branch, merge queue, required checks, permits, and
  protection evidence.
- Empty UI input falls back to the detected/default branch. The UI does not
  require a separate confirmation when detection succeeds; it shows the value
  and allows editing.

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
