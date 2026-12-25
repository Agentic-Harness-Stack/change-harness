# Repository layout boundaries

Change Harness uses directory boundaries to make authority visible. This note is
the **current, machine-checked contract** for the polyglot tree; ADR 0001
remains the long-term target. `tests/contract/architecture/test_layout_contract.py` enforces the two
tables below, so a new top-level directory or a new workflow cannot land
without a contract row. Structural gate invariants (admission-test location,
C0 classification) live separately in `tests/contract/architecture/test_repository_layout.py`.

The historical migration rationale is in
[directory-structure.md](directory-structure.md); the control-plane boundary is
recorded in [ADR 0038](../../adr/0038-control-plane-boundary.md); the module-level
mapping and cycle-breaking plan are in [source-layout.md](source-layout.md) and
[ADR 0039](../../adr/0039-source-and-test-layout.md). ADR 0039 is accepted for the
current experimental domain layout (owner-ratified 2026-12-11); the table below
remains the current machine-checked contract, and further moves need a new ADR.

**Product/repository target (ADR 0041-0044; ADR 0045 reviewed evidence/landing target; not live):** `change-harness` is one
product repository. The final product compiles and deploys one tool/image/chart
from `src/change_harness` (hermetic core/CLI), `services/control-plane` (server
package), and `deploy/control-plane` (Dockerfile/helm), with one
version/release/SBOM/manifest/chart. A separate Git repository for the base
service is not the target; commercial/enterprise is a private, license-gated
overlay in the same build system. One `ch`/server image may contain both the
CLI and the server; they run as separate processes, the `server` extra keeps
server dependencies out of CLI-only installs, and the core never imports the
server.

## Runtime map

Three runtimes coexist by design; each directory declares its own in the
contract table.

| Runtime | Where | Toolchain / entrypoint |
|---|---|---|
| Python 3.12 | `src/`, `scripts/**/*.py`, `scripts/{ci,ops}/`, `tests/`, `tools/`, `gate/admission-tests/`, `upstream/` | `pyproject.toml` (`requires-python >=3.12`), CI `test`/`test-311`/`quality`, `PYTHONPATH=src python3 -P -m unittest discover -s tests` |
| Node ESM (no package manager) | `gate/github/*.mjs`, `gate/github/tests/*.test.mjs`, `scripts/ceremony/root_decrypt_key.mjs`, `scripts/ceremony/root_keygen.mjs` | `node --test`; **zero third-party dependencies** (see below) |
| PowerShell | `scripts/ceremony/root_ceremony.ps1`, `scripts/ceremony/root_sign_grants.ps1`, `scripts/ceremony/root_sign_policy.ps1` | Offline root ceremony only; never executed in CI |

The mixed runtime is intentional and bounded: Node owns the GitHub merge gate,
PowerShell owns the offline key ceremony, Python owns everything else.
`scripts/` is still a flat mix of `.py` / `.ps1` / `.mjs`; the non-Python
ceremony scripts are now under `scripts/ceremony/`. The `.ps1` files are
currently **neither pinned nor listed in `GATE_UNPINNED_DEV`**; closing that
executable-pin gap is required.
Authority-bearing operator tools are grouped under `scripts/ops/` and pinned;
most ceremony and adopter utilities are explicitly unpinned in
`GATE_UNPINNED_DEV`. Moving a pinned entry still needs a `root/gates.lock`
regeneration.

## Top-level directory contract

Every tracked **non-hidden** top-level directory has exactly one row. `Pinned` records whether
files under the path are digest-pinned by `root/gates.lock` — pinning is
**file-level**, via the explicit `GATE_SCRIPT_FILES` / `GATE_WORKFLOW_FILES`
tuples in `scripts/check_trust_policy.py`, not a blanket directory rule. The
`Risk` column follows `policies/change-harness.policy.json`; unmatched paths
fall back to `default_risk: C0`.
The C0 entries for `deploy/` and `services/` are
the current fallback, not the ADR 0040 target; ADR 0040 requires an explicit
R2/R3 classification before treating them as non-C0. The final multi-tenant
service/Remote UI is a separate package/runtime target in this same product
repository (ADR 0041/0043).

