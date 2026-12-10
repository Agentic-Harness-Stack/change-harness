# Prior Art and Standards Adoption

> Research/reference snapshot. Projects and conclusions are not current authority; see the ADR index.


## Why this workstream exists

Change Harness must not rebuild proven primitives. This workstream decides what to adopt, adapt, or build, and adds license/security/maintenance checks before adoption.

## Adopt / Adapt / Build matrix

| Area | Community prior art | Decision | Acceptance |
|---|---|---|---|
| Merge queue / candidate tree | Bors-ng, Zuul, Prow Tide, GitHub merge queue | **Adapt** | provider-neutral queue port; candidate tree rebind; stale head rejection |
| Provenance / attestations | in-toto, SLSA, Sigstore cosign, Rekor, Tekton Chains | **Adopt formats, adapt semantics** | SLSA/in-toto predicate shape; cosign verification; agent quorum predicate |
| Policy | OPA, Conftest, Gatekeeper, Kyverno | **Adapt** | policy bundle digest; deterministic local fallback; path/risk parity tests |
| Service/agent identity | SPIFFE/SPIRE, OIDC | **Adopt** | workload identity; short-lived credentials; no static agent key in PR jobs |
| Root trust / updates | TUF | **Adapt** | signed root metadata; key rotation and revocation; offline root |
| Supply chain | Syft, OSV-Scanner, Grype, OpenSSF Scorecard | **Adopt now / defer alternatives** | Syft + OSV + license gate and Scorecard are wired; Grype deferred for image coverage |
| Test evidence | JUnit, Bazel, Nix, TestGrid/Prow | **Adopt JUnit; adapt reproducibility** | JUnit freshness; expected IDs; reproducible build digest |
| Agent orchestration | LangGraph, AutoGen, CrewAI, MCP | **Do not use as authority** | orchestration may propose work; it cannot approve/merge |
| AI code review (external CLI) | Alibaba Open Code Review (`alibaba/open-code-review`, Go, Apache-2.0) | **Adapt, advisory** | pluggable through `ReviewerAdapter`; JSON/SARIF parsed to `ReviewerOutput`; never authority; a quorum entry only after a mode A/C content signature |
| Secrets / KMS | Vault, cloud KMS, OIDC federation | **Adapt** | no repo-scoped secrets in PR workflows; short-lived signing |

## Non-goals

- Do not adopt a vendor SaaS merge queue as the trust root.
- Do not trust an agent framework's self-reported state as evidence.
- Do not add a dependency without license, version pin, CVE, and maintenance review.
- Do not replace in-toto/SLSA/JUnit with novel formats where a standard exists.

## Integration backlog

1. Map the existing evidence bundle to an SLSA/in-toto predicate and test cross-verification.
2. Add an OPA/Conftest policy parity test against the local classifier before replacing it.
3. Use cosign-attested agent attestations rather than ad-hoc signatures.
4. Add SPIFFE/SPIRE/ OIDC identity binding for agent/service principals.
5. Adopt TUF-style signed root metadata for gates, policies, revocations.
6. Add SBOM/CVE/Scorecard to daily/weekly cadence.
7. Compare candidate-tree behavior with Bors/Zuul/Prow before implementing merge queue.
8. Record each adopt/adapt/build decision in an ADR with license and security evidence.

## Official references and detailed decisions

### Policy

- OPA bundles: https://www.openpolicyagent.org/docs/latest/management-bundles/
- OPA policy testing: https://www.openpolicyagent.org/docs/latest/policy-testing/
- Conftest: https://www.conftest.dev/
- Gatekeeper: https://open-policy-agent.github.io/gatekeeper/website/docs/
- Kyverno: https://kyverno.io/docs/

Decision: **OPA is the only policy authority; Conftest is the policy test/lint harness.** Gatekeeper/Kyverno are Kubernetes admission controllers and are not source-change authorities. Keep the local classifier as a shadow oracle only during migration. Signed OPA bundle digest, manifest revision, and OPA version must be bound into decisions/permits. `opa eval` does not verify bundle signatures; verify separately or use OPA signing configuration. Never use `conftest --update` or mutable `:latest` in the gate.

### Identity

- SPIFFE concepts: https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/
- SPIRE OIDC federation: https://spiffe.io/docs/latest/keyless/oidc-federation-aws/
- GitLab OIDC: https://docs.gitlab.com/ci/secrets/id_token_authentication/

Decision: **adopt SPIFFE IDs and short-lived SVIDs; adapt the OIDC verifier into an IdentityPort.** GitHub/GitLab OIDC is a bootstrap/normalization path, not the universal identity model. No static PR secrets or App keys in agent-visible jobs. Cache/pin JWKS for air-gapped environments; fail closed when identity is unavailable.

### Root trust

- TUF spec: https://theupdateframework.github.io/specification/latest/
- python-tuf: https://github.com/theupdateframework/python-tuf

Decision: **adopt TUF-shaped root/targets/snapshot/timestamp metadata** for gates, policies, and revocations. Root stays offline with a threshold; timestamp is online and short-lived. Bind root/targets/snapshot/timestamp versions and revocation epoch into permits. Do not invent a signature format or rely on a single mutable trust-policy bundle. OPA bundle signatures are defense in depth, not a substitute for TUF freshness/rollback protection.

### Merge queue

- Bors-ng: https://github.com/bors-ng/bors-ng (archived; adapt semantics only)
- Zuul gating: https://zuul-ci.org/docs/zuul/latest/gating.html
- Prow Tide: https://docs.prow.k8s.io/docs/components/core/tide/
- GitHub merge queue: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue
- GitLab merge trains: https://docs.gitlab.com/ci/pipelines/merge_trains/

