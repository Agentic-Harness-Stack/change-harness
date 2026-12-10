# PPTForge Phase B deployment kit (R2 ceiling)

Status: **template only; not live**. This directory is a deployment kit for a
conservative PPTForge Phase B at an **R2 ceiling**. The 2026-12-10 owner
decision separates product capability from consumer policy: the product
supports R3, while this consumer truthfully has no effective R3 path and may
deploy at R2. The kit does not modify the PPTForge checkout, does not create or
use a root key, does not contain live App IDs or secret values, does not release
anything, and makes no R3 claim. The release freeze remains until PPTForge has
a real R3 change live.

The kit is paired with
[`examples/pptforge/change-harness.r2.yaml`](../change-harness.r2.yaml) (the R2
consumer config) and
[`examples/pptforge/profiles/r2.json`](../profiles/r2.json) (the R2 verification
profile). The R3 examples
[`examples/pptforge/change-harness.yaml`](../change-harness.yaml) and
[`examples/pptforge/profiles/r3.json`](../profiles/r3.json) remain valid product
R3 examples; they are not inputs to this R2 kit.

## Files

| File | Role |
|---|---|
| `consumer.policy.json` | Policy overlay for PPTForge: `extends: universal`, effective `risk_ceiling: R2`, unknown paths stay C0. |
| `base-ref-caller.yml` | Consumer caller template pinned to the audited Change Harness main commit. |
| `ruleset-plan.json` | `tools/ruleset_plan.py` input spec for the required-check ruleset; App IDs and the observed base-ref name are deployment inputs. |
| `reviewer-plan.example.json` | Three reviewer seats: one WorkBuddy seat plus two independent agents. No keys or provider credentials. |
| `validate_phase_b.py` | Offline validator for the JSON/YAML, the policy classification, and the no-secret/no-accidental-R3 rules. |

Pinned harness commit, recorded from the worktree base (`origin/main`):

```text
eddc44e128dff17d5c0395ea603ee2ae1fea2a2d
```

## Policy shape and the universal R3 entries

`consumer.policy.json` sets:

- `src/pptforge/**` to R2;
- `tests/**` to R1;
- `.github/workflows/**`, `root/**`, `policies/**`, and `ops/**` explicitly to C0;
- `default_risk` remains C0, so unknown paths are C0;
- `risk_ceiling` is R2.

`extends: universal` keeps universal's C0 floor, but universal also files these
paths at R3: `README.md`, `docs/design/**`, `docs/reviews/**`, `docs/status.md`,
`docs/plan.json`, and `docs/roadmap.md`. Additive `r3` lists cannot be removed by
an overlay, so this kit lowers each universal R3 entry through
`risk_overrides` and declares each override in `demotions`:

```text
risk_overrides[README.md]
risk_overrides[docs/design/**]
risk_overrides[docs/reviews/**]
risk_overrides[docs/status.md]
risk_overrides[docs/plan.json]
risk_overrides[docs/roadmap.md]
```

Each is demoted to R0, matching universal's own docs tier. There is **no
effective R3 path**. If the deployment intentionally wants R3 later, that is a
new policy change with explicit demotion-free R3 overrides and a new risk
acceptance; do not add R3 silently.

## B1-B5 sequence

Run the steps in order. Do not start B2 until B1 passes, and do not start Bn+1
until Bn's exit condition is recorded.

### B1 — Validate the policy and caller offline

```bash
cd <change-harness-root>
python3 examples/pptforge/phase-b/validate_phase_b.py
```

The validator parses all JSON/YAML in this directory, scans for secret-shaped
content, loads the overlay through `change_harness.policy.load_policy`, and
asserts the effective ceiling and path map. It also refuses any R3 result unless
you pass `--allow-r3`; the R2 kit must not need that flag.

Exit condition: validator exits 0 and reports the effective ceiling `R2` with no
R3 probe.

### B2 — Pin and review the base-ref caller

`base-ref-caller.yml` is already pinned to the full audited SHA above. On an
authorized PPTForge branch (not performed by this kit):

1. Copy it to PPTForge's `.github/workflows/base-ref.yml`.
2. Keep `pull_request_target`, `contents: read`, the literal
   `test-command: python -m pytest`, and the full 40-character pin.
3. Open one pull request and record the **exact observed check name** GitHub
   reports for the reusable-workflow call. Do not guess it from the YAML name or
   job id.
4. Put only that observed name into `ruleset-plan.json` and the consumer
   `required_checks` list.

Exit condition: caller diff reviewed, pin is 40 lowercase hex characters, no
secret values, and the observed check name is recorded.