| Path | Role | Runtime | Risk / owner | Pinned | Verification entrypoint |
|---|---|---|---|---|---|
| `.github/` | CI workflows, issue/PR templates, `CODEOWNERS`, dependabot config. | YAML | C0 for `.github/workflows/**`; R2 for metadata | Yes — every workflow via `gate_workflows_digest` | `python3 scripts/check_workflow_boundaries.py --root . --environment admission` |
| `templates/` | Copyable host templates under `templates/hosts/` (GitHub base-ref reusable workflow and its active copy, PPTForge caller, GitLab CI, reviewer workflows); only `.github/workflows/base-ref.yml` is active. | YAML / Markdown | R2; host adapter owner; `README.md` truth docs are R3 | No — explicitly tiered and removed from the pin set (2026-12-11) | `PYTHONPATH=src python3 -m unittest tests.unit.hosts.test_github_adapters` |
| `deploy/` | Deployment assets: systemd units, offline bundle, control-plane image/compose/Helm, signer image/compose, and the native PyInstaller/deb/rpm build. Control-plane/signer/Helm are target previews, not v0.1 production support. | Config / Markdown / Docker / native packaging | R3 (explicit, 2026-12-11) | No (the packaging workflows are pinned as workflows) | `native-build.yml`; `container-smoke.yml`; manual review |
| `docs/` | Design contracts, ADRs, RFCs, reviews, reports, operations notes, plan, and repository-local images. | Markdown / JSON / PNG | R0 by default; R3 for `docs/design/**`, `docs/reviews/**`, `docs/plan.json`, `docs/roadmap.md`, `docs/status.md`; R2 for `docs/rfc/**` | No | `tests.contract.docs.test_docs_layout` (zero broken links, no duplicate dirs) |
| `examples/` | Example consumer configs and manifests; documentation only, never authority. | JSON / YAML / Markdown | R2 (explicit, 2026-12-11); `README.md` truth docs are R3 | No | No CI entrypoint; consumed by hand |
| `gate/` | Main-controlled gate: `gate/admission-tests/` (Python hidden oracle) and `gate/github/` (Node merge/verdict gate + tests). | Python + Node ESM | R2; pinned | Yes — every file under `gate/` is in `GATE_SCRIPT_FILES` | `node --test gate/github/tests/*.test.mjs` (CI `node-gate`; 3 targets) |
| `integrations/` | One manifest per third-party project; indexes adapter, upstream pin, conformance, tools, examples, docs. Never code, never authority. | JSON / Markdown | R2 metadata; authority `none` | No | Schema tests in `tests/` |
| `policies/` | Risk classification policy and trust inputs consumed by the gate. | JSON / Markdown | R2; pinned | Yes — policy JSON, parity corpus, and rego are in `GATE_SCRIPT_FILES` | `scripts/policy_parity.py` |
| `profiles/` | Verification profiles; `profiles/change-harness.json` is the pinned default. | JSON / Markdown | R2; pinned live profile | Yes — `profiles/change-harness.json` | `tests.contract.schemas.test_schemas` |
| `root/` | Root-of-trust anchors: `gates.lock`, trustees, public keys, trust policy. | JSON / YAML / PEM | C0; root principal; live main ruleset does not enforce path-specific PR blocking | This directory *is* the pin source | `python3 scripts/check_trust_policy.py --root-dir . ...` |
| `keys/` | Public attestation keys used by reviewer/quorum verification; private halves never enter the repository. | PEM / JSON | C0; root principal | No | `ch quorum check` / reviewer evidence verification |
| `scripts/` | Pinned CI, gate and root entrypoints, plus `scripts/ops/` authority-bearing operator tools; flat layout outside `ops/` is temporary until behavior extraction lands. | Python + PowerShell + Node ESM | R2; pinned trusted set | Partly — admission-closure and gate entrypoints (trusted `.py` and `.mjs` files) and every `scripts/ops/` executable are in `GATE_SCRIPT_FILES`; the PowerShell ceremony scripts are neither pinned nor in the explicit unpinned set (gap), and remaining dev utilities are listed in `GATE_UNPINNED_DEV` | `python3 -P -m unittest discover -s tests` |
| `services/` | Control-plane service package/runtime target in the same product repository: experimental single-tenant preview today (webhook dispatch, optional FastAPI app, auth/credentials/tenant/service/audit modules, single-tenant SQLite store/Remote UI, signer client); the pure host adapters live in the core `src/change_harness/hosts/` package; not a gate dependency; multi-tenant service and HA remain target. Released with the core as one version/release/SBOM/manifest/chart. | Python / Docker / Markdown | R3 (explicit, 2026-12-11); `README.md` truth docs are R3 | No — explicitly tiered and removed from the pin set | `python3 -m unittest discover -s services/control-plane/tests` |
| `spec/` | Machine-readable JSON Schemas and conformance fixtures. | JSON / Markdown | C0; root principal | Yes — the `schemas` section of `root/gates.lock` | `tests.contract.schemas.test_schemas` |
| `src/` | Installable Python package `change_harness` (CLI, verifier, application code); domain packages `hosts/`, `evidence/`, `review/`, `policy/`, `root/`, `verification/`, `custody/`, and `cli/` exist with flat compatibility shims. `report`, `admission_cli`, and `resources` remain flat because they are pinned admission-closure or cross-domain runtime modules. | Python | Mixed: trusted/evidence closure is R2 and pinned; ordinary modules are R2; publisher/trust-policy verifiers stay C0 by default | Partly — see `GATE_SCRIPT_FILES` | `PYTHONPATH=src python3 -P -m unittest discover -s tests` |
| `tests/` | PR-editable unit, contract, integration and workflow tests. Never the hidden oracle. | Python | R1; PR authors | No | `PYTHONPATH=src python3 -P -m unittest discover -s tests`; `python3 tests/contract/authority/c0_effective_map.py --check` |
| `tools/` | **Read-only** developer and evidence helpers (encoding guard, live-pins preflight, docs-integrity ratchet, sandboxes, plan/diff/audit previews). Authority-bearing merge/sign/release/activation tools live in `scripts/ops/`. New production gate code belongs in `gate/` or `src/`. | Python / Markdown | R2; mixed pinned/dev | Partly — workflow-invoked tools are in `GATE_SCRIPT_FILES`; the rest are listed in `GATE_UNPINNED_DEV` | `python3 tools/check_encoding.py --root .`; `python3 tools/live_pins.py --root . --json`; `python3 tools/check_docs_integrity.py --root .` |
| `upstream/` | Upstream pin, registry and conformance checker. | Python / JSON / YAML | R2 | No | `python3 upstream/upstream_check.py` |

