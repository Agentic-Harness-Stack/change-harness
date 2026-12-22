# R1 Canary and Readiness Path

Status: active (2026-11-25). Scope: the doc-harness **R1 docs + tests** canary
for a single deployment. It starts from the R0 docs quickstart and adds exactly
the artifacts R1 needs: a root-signed seat registry, one public key per agent,
two independent reviewer seats, main-controlled hidden tests, a required
verification report, and an R1 ceiling. R2 and R3 stay closed.

This page does not change the R0 quickstart. The reference profile
`profiles/change-harness.json` ships `autonomy_ceiling: R3`; the doc-harness
profile `profiles/doc-harness.json` ships `autonomy_ceiling: R1`, and the canary
uses the separate `profiles/doc-harness.r1.example.json` (also `R1`). The R0 path
stays usable while the R1 canary is prepared; profile ceilings are target
values, not live-enforcement claims.

The canary is **shadow first**. Do not enable enforcement until the evidence in
[Evidence to collect](#evidence-to-collect) exists for five to ten R1 pull
requests, the gate owner has wired the R1 admission inputs into the verdict
workflow, and both doctors report `PASS`.

## What R1 changes

| Item | R0 docs | R1 docs + tests |
|---|---|---|
| Risk | docs-only | source and test changes |
| Phases | `static`, `docs`, `lint`, `link`, `build` | the same phases plus `tests` |
| Reviewers | one independent seat for enforce | two independent seats with distinct vendors, principals, model families, frameworks, and contexts |
| Authority | ordinary docs can auto-merge after the verdict | signed seat registry, per-agent attestations, quorum, verification report, hidden tests |
| Ceiling | `R0` | `R1` (not `R2`/`R3`) |

R1 is still narrow. It does not authorize deployment-topology changes, root or
workflow changes, dependency changes, or another project's truth documents.
Those stay C0 and follow the root path.

## Roles and boundaries

| Role | Owns | Must never do |
|---|---|---|
| Operator/root | Root trust policy, offline root signing, per-agent public keys, App consent, environment secret **names** | Put private keys, secret values, or `*.key` files in the deployment, `change-harness.yaml`, logs, or agent context |
| Agent | Implementation, tests, attestations carrying only public key ids, PR evidence | Run the root ceremony, read private keys, self-review, or edit hidden tests to make them pass |
| Gate owner | Verdict workflow wiring for R1 admission inputs and the verification report | Wire R1 by accepting an unsigned registry or a missing verification report |
| Integrator | Truth-document and panorama updates | Rewrite evidence or sign on behalf of root |

ADR 0006 still applies: a local agent is outside the root/CI signing boundary.
Do not run bootstrap secret uploads or root signing from an agent session.

## Deployment layout

```text
doc-harness/
  change-harness.yaml                 # one unified consumer config
  profiles/
    doc-harness.json                  # base profile (R1 ceiling), unchanged
    doc-harness.r1.json               # copy of profiles/doc-harness.r1.example.json
  keys/
    <agent-a>.pub                     # public keys only
    <agent-b>.pub
  root/
    seat-registry.json                # root-signed; not a candidate
  hidden_tests/
    test_*.py                         # main-controlled, PR-uneditable copy
```

No private key, token, password, or secret value belongs in this tree.

## Sequence

### 0. Preflight: keep R0 working

From the doc-harness repository root, with `$CH` set to the audited
change-harness checkout:

```powershell
$CH = "C:\src\change-harness"
Set-Location C:\src\doc-harness
$env:PYTHONPATH = "$CH/src"
```

1. Re-run the R0 quickstart doctor and require `PASS`:

   ```powershell
   python $CH/scripts/doctor.py --repo Agentic-Harness-Stack/doc-harness --environment admission --profile profiles/doc-harness.json --token-env GITHUB_TOKEN
   ```

2. Run the R1 local doctor before adding artifacts. It must fail closed with
   precise blockers (missing signed registry, keys, hidden tests, R1 ceiling):

   ```powershell
   python $CH/scripts/r1_doctor.py --deployment C:\src\doc-harness --config change-harness.yaml --profile profiles/doc-harness.r1.json --registry root/seat-registry.json --keys-dir keys --hidden-tests hidden_tests --json
   ```

Do not continue while the R0 doctor fails. Fix the R0 environment first.

### 1. Per-agent keys (operator/root, offline)

One cosign key pair per reviewing agent. Generate it on a trusted host, keep the
private key offline, and copy only the public key into `keys/`:

```bash
cosign generate-key-pair --output-key-prefix /secure/offline/agent-keys/<agent-a>
cosign generate-key-pair --output-key-prefix /secure/offline/agent-keys/<agent-b>
cp /secure/offline/agent-keys/<agent-a>.pub keys/<agent-a>.pub
cp /secure/offline/agent-keys/<agent-b>.pub keys/<agent-b>.pub
```

Each agent proves the pair before the key is accepted:

```bash
printf 'change-harness-key-check-v1' > check.txt
cosign sign-blob --key <agent-a>.key --yes --output-signature <agent-a>.sig check.txt
python scripts/agent_key_check.py --public-key keys/<agent-a>.pub --payload check.txt --signature <agent-a>.sig
```

Exit `0` and a printed `key_id` are required. Never copy a `.key` file into the
deployment. The R1 doctor fails on `.key` or `private` names under `keys/`.

### 2. Root-signed seat registry (operator/root)

Create a roster with two genuinely independent seats. Every field is required
and must differ across the two seats:

```json
{
  "<agent-a>": {
    "seat": "reviewer-1",
    "principal": "agent:<agent-a>",
    "vendor": "<vendor-a>",
    "model_family": "<model-family-a>",
    "framework": "<framework-a>",
    "context": "<context-a>"
  },
  "<agent-b>": {
    "seat": "reviewer-2",
    "principal": "agent:<agent-b>",
    "vendor": "<vendor-b>",
    "model_family": "<model-family-b>",
    "framework": "<framework-b>",
    "context": "<context-b>"
  }
}
```

Build the candidate registry. The generator reads only `.pub` files and writes
an unsigned candidate:

```bash
python scripts/root_registry.py --keys-dir keys --roster roster.json --out root/seat-registry.candidate.json
```

Root reviews the roster, keys, and `key_id` values, then signs offline with the
same detached cosign pattern used for `root/trust-policy.json`. Publish the
signed artifact as `root/seat-registry.json` plus its signature bundle and
public key. The signed artifact, digest, and any pin change go through the
C0/root path. A candidate is not authority.

Verify the signed registry before any PR:

```bash
PYTHONPATH=src python -c "from change_harness.registry import load_seat_registry; load_seat_registry('root/seat-registry.json')"
```

The R1 doctor additionally requires that each binding carries a distinct
`key_id`, that every `key_id` matches a `.pub` file in `keys/`, and that the
signature envelope digest and payload still cover the current bindings. A stale
signature is a blocker; re-sign with root, never edit the envelope by hand.

### 3. Hidden tests and verification required (gate owner + agent)

The hidden-test tree is main-controlled. It must not live in `tests/` or
`.git/`, because a pull request can edit those. Put only `test_*.py` files with
`unittest.TestCase` methods under `hidden_tests/`:

```text
hidden_tests/
  test_invariants.py
  test_r1_guards.py
```

The change-harness verdict workflow runs
`scripts/run_admission_tests.py --tests-dir gate/admission-tests --repo . --head "$HEAD"` and
compares the reported IDs with a manifest built from the trusted tree. A consumer
deployment such as doc-harness may keep its own `hidden_tests/` path and must
pass it explicitly. Treat the following as required before R1 enforcement:

- `CHANGE_HARNESS_REQUIRE_HIDDEN_TESTS=1` in the privileged verifier so a
  missing hidden-test report is a failure, not an option.
- A passing verification report produced by
  `scripts/verification_report.py --profile <profile> --cadence verify --risk R1`
  with `--trusted-tests`, `--base`, `--head`, `--tree`, and `--artifact-digest`.
  The `tests` phase result must come from trusted tests, not from PR-authored
  output.
- The R1 admission inputs from `scripts/check_admission_inputs.py`: a
  root-signed registry, two signed attestations, a quorum policy, and the
  per-agent key directory. `trusted_evidence.py` accepts these as
  `--admission-inputs`, `--seat-registry`, `--attestations`, `--quorum-policy`,
  `--attestation-public-keys-dir`, and `--author`, and it rejects an R1 bundle
  without a passed verification object.
- The ADR 0009 author overlay is opt-in. Set repository variable
  `CHANGE_HARNESS_AUTHOR_OVERLAY=true` when the deployment wants the live path
  to exclude the PR author's `github:<login>` and the main-pinned config alias
  from quorum. With the variable unset or false, no `--author` is passed, the
  base path stays author-agnostic, and the run emits a warning plus step-summary
  notice that self-review exclusion is not enforced. In that case the operator
  must record the out-of-band separation control or explicit risk acceptance.

The privileged enforce workflow now passes those inputs: it reads the seven
admission/quorum variables, reads `CHANGE_HARNESS_AUTHOR_OVERLAY`, forwards
`--admission-inputs`, `--seat-registry`, `--attestations`, `--quorum-policy`,
`--attestation-public-keys-dir`, and conditionally `--author`
(`change-harness-enforce.yml`; `tests/unit/admission/test_quorum_wiring.py`,
`tests/workflows/test_workflow_security_steps.py`). It also passes `--tree` and
`--policy-digest`; it does not yet pass `--evidence-digest` or `--grant-id`. The
remaining blocker is operational and root-owned: a root-signed
`root/seat-registry.json`, per-agent attestation keys, reviewer attestations, and
a live canary run. That work is doc-harness deployment/operator work; #659 closed on 2026-12-09 as blocked/external.

Do not hand-edit the workflow in a doc-harness PR and do not weaken the gate or
the root-signed registry to make the canary pass.

Use the R1 example as a copy, keeping the shipped base profile untouched:

```powershell
Copy-Item "$CH/profiles/doc-harness.r1.example.json" profiles/doc-harness.r1.json
```

The profile must keep `tests` in the `R1` risk and in the `verify` and `merge`
cadences, and must set `autonomy_ceiling` to `R1`.

### 4. Consumer config readiness

Update `change-harness.yaml` so it declares the R1 intent and the already
onboarded App and environment. Replace the generated `app: existing` string with
a mapping that carries the installed identifiers, and replace reviewer strings
with mapping entries that declare the vendor:

```yaml
schema: change-harness/consumer/v0.1
repo: Agentic-Harness-Stack/doc-harness
mode: shadow          # promote to enforce only after the canary
autonomy: R1
profile: profiles/doc-harness.r1.json
root: existing
app:
  mode: existing
  app_id: <APP_ID>
  installation_id: <INSTALLATION_ID>
environment:
  name: admission
  deployment_branch: main
  can_admins_bypass: false
required_checks:
  - change-harness/verdict
reviewers:
  - seat: reviewer-1
    principal: agent:<agent-a>
    vendor: <vendor-a>
  - seat: reviewer-2
    principal: agent:<agent-b>
    vendor: <vendor-b>
```

`root: existing` reuses the deployment's own root; there is no shared factory
root to reuse (ADR 0037/0040). `root: create` requires a local
`root/trust-policy.json`; the R1 doctor fails a `create` root without it. The
environment must keep `main`-only deployment, admin bypass disabled, and the
`change-harness/verdict` required check. Secret values stay in the `admission`
environment and never in this file.

Run the local doctor and require `PASS` before opening an R1 PR:

```powershell
python $CH/scripts/r1_doctor.py --deployment C:\src\doc-harness --config change-harness.yaml --profile profiles/doc-harness.r1.json --registry root/seat-registry.json --keys-dir keys --hidden-tests hidden_tests --json
```

### 5. R1 shadow for five to ten PRs

Keep `mode: shadow` and `autonomy: R1`. Open or drive five to ten ordinary R1
PRs. Each PR must be a source/test change that the profile classifies as R1, not
C0, and must leave the hidden tests and root artifacts untouched.

For every shadow PR, collect:

- the shadow/admission record and the verification plan;
- the hidden-test report and its `expected_digest`/`actual_digest`;
- the verification report and `trusted_tests` result;
- the admission-input verdict (registry digest, attestation-set digest, accepted
  principals, `required_seats`, `authority_set_hash`);
- reviewer attestations with seat, principal, vendor, model family, framework,
  and context;
- the R1 doctor JSON (start of canary and immediately before enforcement).

Shadow does not authorize a merge. Review the evidence manually. Any of these is
a stop condition, not a warning:

- a missing or stale registry signature;
- fewer than two independent seats or a shared vendor/model/framework/context;
- a hidden-test report with missing, unexpected, skipped, or failed IDs;
- a verification report that is absent or not passing;
- an admission verdict with a missing seat or a placeholder authority hash;
- a path classified as C0, or a PR that edits `tests/`, the main-controlled
  hidden oracle, workflows, root files, or the profile to make the gate pass.

### 6. Enforce

Promote only when all of the following are true:

1. Five to ten R1 shadow PRs have complete evidence and no stop condition.
2. The gate owner has wired and reviewed the R1 admission inputs, verification
   report, per-agent attestations, and required hidden tests into the privileged
   verdict workflow.
3. Both seats are independent in the signed registry and the configured
   reviewers.
4. `scripts/doctor.py` reports `PASS` for the live environment and
   `scripts/r1_doctor.py` reports `PASS` for the deployment.
5. The R1 profile is the reviewed profile in the repository, with ceiling `R1`.

Promote with a reviewed policy change that sets `mode: enforce`. Do not raise
autonomy by editing the example file, the generated workflow, or a workflow
input. The required check becomes blocking after the PR lands. Keep R2/R3
closed; raising to R2/R3 is a separate, reviewed decision.

### 7. Rollback

Rollback is also a reviewed policy change. Do not hand-edit the registry,
signature, hidden tests, or workflow to bypass a block.

| Situation | Action |
|---|---|
| Shadow evidence shows a stop condition | Keep `mode: shadow`; fix the artifact and repeat the canary. Do not enforce. |
| An R1 PR merged with a bad result | Revert the merge through a normal PR; preserve the permit, ledger, admission inputs, and reports. |
| A seat or key is compromised | Publish a new root-signed registry epoch that removes or replaces the seat, rotate the agent key, and re-run the doctor. |
| The gate blocks a valid change | Fix the missing attestation, verification report, registry, or key; rerun. Never hand-merge or lower the ceiling. |
| A regression in R0 | Restore the R0 quickstart settings and `mode: shadow`, re-run the R0 quickstart doctor, and keep the R1 artifacts for the next attempt. |

Never delete evidence during rollback. The ledger, reports, and permits are the
record of what happened.

## Evidence to collect

| Evidence | Source | Required for enforce |
|---|---|---|
| R0 quickstart doctor JSON | `scripts/doctor.py --json` | yes |
| R1 local doctor JSON | `scripts/r1_doctor.py --json` | yes, at canary start and before enforce |
| Signed seat registry, bundle, public key, digest | root ceremony | yes |
| Per-agent `.pub` keys and `key_id` match | `keys/` + `agent_key_check.py` | yes |
| Reviewer attestations (two seats) | agents | yes |
| Quorum/admission verdict | `scripts/check_admission_inputs.py` | yes |
| Hidden-test report | `scripts/run_admission_tests.py` | yes |
| Verification report | `scripts/verification_report.py` | yes |
| Shadow reports for five to ten R1 PRs | shadow run | yes |
| Permit, ledger event, merge commit | gate/merge path | yes |

## Doctor checks and blockers

`scripts/r1_doctor.py` is read-only. It reads the deployment directory and
performs no writes and no network calls. It checks, in this order:

| Check | PASS means | Typical blocker |
|---|---|---|
| `deployment` | root directory exists | directory missing |
| `config` | config parses and declares mode/autonomy/profile/root/app/environment/required checks | missing or invalid config |
| `verification-profile` | profile loads; `R1` and `verify`/`merge` require `tests` | missing `tests` or R1 binding |
| `r1-ceiling` | config autonomy and profile ceiling are exactly `R1` | `R0`, `R2`, or `R3` ceiling |
| `signed-registry` | registry schema, signature envelope, digest, and payload are consistent | unsigned registry or a stale signature |
| `key-ids` | every binding has a distinct `key_id` backed by a `.pub` file | missing key id or public key |
| `key-material` | `keys/` contains only public material | `.key` or private-looking file |
| `seats` | two seats with distinct principals, vendors, model families, frameworks, and contexts | one seat or a shared independence field |
| `reviewer-config` | configured seats are unique; enforce has two seats and two vendors | duplicate or missing reviewer vendor |
| `hidden-tests` | directory is outside `tests/`/`.git/` and builds a non-empty manifest | missing or PR-editable hidden tests |
| `root-readiness` | root is declared; existing root signed the registry, or a create root has a trust policy | unsigned registry or missing trust policy |
| `app-readiness` | App is onboarded with an id/slug | `app: create` or no identifier |
| `environment-readiness` | `main`-only, no admin bypass, verdict required | wrong branch, bypass, or missing check |

The JSON result has `schema: change-harness/r1-doctor/v0.1`, a fixed check order,
`counts`, and a `blockers` array naming the failing check. Exit code `0` means no
`FAIL`; exit code `1` means at least one blocker.

The doctor is a readiness aid, not the authority. It does not verify the offline
root key, the detached root signature, the live GitHub environment metadata, or
the permit/ledger. Those remain with the root ceremony, `scripts/doctor.py`, and
the admission/verification test suites.

## Integration note

`scripts/r1_doctor.py` adds a new `scripts/**` path. The root/integrator gate
path must decide whether to pin it in `GATE_SCRIPT_FILES` and regenerate
`root/gates.lock`; this canary change deliberately does not edit the gate pin
list or any root artifact. Until that pin decision lands, treat the doctor as a
read-only readiness aid, not a gate script.

## Self-hosted reviewer evidence and quorum diagnostics

Self-hosted change-harness PRs at R1/R2/R3 use two workflows:

- `.github/workflows/reviewer-evidence.yml` checks out the **PR base** as the
  trusted consumer, runs the registered reviewer seats against the PR diff,
  signs per-seat attestations, and uploads `reviewer-evidence-<seat>` artifacts.
  Draft PRs and fork PRs do not receive reviewer environment secrets.
- `.github/workflows/verdict.yml` downloads those artifacts for the exact PR
  head through the shared `scripts/ops/collect_reviewer_attestations.py` helper
  before resolving admission quorum inputs. The per-PR artifact path overrides
  the static `CHANGE_HARNESS_ATTESTATIONS` fallback; missing/wrong-head/failed
  reviewer runs fail closed. Reusable `change-harness-enforce.yml` uses the same
  helper for consumer deployments.

Bootstrap is a one-time root/owner operation:

1. Create per-seat cosign keypairs; commit only `keys/<key_id>.pub`.
2. Produce the roster/seat-registry candidate, root-sign it offline, and commit
   `root/seat-registry.json`, `root/seat-registry.json.bundle`,
   `root/quorum-policy.json`, and the public keys via a C0/root-approved change.
3. Set repository Actions variables (GitHub Settings -> Secrets and variables ->
   Actions -> Variables, or `gh variable set`):
   `CHANGE_HARNESS_SEAT_REGISTRY`, `..._BUNDLE`, `..._PUBLIC_KEY`,
   `CHANGE_HARNESS_QUORUM_POLICY`, `CHANGE_HARNESS_ATTESTATION_KEYS_DIR`,
   `CHANGE_HARNESS_REQUIRED_SEATS` (integer matching policy). Leave
   `CHANGE_HARNESS_ATTESTATIONS` unset unless a legacy static fallback is
   intentionally needed; per-PR artifacts take precedence.
4. Validate before pushing an R2/R3 PR:

```bash
ch quorum check --root . --json
ch quorum check --root . --github --repo Agentic-Harness-Stack/change-harness
```

The read-only local UI also exposes the same diagnostic at
`GET /api/v1/repos/{id}/quorum-status` (repository files only; use the CLI
with `--github` to include repository variables). The tooling never reads the
offline root private key and never signs or writes GitHub variables.

## Related

- [doc-harness R0 quickstart](../start/doc-harness-quickstart.md)
- [Environment and R1 readiness doctor](../start/doctor.md)
- [Root seat registry candidate](../root/root-registry.md)
- [Verification profile](../../../profiles/doc-harness.json)
- [R1 example profile](../../../profiles/doc-harness.r1.example.json)
- [ADR 0006: local agent trust boundary](../../adr/0006-local-agent-trust-boundary.md)
- [ADR 0007: root is per deployment](../../adr/0007-root-is-per-deployment.md)