### B3 — Fill and apply the ruleset plan

Copy the spec, replace the deployment inputs, then generate and review the
candidate payload:

```bash
cd <change-harness-root>
cp examples/pptforge/phase-b/ruleset-plan.json /tmp/pptforge-ruleset-plan.json
# Replace both DEPLOYMENT_INPUT_... tokens with deployment values:
#   DEPLOYMENT_INPUT_BASE_REF_OBSERVED_CHECK_NAME -> the observed B2 check name
#   DEPLOYMENT_INPUT_ADJUDICATOR_APP_ID           -> positive integer App id
python3 tools/ruleset_plan.py \
  --input-json /tmp/pptforge-ruleset-plan.json \
  > /tmp/pptforge-ruleset-desired.json
```

The plan requires:

- `quality (3.11)`, `quality (3.12)`, and `quality (3.13)`;
- the observed `base-ref` check;
- `change-harness/verdict` and `change-harness/root-approval`, both bound to the
  deployment's adjudicator App;
- strict required status checks, the merge queue, pull requests, linear
  history, no force-push, and no deletion;
- `bypass_actors: []`.

Apply only after exporting the live ruleset, reviewing the diff, and obtaining
C0 root approval. A ruleset change is a C0 change and never auto-merges. Follow
[`docs/operations/gate/required-check-audit.md`](../../../docs/operations/gate/required-check-audit.md)
for the export/audit/diff/apply path.

Exit condition: the applied ruleset re-export shows every required check, strict
checks, the merge queue, and no bypass actors; the root approval is recorded.

### B4 — Enroll the three reviewer seats

`reviewer-plan.example.json` declares the three seats:

- `adversarial_reviewer` — WorkBuddy, HTTP/JSON execution, external signer;
- `primary_reviewer` — an independent command reviewer with its own runtime key;
- `contracts_reviewer` — a second independent command reviewer.

The two non-WorkBuddy seats must not reuse WorkBuddy's vendor, principal, model
family, framework, or context. Every owner keeps its private key and provider
credential outside the PPTForge checkout; only public keys enter the repository.

```bash
ch reviewer setup --root <PPTForge-root> \
  --plan examples/pptforge/phase-b/reviewer-plan.example.json --no-write
```