Decision: **build a provider-neutral MergeQueuePort; adapt proven semantics.** Test the exact candidate tree; invalidate on base/head/epoch/reorder changes; rebuild the suffix after failure; bisect only when attribution is unclear; bind permit to candidate tree, queue entry/epoch, batch, and merge method; verify landed tree equals tested candidate. GitHub/GitLab queue features are adapters, never the trust root.

## Adoption order

1. Policy parity (OPA/Conftest) with signed bundle and shadow classifier.
2. Identity normalization and offline JWKS; then SPIFFE/SPIRE workload identity.
3. TUF-shaped root metadata and version/revocation binding.
4. MergeQueuePort with serial candidate fallback, then speculative/batch behavior.

## Current status

In-toto Statement v1 wrapper is implemented. OPA/SPIFFE/TUF/merge-queue decisions are recorded in ADR 0003; integrations remain backlog, not implemented. This workstream is required before claiming provider-neutral or production-grade supply-chain guarantees.

## 2026-12 review addendum

The detailed review, community snapshot, and acceptance criteria live in
[`docs/reviews/archive/0002-open-source-integration-review.md`](../../reviews/archive/0002-open-source-integration-review.md).
The machine-readable candidate list is `tools/oss_candidates.json`; refresh the
landscape with `python3 tools/oss_landscape.py`.

**Historical implementation snapshot (2026-12-10 review; earlier `b90f071`).** The in-toto
Statement wrapper, DSSE PAE, cosign blob signing, keyless reviewer bundles,
JUnit/CTRF parsing, `merge_group` exact-tree workflow, OPA shadow + bundle
build/parity, SBOM/CVE/license audit, Scorecard, and weekly upstream-watch exist.
OPA is **still not** the authority, SLSA provenance is **not** mapped, online
Sigstore transparency is **off** (`--insecure-ignore-tlog=true`), and TUF/SPIFFE
are **design only**. The earlier gate-classification finding is superseded: ADR 0040 defines C0
as `root/**`, `spec/**`, and `.github/workflows/**`; `scripts/**` and
`policies/**` are R2. The admission base uses the PR base `$BASE`, matching
trusted_evidence.

### Additional adopt/adapt decisions

| Area | Community prior art | Decision | Acceptance |
|---|---|---|---|
| Workflow/CI hardening | actionlint, zizmor, harden-runner | **Adopt now; harden-runner deferred** | every `uses:` is a 40-hex SHA; actionlint/gitleaks pinned; zizmor binary advisory; harden-runner blocked by org Actions allowlist |
| SBOM | Syft (CycloneDX), cdxgen | **Adopt now** | SBOM is evidence, never authority; one generator per ecosystem |
| Vulnerability | OSV-Scanner, Grype, Trivy, dependency-review-action | **Adopt now** | Syft 1.57.2 + OSV 2.7.1 wired; high/critical fail. Grype deferred (OSV primary); dependency-review deferred (private Team repo lacks Code Security) |
| VEX | OpenVEX spec, vexctl | **Adapt** | signed VEX with provenance; no unsigned suppression |
| Artifact attestations | GitHub `actions/attest-build-provenance`/`actions/attest`, cosign/Sigstore bundle | **Adopt/Adapt** | GitHub-native SBOM attestation is deferred pending private-repo availability; cosign remains provider-neutral/offline. `slsa-github-generator`/`slsa-verifier` are archived |
| Transparency | Rekor, timestamp-authority | **Adapt** | online inclusion proof; offline trusted root + timestamp; record the mode |
| Static analysis / review | Semgrep, CodeQL, SARIF, reviewdog, PR-Agent, Open Code Review | **Adapt advisory** | parse JSON/SARIF; deterministic SAST + LLM review + optional human seat; risk-based quorum; findings are evidence, never approval |
| Test evidence | JUnit, CTRF | **Adopt JUnit, adapt CTRF** | JUnit baseline; CTRF 0.3.0 validate + JUnit conversion wired; no custom test format |
| Supply-chain posture | OpenSSF Scorecard, Allstar | **Adopt Scorecard, defer Allstar** | private-repo weekly SARIF artifact (`publish_results: false`); posture report, not merge authority |
| Dependency updates | Dependabot, Renovate | **Adapt** | Existing Dependabot weekly config covers pip and GitHub Actions; SHA bumps still require version comments and pin review; Renovate deferred (AGPL) |
| Supply-chain graph | GUAC, Chainloop | **Evaluate** | read-only evidence index/complement; never authority |
| Policy distribution | OPA + Conftest + Regal | **Adopt now** | OPA shadow `policy.rego` is 50/50 on the corpus, has 9/9 OPA policy tests, Regal lint, a Conftest C0/R0 smoke, and a build/sign/verify bundle path; signed bundle and authority switch still required; rollback |
| Ledger backends | Trillian, Tessera, immudb | **Defer** | git ref remains v0.1; sign events first |

### Adoption order (2026-12)

1. **P0**: keep every action SHA-pinned (the four mutable refs were fixed on
   2026-12-07); actionlint/zizmor; gitleaks; Syft +
   OSV/Grype + dependency-review; Scorecard; OPA shadow parity; in-toto/SLSA
   mapping + Sigstore bundle; GitHub-native attestations; registry truth.
2. **P1**: OPA authority; Rekor/timestamp; `merge_group`; CTRF/SARIF; OpenVEX;
   Renovate/Dependabot; harden-runner.
3. **P2**: TUF, SPIFFE/SPIRE, Trillian/Tessera/immudb, GUAC/Chainloop,
   ORT/ScanCode, ORAS/notation, OpenTelemetry, reproducible builds, multi-forge.

**Rule added by the review:** every gate-critical component named in a design or
status document must either have an active pin and a conformance path, or be
explicitly marked `design-only`. Documentation must not imply that a component
is in the trusted path before that is true.