Top-level files are not directories but still carry authority:
`Makefile`, `pyproject.toml`, `.gitattributes` are R2 and pinned in
`GATE_SCRIPT_FILES`; changing one moves `root/gates.lock` (C0).
`SECURITY.md`, `.editorconfig`, `.pre-commit-config.yaml`, `ruff.toml`,
`mypy.ini` are R2 toolchain inputs. `README.md`, `README.zh-CN.md`,
`CHANGELOG.md`, `CONTRIBUTING.md`, `GOVERNANCE.md`, `MAINTAINERS.md`,
`CODE_OF_CONDUCT.md`, `LICENSE` are documentation (R3 for the truth documents
named above, R0 otherwise). `.regal/` is tracked tool configuration for the Rego
policy sources; it is not a top-level authority boundary and has no contract row. `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`,
`uv.lock`, `requirements*.txt` are listed as **both R2 and dependency_paths** —
adding one is not a neutral formatting change.

## Workflow index

The workflow index below is machine-checked; the reusable
`change-harness-*.yml` files use `workflow_call` and are called by consumer
repositories pinned to a SHA.
There is deliberately no in-repo `uses:` reference to them — consumers check
out `.change-harness-runtime/` and pass `--reusable-sha` themselves. `verdict.yml` is
the only `workflow_run` workflow and is triggered by a completed
`evidence.yml` run.