Current `main` accepts `target_risk: R2` in the reviewer plan (#794), and
`validate_phase_b.py` runs the real `build_reviewer_plan` check. If the harness
pin predates that fix, `ch reviewer setup` rejects the plan with "target_risk
must be R3"; re-pin to a harness commit that contains #794 instead of
relabelling the plan R3. The plan itself is secret-free and is not a registry or
a grant of authority.

Exit condition: three public keys enrolled, no private material in the repo, the
root-signed seat registry exists, and the reviewer status check passes.

### B5 — Activate a canary at R2 and rehearse rollback

After B1-B4, promote the R2 templates through a reviewed change: use
[`../change-harness.r2.yaml`](../change-harness.r2.yaml) as the consumer
`change-harness.yaml` with `autonomy: R2`, and
[`../profiles/r2.json`](../profiles/r2.json) as `profiles/r2.json`. Preview the
policy overlay plan with `ch policy calibrate --plan <plan.json>` before writing
it. Do not copy the R3 example or relabel it R2.

Then use a canary that is within the R2 ceiling:

1. Start with an R0 docs-only smoke, then an R1 tests-only change, then an R2
   `src/pptforge/**` change. Do not open an R3 release/deploy/infra pull request.
2. Confirm `quality`, the observed `base-ref` check, `change-harness/verdict`,
   and `change-harness/root-approval` all appear.
3. Confirm the merge queue is used and the merger identity merges.
4. Confirm the ledger records `CONSUMED` then `MERGED` with the expected head and
   tree bindings.
5. Open a C0 counterexample (`root/**` or `.github/workflows/**`) and confirm it
   does not auto-merge and does not consume a permit.
6. Rehearse rollback: stop auto-merge/queue, restore the previous required-check
   set if needed, and revert the caller on an authorized branch.

Exit condition: the R2 canary evidence and C0 rejection are recorded, and no
rollback is pending.

## Policy classification command

The exact offline classification command is:

```bash
cd <change-harness-root>
PYTHONPATH=src python3 - <<'PY'
from change_harness.policy import classify, load_policy

policy = load_policy("examples/pptforge/phase-b/consumer.policy.json")
expected = {
    "src/pptforge/app.py": "R2",
    "tests/test_app.py": "R1",
    ".github/workflows/ci.yml": "C0",
    "root/authority.yaml": "C0",
    "policies/consumer.policy.json": "C0",
    "ops/deploy.sh": "C0",
    "unknown/path.bin": "C0",
    "README.md": "R0",
    "docs/design/example.md": "R0",
    "docs/reviews/example.md": "R0",
    "docs/status.md": "R0",
    "docs/plan.json": "R0",
    "docs/roadmap.md": "R0",
}
for path, want in expected.items():
    got = classify([path], policy)["risk"]
    print(f"{path:38} {got}")
    assert got == want, (path, got, want)
assert all(value != "R3" for value in expected.values())
PY
```

## Root, reviewer, and App inputs

All values below are deployment inputs. They are not present in this kit and
must never be committed to the PPTForge tree.

| Input | Owner / source | Stored where |
|---|---|---|
| Root principal, root key id, root fingerprint | Deployment root principal, offline ceremony | `root/trustees.yaml`, `root/trustees.public.pem`; private key offline |
| Root-signed lightweight policy / trust policy | Root principal, offline signing | `root/` and its bundle; never in this kit |
| Three reviewer principals, owners, public keys | Reviewer owners | `root/seat-roster.json`, `root/reviewer-pubkeys/`; private keys at the reviewer |
| Adjudicator App id and installation id | Deployment App registration | `root/apps.yaml` and the `admission` environment; App private key only in environment secrets |
| Merger App id and installation id | Deployment App registration | Same, separate from the adjudicator |
| Observed `base-ref` check name | GitHub after the B2 pull request | `ruleset-plan.json` after substitution and the consumer `required_checks` list |
| Ruleset id and live export | GitHub repository settings | Reviewed `/tmp` export; not committed |
| C0 root approval for the ruleset change | Root principal | Approval record, never this kit |

The adjudicator App has `checks: write` and no `contents: write`; the merger App
has `contents: write` and no `checks: write`. They never share credentials. The
caller is not the verdict producer.

## Owner decision and remaining gaps

The 2026-12-10 owner decision resolves the R3-first contradiction: the product
supports R3, while PPTForge may truthfully have no R3 path and deploy at R2.
The ADRs, the PPTForge pilot runbook, the final sandbox/E2E docs, the coverage
matrix/G12 rows, program status, release channels, and the PPTForge examples now
distinguish product R3 capability from this consumer policy. The R3 examples
remain the product's R3 templates; they are not the Phase B inputs.

The following are still Phase B blockers, and none of them is resolved by this
kit:

- **PPTForge edits:** B2 is not applied here. The caller must be copied and
  reviewed on an authorized PPTForge branch; this kit does not touch
  `/home/10053917/source_code/PPTForge`.
- **Root material:** no root key exists in this repository or kit. The root
  ceremony, registry signature, lightweight policy, and C0 approval are offline
  operator actions.
- **Live App identity:** no App IDs or installation IDs are invented. The
  placeholder tokens in `ruleset-plan.json` are not valid App IDs and must be
  replaced before `tools/ruleset_plan.py` will accept the spec.
- **Observed check name:** the base-ref check name is unknown until a real
  pull request runs. Do not substitute `base-ref` or a guessed alias.
- **Ruleset application:** no live ruleset change is made. It requires the
  export/audit/diff path, root approval, and a reviewed apply.
- **Reviewer readiness:** the secret-free plan is accepted on current `main`,
  but enrollment still needs reviewer-owned public keys, a root-signed seat
  registry, and a live canary. No private key, token, or registry signature is
  part of this kit.
- **R2 activation tooling:** `scripts/ops/pptforge_activate.py` now accepts an
  explicit R2 target (`plan.target_risk` or `config.autonomy`), writes
  `profiles/r2.candidate.json`, and refuses R3 profile paths and the R3 kit
  under R2. The R2 path still needs the observed base-ref name, App IDs, a
  root-signed seat registry, and root approval; the B1-B5 sequence remains the
  live deployment path.
- **R3 path:** there is none in this consumer policy. All universal R3 entries
  are demoted with declared `demotions`.
- **Live claim:** B2-B5 have not run in PPTForge, so the R2 deployment is not
  live and no R3 change has run.
- **Release:** no tag, GitHub Release, PyPI publish, or production claim is
  authorized. The repository release freeze remains in force until PPTForge has
  a real R3 change live.

## No-R3 and no-release claim

This kit creates no R3 path and makes no R3 or release claim. The effective
policy ceiling is R2, every universal R3 path is explicitly demoted, and no
release, tag, PyPI publication, production traffic, or live enforcement is
authorized by these files. Applying B2-B5 is an operator action outside this
change. Deploying at R2 does not lift the release freeze; that still requires a
real PPTForge R3 change live.
