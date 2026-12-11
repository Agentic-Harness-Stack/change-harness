# Page audit: docs/design/admission/author-principal-mapping.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (current implementation plus unimplemented optional operator-variable path)
Audit state: claims-extracted
Doc reader: Doc Reader (batch1-doc-2)
Code verifier: pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Implemented in `scripts/check_admission_inputs.py` and wired into the live admission workflows; see `[Live workflow wiring] (#live-workflow-wiring)`. The optional operator-variable path remains unimplemented." (5-7) | implementation status | current | `scripts/check_admission_inputs.py`; `.github/workflows/verdict.yml`; `.github/workflows/change-harness-enforce.yml` | pending | Declares one part implemented and one part unimplemented. |
| C2 | "This is an optional deployment policy. ADR 0009 keeps admission author-agnostic: the gate does not need an author to decide a change, and an author alias is not evidence of identity or independence." (9-12) | authority/design | current | ADR 0009; `scripts/check_admission_inputs.py`; admission gate | pending | |
| C3 | "`--author` is repeatable. Each value is one principal:" (16) | CLI behavior | current | `scripts/check_admission_inputs.py` argument parsing | pending | |
| C4 | "`evaluate(..., authors=[...])` takes the same values." (24) | API behavior | current | `evaluate()` in `scripts/check_admission_inputs.py` | pending | |
| C5 | "A `github:<login>` principal is compared with the login lowercased. The `github:` prefix is not changed, and no other prefix is case-folded." (26-27) | matching behavior | current | `scripts/check_admission_inputs.py` | pending | |
| C6 | "Every other principal, including `agent:<name>` and `human:<name>`, matches exactly. `agent:Alpha` does not match `agent:alpha`." (28-29) | matching behavior | current | `scripts/check_admission_inputs.py` | pending | |
| C7 | "Each attestation whose principal matches any supplied author principal is removed before quorum and its id is listed in the sorted `author_excluded` array." (30-32) | behavior/order/schema | current | `evaluate()`; admission report schema | pending | |
| C8 | "Each excluded attestation produces one `AUTHOR_EXCLUDED` rejection. The detail names the matched author principal, so two attestations excluded by two aliases carry distinct rejection metadata:" (33-35), followed by the JSON example (37-51) | rejection schema | current | `evaluate()` rejection objects; `author_excluded` report field | pending | Exact JSON example at lines 37-51. |
| C9 | "Omitting `--author` preserves the old behavior: no attestation is excluded on author grounds and `author_excluded` is empty. Passing an empty list programmatically is also a no-op." (53-55) | behavior | current | `evaluate()`; CLI default | pending | |
| C10 | "When a value is supplied it is validated before any input is read. Empty or whitespace-only values, control characters, leading or trailing whitespace, values longer than 256 characters, secret-like values (private keys, GitHub tokens, cloud keys, bearer tokens, JWTs), and a bare `github:` with no login all fail with exit status 2 (`InputError`). There is no partial application: one bad alias rejects the whole invocation." (57-62) | validation/exit code | current | `scripts/check_admission_inputs.py`; `InputError`; CLI exit path | pending | Lists exact validation classes and the 256-character limit. |
| C11 | "`github:<login>` \| Live pull request object (`gh api repos/$GITHUB_REPOSITORY/pulls/$PR_NUMBER --jq .user.login`), lowercased \| Forge-authenticated login of the account that opened the PR" (70) | command/path/trust | current | workflow caller; `gh api` pull-request lookup | pending | |
| C12 | "Optional agent principal, e.g. `agent:alpha` \| The `author:` key in the deployment's `change-harness.yaml` consumer config \| Operator assertion, controlled by repository admins" (71) | config schema/trust | current | `change-harness.yaml`; bootstrap | pending | |
| C13 | "`change-harness.yaml` is the established consumer config; bootstrap writes its `author:` key from `--author`, and the schema documents it as \"optional author agent identity; omit to use the PR principal at runtime\"." (73-75) | behavior/schema | current | bootstrap writer; config schema | pending | |
| C14 | "PR login L                       ->  --author \"github:<lower(L)>\"   (always)<br>change-harness.yaml author: A    ->  --author \"A\"                   (when set)" (78-81) | behavior | current | workflow `--author` construction; bootstrap | pending | Code-block mapping. |
| C15 | "If the deployment needs more than one alias, append each one as another `--author` value. A repository variable such as `CHANGE_HARNESS_AUTHOR_PRINCIPALS` (comma- or newline-separated) may carry the same list when the deployment does not commit it to `change-harness.yaml`; it has the same trust requirements as the config file." (83-87) | config/behavior | current | workflow `--author`; optional repository variable | pending | Ambiguous: C24 and lines 5-7 say the variable path is not implemented. |
| C16 | "The alias belongs to the deployment, not to the PR. The workflow must read the config or variable from the protected base/main tree that the gate itself is pinned to, never from the PR head, PR body, labels, branch name, or commit metadata." (89-92) | authority/security requirement | target | workflow checkout ref; config read | pending | |
| C17 | "`github:<login>` is forge-authenticated, but it proves only which account opened the PR. It is not a statement about who wrote the diff, and it is not a reviewer credential." (97-99) | security/trust | current | admission design | pending | |
| C18 | "The agent alias is an operator assertion. Nothing cryptographically binds `agent:alpha` to the GitHub login, so exclusion is only as trustworthy as the config that supplies it." (100-102) | security/trust | current | config-supplied alias path | pending | |
| C19 | "An alias must be a principal that is registered in the root-signed seat registry and that can actually appear on attestations. An alias that no attestation carries has no effect. An alias that matches a registered reviewer removes that reviewer from quorum." (104-107) | behavior/authority | current | seat registry; `evaluate()` quorum handling | pending | |
| C20 | "Because the mapping is asserted, not attested, `author_excluded` is a self-review policy signal, not evidence that the excluded principal wrote the change." (108-110) | semantics/authority | current | admission report schema | pending | |
| C21 | "Treat changes to the config key or variable as a root/operator policy change: protect the branch and the variable, review the diff, and never accept the value from an untrusted contributor or an agent's PR." (112-114) | policy | target | deployment config and repository settings | pending | |
| C22 | "`.github/workflows/verdict.yml:616-619` and `.github/workflows/change-harness-enforce.yml:891-894` pass the forge login and append one `--author <principal>` per alias from the main-pinned consumer config's `author:` key:" (118-121) | path/line/behavior | current | `.github/workflows/verdict.yml`; `.github/workflows/change-harness-enforce.yml` | pending | Line references may drift. |
| C23 | "The workflows check out `ref: main` for that config." (127) | behavior | current | workflow checkout step | pending | |
| C24 | "The optional repository variable `CHANGE_HARNESS_AUTHOR_PRINCIPALS` is still not read; only the config key is implemented." (128-129) | current capability/gap | current | workflows; config reader | pending | Conflicts with the usable-variable wording in C15. |
| C25 | "4. Keep the existing failure rule: exit 2 or a nonzero exit with no verdict file is a workflow error, not a quorum shortfall." (130-131) | behavior/exit/timing | current | workflow verdict handling | pending | Stray list item numbered 4 with no preceding 1-3. |

## Scope notes

- Current vs target: lines 5-62 and 116-129 describe current implementation; lines 89-114 are deployment-policy requirements. Lines 5-7 explicitly mark the optional operator-variable path as unimplemented.
- Ambiguity: C15 describes `CHANGE_HARNESS_AUTHOR_PRINCIPALS` as a usable carrier while C24 and the status section say it is not read. The Code Verifier should resolve which statement matches the implementation.
- Ambiguity: line 131 is a numbered item "4." without items 1-3 in the page, suggesting spliced or incomplete content.
- No code-agreement judgments made; Status is left as pending for the Code Verifier.