| Workflow | Trigger | Required check | Role |
|---|---|---|---|
| `v02-acceptance.yml` | `workflow_dispatch` | No | Runs the v0.2 acceptance matrix (local/offline drills and evidence checks) |
| `artifact-freeze.yml` | `workflow_dispatch` | No | Builds or collects the five Python distributions, native Windows/Linux artifacts, container image tar, Helm chart, and SBOMs from one commit; writes SHA-256 and freeze manifests and reports missing artifacts without publishing |
| `ci.yml` | `pull_request`, `push(main)` | `test`, `test-311`, `ledger-integrity` (main protection ruleset) | Full Python suite in `test`; `test-311` compatibility subset; hosted quality/node-gate/review-security/test-311/ledger-integrity; ledger chain; clean-env package install; ceremony dry run; trust policy check |
| `container-smoke.yml` | `pull_request`, `push(main)` | No | Builds the one-product image, runs CLI/server smoke, and checks the non-root/no-secret image contract |
| `coverage.yml` | `push(main)` (code paths), `workflow_dispatch` | No | Main coverage ratchet on ECS self-hosted runner; code-path-only trigger, no artifact upload |
| `branch-hygiene.yml` | `schedule`, `workflow_dispatch`, `pull_request(closed)` | No | Reclaims stale or closed-PR remote branches while keeping `main`, `ledger`, protected, and open-PR branches |
| `platform-smoke.yml` | `pull_request`, `push(main)` | No | Cross-platform wheel smoke: installs the core wheel, checks CLI/UI assets, and runs runtime/UI/server tests on Ubuntu, Windows, and macOS |
| `native-build.yml` | `pull_request`, `push(main)`, `workflow_dispatch` | No | Builds the Windows portable ZIP and Linux deb/rpm, then smokes the frozen executable without system Python on Windows and in clean Ubuntu/Fedora containers |
| `release.yml` | `push(tags v*)` | No | Builds and publishes wheels, container image, Windows ZIP, and Linux deb/rpm from one tag; attaches checksums, SBOM, and signatures |
| `evidence.yml` | `pull_request` | No | Builds the raw evidence artifact consumed by `verdict.yml` |
| `policy-shadow.yml` | `pull_request` | No | Advisory policy shadow / parity comparison |
| `reviewer-evidence.yml` | `pull_request` (same-repo, non-draft) | No | Runs registered reviewer seats against the PR diff as data, signs per-seat attestations, and uploads `reviewer-evidence-<seat>` artifacts for `verdict.yml` |
| `verdict.yml` | `workflow_run` (`evidence` completed) | Publishes `change-harness/verdict` | Privileged adjudication: `inspect` -> `test` -> `verify` -> `merge`; publishes the check via `gate/github/check_run.mjs` |
| `base-ref.yml` | `workflow_call` | No | Harness-owned trusted base-ref reusable workflow; consumer caller pins a full SHA and the result remains advisory |
| `change-harness-pr.yml` | `workflow_call` | No | Reusable preflight for consumer PRs |
| `change-harness-verify.yml` | `workflow_call` | No | Reusable verification stage |
| `change-harness-verdict.yml` | `workflow_call` | No | Reusable verdict stage (also publishes the advisory `change-harness/verdict`) |
| `change-harness-enforce.yml` | `workflow_call` | No | Reusable enforce stage: `inspect` -> `test` -> `verify` -> `merge` |
| `change-harness-merge-group.yml` | `merge_group` | `exact-tree` (when configured) | Read-only candidate-tree check: rebuilt merge tree must equal the `merge_group` synthetic commit tree (`head_sha^{tree}`), not the PR head |
| `scorecard.yml` | `schedule`, `push(main)`, `workflow_dispatch` | No | Weekly private-repo Scorecard SARIF artifact; `publish_results: false` |
| `v02-acceptance.yml` | `workflow_dispatch` | No | Manual v0.2 acceptance matrix: installs service/test extras, pinned Helm, and runs the local acceptance checks |
| `upstream-watch.yml` | `schedule`, `workflow_dispatch` | No | Weekly pinned-upstream release/advisory report; no writes |

The `main protection` ruleset additionally requires linear history. Strict
up-to-date branches are a **target**, not live: the current ruleset has
`strict_required_status_checks_policy=false`. `ledger protection` is **not live**: ruleset `27869340` had no rules and
`GET rules/branches/ledger` returned `[]` on 2026-12-10, so the branch is
writable with `contents: write`; protecting it is a stable-v0.1 gap. Adding a workflow changes `gate_workflows_digest` and needs a
root pin regeneration.

## Node gate boundaries

The Node gate is a **zero-dependency ES module**, not an under-managed package:

- Every import in `gate/github/*.mjs` and `gate/github/tests/*.test.mjs` is
  either a `node:*` builtin or a relative path. `gate/github/package.json`
  declares no `dependencies` / `devDependencies` / `optionalDependencies` /
  `peerDependencies`.
