# PPTForge Phase B deployment kit (R2 ceiling)

Status: **template only; not live**. This directory is a deployment kit for a
conservative PPTForge Phase B at an **R2 ceiling**. It does not modify the
PPTForge checkout, does not create or use a root key, does not contain live App
IDs or secret values, does not release anything, and makes no R3 claim.

The kit is intentionally separate from
[`examples/pptforge/change-harness.yaml`](../change-harness.yaml) and
[`examples/pptforge/profiles/r3.json`](../profiles/r3.json), which are the
existing final-state **R3** examples. Those files are not inputs to this kit.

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

**Blocked today:** `change_harness.review.reviewer_onboarding.build_reviewer_plan`
requires `target_risk: R3` (`src/change_harness/review/reviewer_onboarding.py:700`).
This R2 plan therefore cannot pass `ch reviewer setup` unchanged. Do not relabel
it R3 just to pass the tool. Either land an upstream change that accepts the
deployment's actual ceiling, or record an explicit owner decision that the
reviewer quorum is being provisioned for R3 capability while the policy remains
at R2. The plan itself is still secret-free and reviewable.

Exit condition: three public keys enrolled, no private material in the repo, the
root-signed seat registry exists, and the reviewer status check passes.

### B5 — Activate a canary at R2 and rehearse rollback

After B1-B4, use a canary that is within the R2 ceiling:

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

## What remains blocked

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
- **Reviewer enrollment:** `ch reviewer setup` currently requires
  `target_risk: R3`, so the R2 reviewer plan is blocked on that upstream
  restriction or an explicit owner decision.
- **R3 path:** there is none. All universal R3 entries are demoted with declared
  `demotions`.
- **Release:** no tag, GitHub Release, PyPI publish, or production claim is
  authorized. The repository release freeze remains in force.

## Contradictions with the existing examples/docs

The existing corpus still describes an R3-first PPTForge rollout. These are the
places that contradict this R2 plan:

- `docs/adr/0042-final-state-authority-and-rollout.md:60` — PPTForge's first live
  PR runs at R3; R0/R1/R2 are later canaries, and a return to R0-first is a new
  ADR.
- `docs/adr/0041-final-state-managed-control-plane.md:45` and `:94` — first live
  PPTForge PR at R3, no shadow phase.
- `docs/operations/pilots/pptforge-pilot.md:4`, `:39`, `:66`, `:254`, `:260`,
  `:546`, `:596`, `:669` — the pilot runbook is R3-first and says not to copy
  the example while lowering `mode` or `autonomy`.
- `examples/pptforge/change-harness.yaml:4` and `:28` — declares the final R3
  policy and `autonomy: R3`.
- `examples/pptforge/profiles/r3.json:80` — `autonomy_ceiling: R3`; no R2 profile
  is shipped.
- `docs/operations/release-channels.md:8` — the freeze is worded as "until
  PPTForge R3 is live and the Phase B canary/rollback gates pass"; an R2-only
  Phase B cannot satisfy the R3 half of that sentence.
- `docs/operations/pilots/final-sandbox.md:70` and
  `docs/operations/final-e2e.md:76` — still describe the first live R3 pull
  request.
- `docs/design/coverage-matrix.md:21` and
  `docs/design/control-plane/final-control-plane-service.md:678` — target G12 is
  the first live PPTForge R3 PR.
- `docs/program-status.md:4` — target `autonomy: R3-unrestricted` with the
  current reference deployment at R0-only; there is no R2 track.
- `scripts/ops/pptforge_activate.py:93` — its required-check set omits
  `change-harness/root-approval`, and the tool rejects any non-R3 config/profile
  at `:1803` and `:1844`.
- `src/change_harness/review/reviewer_onboarding.py:700` — reviewer plans must
  declare `target_risk: R3`.

The tools may be correct for the final-state R3 target; they are not compatible
with an R2-ceiling deployment without an explicit upstream change or an owner
risk decision. This kit records the conflict rather than editing those files.

## No-R3 and no-release claim

This kit creates no R3 path and makes no R3 or release claim. The effective
policy ceiling is R2, every universal R3 path is explicitly demoted, and no
release, tag, PyPI publication, production traffic, or live enforcement is
authorized by these files. Applying B2-B5 is an operator action outside this
change.
