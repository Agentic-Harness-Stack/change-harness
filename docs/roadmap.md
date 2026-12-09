# Roadmap

> Target roadmap, not current enforcement. v0.1 is ADR 0040; final state is
> ADR 0041-0044. PPTForge is the active pilot target; zeren/doc-harness remain
> historical/parallel references.

> Current enforcement is **R0-only preview**. The L5 agent-native R0-R3 target is below; R1-R3 remain blocked until admission/quorum/verification and secret boundaries are wired. See `docs/program-status.md` and ADR 0002.

## v0.1: GitHub experimental preview -> agent-native target

Goal: make zeren and doc-harness use one change-governance control plane with embedded root, R0-only containment now, and a gated R0-R3 agent-native target with exact-tree evidence.

### Milestone 0: Design and trust root

- Publish RFC 0001 and schemas.
- Create `root/` with 1-of-1 trustee and offline key.
- Pin gate/verifier versions in `root/gates.lock`.
- Define C0 paths and policy layers.
- Publish threat model and red-mode notice.

### Milestone 1: GitHub admission core

- GitHub App with least privilege.
- Required check `change-harness/verdict`.
- App ID + head SHA + tree verification.
- ChangeContract / EvidenceBundle / PolicyDecision / MergePermit / Receipt.
- OPA policy bundle.
- Single-use permit via git-ref CAS ledger.
- `ch verify` and `ch why`.

### Milestone 2: Evidence hardening

- in-toto/DSSE + Sigstore signing.
- CI OIDC workload identity.
- Test-change rejection for behavior PRs.
- Hidden tests, coverage, mutation.
- App-ID spoof, stale-head, rebase, stacked-PR negative tests.
- Secret scan and fork PR policy.

### Milestone 3: L5 pilot on zeren/doc-harness

- Add `change-policy.yml` to both repos.
- Shadow mode on open PRs.
- Replace duplicate gate scripts.
- Target: enable agent-native R0-R3 after quorum/verification/secret gates; current L5 all-risk is not enabled.
- Auto-freeze, auto-revert, budget circuit breaker.
- Cost ledger and routing.

### Milestone 4: Agent seats and adapters

- `AgentPort` and adapter registry.
- Default seats: Kilo, Workbuddy, Qwen, Doubao, OpenClaw.
- Users can replace with Hermes, Codex, Claude Code, OpenHands.
- Independence attestations and witness signing.
- At most two review seats per PR by default.

### Milestone 5: Upstream absorption

- `upstream/pins.yaml` and `compatibility.json`.
- gh-aw adapter: safe-output authorization + decision_evidence.
- Sigstore/OPA/PR-Agent adapters.
- Recorded fixtures + weekly live canary.
- `upstream-watch.yml`.
- Upstream-first patch policy.

### Milestone 6: v0.1 release

- Public docs, demo repo, conformance suite.
- zeren/doc-harness cutover complete.
- Published cost and incident metrics.
- No GitLab/Gerrit implementation.
- No deploy/release automation.

## Post-v0.1

- GitLab adapter implementation.
- Gerrit adapter implementation.
- Optional separate root repository for teams/enterprises.
- Postgres/Tessera ledger.
- Hosted control plane.
- Public conformance program.