- `gate/github/package.json` has one `test` script with three targets:
  `node --test tests/merge_pr.test.mjs tests/verify_oidc.test.mjs
  tests/check_run_direction.test.mjs`. All targets exist, and
  `tests/contract/architecture/test_layout_contract.py` checks their existence.
- Therefore **no lockfile is correct here**. `package-lock.json`,
  `pnpm-lock.yaml` and `yarn.lock` are R2 + `dependency_paths` in the policy and
  are not currently pinned; committing an empty one would add a dependency file
  with no reproducibility benefit. The original ticket's "no lockfile"
  item is a false positive and is closed as such.
- CI runs the Node gate in the `node-gate` job (`.github/workflows/ci.yml`);
  a fresh run on the CI-pinned Node 24.13.1 reports **52 passing**. Adding/changing the job
  still touches `.github/workflows/**` (C0) and needs the `workflow` OAuth scope.

## Rules

- The admission tests are a main-controlled gate control, not an ordinary test
  suite. They live under `gate/admission-tests/` so `unittest discover -s tests`
  cannot include them. "Hidden tests" remains the historical term for the same
  control.
- Gate files under `gate/**` are pinned. Do not add documentation or unpinned
  files there; put boundary notes in `docs/`.
- Moving gate files, editing the verdict workflow, and regenerating
  `root/gates.lock` must land in one change. A split change leaves the gate pin
  stale.
- **Pins are live bindings over a file set, not a snapshot of one tree.**
  `gate_scripts_digest` and `gate_workflows_digest` are computed with
  `directory_digest` over `GATE_SCRIPT_FILES` / `GATE_WORKFLOW_FILES`. When
  several agents work in parallel, a pin computed on one tree is invalidated by
  any concurrent change to a pinned file. Recompute **both** digests on the
  final merged tree and require `check_trust_policy ok:true` immediately before
  merging; a clean text merge of `root/gates.lock` is not sufficient.
- **The binding is also live across concurrently open PRs, not only against
  `main`.** Two PRs that each recompute their pins correctly on their own tip
  still conflict semantically: whichever lands second inherits stale digests,
  because the first landing changed the pinned file set underneath it, and the
  correct final value is the same for either merge order. Agree a merge order,
  then recompute both digests on the combined tree with
  `python3 tools/live_pins.py --root <merged-worktree> --json` and require
  `check_trust_policy ok:true` before the second PR lands. GitHub's
  `mergeable=MERGEABLE` only rules out textual conflicts; it does not prove
  the trust chain is self-consistent.
- `scripts/ops/` is the authority-bearing operator tree: merge, ruleset apply,
  public-release staging, activation, signing, and R1 registry/key tooling.
  Every executable there is pinned in `GATE_SCRIPT_FILES`. Read-only plan,
  diff, audit, sandbox, and evidence helpers stay in `tools/`.
- `scripts/{ci,ops}` and `tests/{unit,contract,integration,e2e,workflows,package}`
  have landed as real tiers; `scripts/dev` does not exist. Create a new
  subdirectory only when a real target moves there; do not add empty placeholders.
- Every new top-level directory or `.github/workflows/*.yml` file must add its
  contract row in this document in the same change; the layout test fails
  otherwise.
- **`src/change_harness/` must never use `assert` as a runtime guard.** `python
  -O` strips every assertion, so an invariant check implemented with `assert`
  silently disappears and a broken invariant becomes a `None` value instead of
  an error. Use an ordinary `if ... is None: raise <ModuleError>(...)` branch,
  a narrowing helper such as `consumer_config._require_text`, or `typing.cast`
  for pure static type narrowing. `tests/contract/architecture/test_no_runtime_asserts.py` is a
  zero-tolerance ratchet (no exception set) and exercises the guards under
  `-O`. ``assert`` inside ``tests/`` is fine: unittest assertions are method
  calls, not statements guarded by the optimizer.
- **`docs/plan.json` evidence paths must resolve at HEAD.** An `evidence`
  entry shaped like a repository path is checked by
  `tools/check_docs_integrity.py`; the plan-reference baseline is empty, so any
  new dangling path fails closed. Historical artifacts no longer in the tree
  stay as descriptive notes (exact filename plus a pointer to
  `docs/reports/README.md`), never as path-shaped strings. `./` prefixes and
  `#fragment` suffixes are normalised before the check, so they cannot bypass
  it. Zero baselines are the intended end state of a ratchet, not a gap in
  coverage.
