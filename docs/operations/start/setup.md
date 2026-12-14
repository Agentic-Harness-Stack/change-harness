# Consumer setup wizard

Status: candidate generator for R2 consumers (v0.3).

`ch setup` is the single front door for a consumer deployment. It reads a
secret-free plan and writes only **candidate** files; it never creates root or
reviewer private keys, installs a GitHub App, signs a registry, or applies a
ruleset.

```bash
ch setup --plan setup-plan.json --root /path/to/consumer
ch setup --plan setup-plan.json --root /path/to/consumer --write
```

The first command is a dry run. `--write` writes (and refuses to overwrite
existing files unless `--force` is given):

- `policies/consumer.policy.json` (R2, R0/R1 demotions, C0 workflows/root/policies)
- `profiles/r2.json`
- `change-harness.candidate.yaml`
- `.change-harness/reviewer-plan.json`
- `base-ref-caller.candidate.yml`
- `ruleset.candidate.json`
- `SETUP.md` with the remaining external actions

Do not copy a private key, token, password, or App private key into
`setup-plan.json`. The command rejects those fields. A complete plan needs the
three reviewer seats, a 40-character release commit SHA for the base-ref
caller, and the root principal:

```json
{
  "schema": "change-harness/setup-plan/v0.1",
  "repo": "ralf003/PPTForge",
  "root_principal": "human:ralf003",
  "harness_sha": "470e1acde88d98d232dc057356bd5a8f6381e967",
  "branch": "main",
  "profile": "pptforge-r2",
  "base_ref_check": "base-ref",
  "required_checks": ["quality (3.11)", "quality (3.12)", "quality (3.13)",
                      "base-ref", "change-harness/verdict", "change-harness/root-approval"],
  "test_command": "python -m pytest",
  "reviewers": [
    {"seat": "primary_reviewer", "owner": "owner-a", "agent": "primary",
     "principal": "agent:primary", "vendor": "vendor-a",
     "model_family": "model-a", "framework": "framework-a", "context": "context-a"},
    {"seat": "adversarial_reviewer", "owner": "owner-b", "agent": "adversarial",
     "principal": "agent:adversarial", "vendor": "vendor-b",
     "model_family": "model-b", "framework": "framework-b", "context": "context-b"},
    {"seat": "contracts_reviewer", "owner": "owner-c", "agent": "contracts",
     "principal": "agent:contracts", "vendor": "vendor-c",
     "model_family": "model-c", "framework": "framework-c", "context": "context-c"}
  ]
}
```

`branch` is the protected/base branch. It defaults to the repository default
branch (an explicit `branch:` in an existing `change-harness.yaml` wins, then
the detected branch, then `main`); the local console shows the value once in
the primary Prepare step and lets the operator edit it. The optional setup
candidate section consumes that same value, and the generated
`change-harness.candidate.yaml` records it in both `branch:` and
`environment.deployment_branch:`. An invalid value or one that contradicts an
explicit existing config branch fails closed; nothing is silently rewritten.
The current version protects one branch only.

Review the candidates before committing. `change-harness.candidate.yaml` and
`base-ref-caller.candidate.yml` are not live paths; the final names and pins are
chosen during the root/App/ruleset handoff. The generated `SETUP.md` lists the
five actions that remain human-owned: root key custody, three reviewer public
keys, App installation, root signatures, and ruleset application.
