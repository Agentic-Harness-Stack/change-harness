# Competitor teardown: Chainloop, AGT, and Skylos — 2026-12-10

> **Research snapshot:** this teardown is a research/input record, not current enforcement or a live competitor claim. Recheck external facts before use.

Status: **point-in-time research report**, not an active finding or an
authority on the current state. Base: `origin/main` at `eb34c6e`.

Scope: deep code reading plus local trials of the three closest projects. The
goal is to decide what Change Harness should borrow, avoid, and make different
before a public high-star launch.

## Versions and method

| Project | Version | Commit | License | Local trial |
|---|---|---|---|---|
| Chainloop | `v1.141.2` | `d40cccf12019bb4e87912eeb72d1bb7f9f702a11` | Apache-2.0 | CLI binary; policy dev loop; local trace around a real Claude Code session; full control plane via Docker Compose, org/contract/workflow/attestation push. Policy provider not configured. |
| Microsoft Agent Governance Toolkit (AGT) | `4.1.0` | `0de71ca6c95cf8b9b975ac96f48eaa7826bbe258` | MIT | `pip install agent-governance-toolkit[full]`; policy allow/deny/approval; `agt doctor`, `lint-policy`, `verify`. |
| Skylos | `5.11.0` | `bff3152d0638f153d2931d727d80a719bdefd611` | Apache-2.0 | `pip install skylos`; full scan; `done` gate; agent hooks; live Claude Code block. |
| Bernstein | `4.0.4` | `1111f09` | Apache-2.0 | `pip install bernstein`; zero-key `bernstein demo`; signed run receipt; offline verify. |
| Cordum | `v1.3.2` | `cc4f025` | BUSL-1.1 | Code/design review only; no release binary in the checked release, Go/Docker full stack not run. |
| git-ai | `1.7.7` | `801d0e8` | Apache-2.0 | Linux binary; daemon start; `git ai blame` with a standard `refs/notes/ai` note. `git ai stats` failed on this host's Git 2.27. |

Environment: Python 3.12, Node/Claude Code 2.1.218, Linux x86_64. Docker was
unavailable, so Chainloop's control plane and CAS were read, not deployed.

## Executive verdict

1. **Chainloop is the closest on evidence and agent provenance.** Its local
   policy-development loop and local agent trace are the two best patterns to
   borrow. Its control plane is heavy and its local evidence is best-effort; it
   is not an authorization layer for the landing tree.
2. **AGT is the closest on policy/identity surface and distribution.** It has
   the broadest vocabulary and a real Merkle audit chain, but our trial found
   packaging, schema/runtime, and configuration inconsistencies that Change
   Harness must not copy. Its "100% OWASP ASI coverage" badge passed while
   `doctor` reported most components missing — a cautionary tale for a trust
   product.
3. **Skylos is the closest on developer experience and agent hooks.** It proved
   the "pip install, no account, hooks block in a live agent" wedge. Its
   receipt schema, risk classes, and fail-closed `done` gate should be adopted
   as evidence inputs. Its scope is too broad and its receipts are not
   cryptographically authoritative.
4. **Bernstein is the closest on philosophy.** Its deterministic coordination,
   coverage-gap receipts, model-drafts-human-signs rule, zero-key demo, and
   offline verification are a higher standard than our current evidence story.
   It lacks exact-tree/role/root authority, and its receipt envelope is custom.
5. **Cordum is the closest on budgeted contracts and approval workflows.**
   Every unit of work is a contract with policy constraints and remediations;
   signed grants, policy signing, and pointer-based audit are strong ideas.
   BUSL-1.1 makes it design-only for us, and it is pre-action, not merge
   admission.
6. **git-ai is the closest on portable attribution.** Its Git Notes standard
   v3 is a real open-standard play; we should adopt it as observed line-level
   material inside ACA instead of rebuilding attribution.

The synthesis: **Change Harness should keep its exact-tree/role/root core, and
borrow Bernstein's epistemic honesty and deterministic boundary, Chainloop's
local trace and policy loop, Skylos' receipt/hooks, Cordum's contract
vocabulary, and git-ai's attribution standard. It must not become a
code-review, sandbox, agent-firewall, or orchestration product.**

## Chainloop

### What it is

A Go monorepo with a CLI (`app/cli`), control plane (`app/controlplane`),
artifact CAS (`app/artifact-cas`), policy engine (`pkg/policies`), attestation
crafter (`pkg/attestation`), and agent tracing (`app/cli/internal/trace`).
It records what happened from the first prompt to release and enforces policies
over the collected materials.

### Design worth studying

**Policy development loop.** `chainloop policy develop init|lint|eval` creates
a policy YAML plus Rego (or embedded/WASM), lints it, and evaluates it against
a material locally. Our trial:

```bash
chainloop policy develop init --name sbom-licenses
# writes sbom-licenses.yaml + sbom-licenses.rego
chainloop policy develop lint --policy sbom-licenses.yaml
chainloop policy develop eval --policy sbom-licenses.yaml \
  --material sbom.json --kind SBOM_CYCLONEDX_JSON
```

The eval output is structured:

```json
{"result":{"violations":["gpl-lib uses disallowed license GPL-3.0-only"],
           "skip_reasons":[],"skipped":false}}
```

Lesson: a policy author can build and test the gate without a control plane or
a login. Change Harness has a classifier and OPA parity, but no equivalent
`ch policy init/lint/eval` developer loop.

**Policy schema.** The YAML declares `kind` -> material type -> external Rego
or WASM; policy inputs and annotations are passed to evaluation; `extends`
allows composition; built-ins expose `chainloop.*` context; HTTP requests have
an allowlist and timeouts. The engine runs the OPA library in-process. This is
more mature than a hand-rolled expression parser (see AGT) and more constrained
than a general OPA bundle service.

**Agent trace.** `chainloop trace` installs hooks for Claude Code, Cursor,
OpenCode (1.x and 2), Pi, Codex, and Copilot. It records a
`CHAINLOOP_AI_CODING_SESSION` material: transcript, tool calls, token/cost,
model, line attribution, redaction metadata, and a commit trailer
(`Chainloop-Trace-Sessions:`). The provider README is unusually honest about
per-agent limits (transcript shape, subagents, cache accounting, shell edits,
renames). `trace run --local` is the key wedge: it needs no login and writes
session evidence to `.git/chainloop-trace/local-sessions`.

Our real Claude Code session produced an in-toto v1 statement:

```json
{
  "_type": "https://in-toto.io/Statement/v1",
  "subject": [
    {"name": "chainloop.workflow.ai-coding-session", "digest": {"sha256": "..."}},
    {"name": "git.head", "digest": {"sha1": "..."},
     "annotations": {"message": "agent-change\n\nChainloop-Trace-Sessions: ..."}}
  ],
  "predicateType": "chainloop.dev/attestation/v0.2",
  "predicate": {
    "materials": [{
      "name": "chainloop-trace-....json",
      "digest": {"sha256": "..."},
      "annotations": {
        "chainloop.material.type": "CHAINLOOP_AI_CODING_SESSION",
        "chainloop.material.aiagent.name": "claude-code",
        "chainloop.material.aiagent.model": "deepseek-v4-pro",
        "chainloop.material.redacted": "true"
      }
    }]
  }
}
```

**Workflow contracts.** A contract declares required materials and the policy
groups to apply. A PR can change the contract and the change is reviewed; the
CI applies it. This is a good model for making gate policy reviewable in the
same repo.

**Report-only and gate.** Policies can run in advisory mode, and a gate can be
enforced after a rollout. The control plane records violations and bypasses.
This is the right adoption ladder, but it lives in the control plane.

### Local trial observations

- Policy `init/lint/eval` is fast, offline, and legible. Exit code 0 even on
  violations is fine for a dev command, but it means the command is not a gate
  by itself.
- `trace run --local` worked on a multi-step Claude session and stored one
  session statement. A shorter one-step session silently stored nothing because
  the transcript was not yet flushed at session end (`copy session JSONL: no
  such file or directory`); `trace run` printed "recorded no AI coding session".
  A later push with `traceRequired: true` still succeeded in our test. This is
  a real reliability gap for a governance product: missing evidence must not
  look like a clean pass.
- Local-mode statements are not signed. They are useful provenance, not
  authorization. The control plane is where signing/attestation happens.

### Full local deployment (Docker)

The control plane was deployed locally with the repository's
`devel/compose.labs.yml` plus `devel/compose.common.yml`: Dex, Vault, Postgres,
control-plane, artifact CAS, and migrations. Six services are required before
the CLI can do anything useful.

Environment fixes needed on this host:

- `userland-proxy: false` because the Docker installation had no working
  `docker-proxy`; published ports then use iptables.
- `security_opt: ["seccomp:unconfined"]` for Dex/Postgres/Vault/control-plane/
  CAS; the default seccomp profile made Go/Postgres fail with
  `pthread_create failed: Operation not permitted`.
- Vault's host port remapped from `8200` to `18200` because a host service
  already used `127.0.0.1:8200`.

With that, the control-plane flow worked:

```bash
chainloop organization create --name demo
chainloop apply -f docs/examples/contracts/empty/generic.yaml
chainloop workflow create --name demo --project demo --contract generic
chainloop attestation init --workflow demo --project demo --version 0.1.0
chainloop attestation push
```

`attestation push` completed and returned an attestation digest and a
`http://localhost:3000/...` view URL. The frontend is not part of the compose
stack, so the URL was not served; the control plane and CAS did store the
records. The flow demonstrates the platform's core value, but it also shows the
distance from a first-minute experience: six services, an org, a contract, a
workflow, and an API token before the first signed record.

The stored record is a **Sigstore bundle v0.3**, not a bare in-toto statement:

```json
{
  "mediaType": "application/vnd.dev.sigstore.bundle+json;version=0.3",
  "verificationMaterial": {"certificate": {"rawBytes": "..."}},
  "dsseEnvelope": {
    "payloadType": "application/vnd.in-toto+json",
    "payload": "<base64 in-toto statement>",
    "signatures": ["..."]
  }
}
```

The decoded statement has `predicateType: chainloop.dev/attestation/v0.2`,
a workflow subject digest, and predicate fields for `auth`, `buildType`,
`builder`, `casBackend`, `metadata`, `runnerEnvironment`, `runnerType`,
`signingCA`, and policy counts. This is a strong design to align with: DSSE +
Sigstore bundle, keyless certificate, explicit builder/runner/signing CA, and
policy results in the predicate. Change Harness should not invent a different
envelope.

**Policy enforcement was not exercised end to end.** The control-plane config
leaves `policy_providers` commented, and applying a contract that references a
stored policy fails with "policy providers not configured". Local policy
`eval` works; a full policy gate needs a separate policy provider service
(HTTP/OCI) that the compose stack does not include. This is a real gap in the
"local full-stack" story.

### What to borrow

1. **Local-first trace mode** with an explicit "no login, no control plane"
   contract, writing in-toto statements to a repo-local directory.
2. **`ch policy init|lint|eval`** with a small YAML wrapper over OPA/Rego and
   sample materials; make `eval` return a nonzero code in gate mode.
3. **Agent session material** with agent name, model, transcript digest,
   redaction count, tool-call digest, and a commit trailer.
4. **Workflow contract as code**: required evidence/policies in a reviewable
   file, applied to the repo, digest-bound into the decision.
5. **Honest provider capability matrices** and per-agent limitations.
6. **In-toto statement shape** with `git.head` and material annotations.

### What not to copy

- A control plane first-run that needs Postgres, Vault, OIDC, CAS, and an OCI
  registry before the first value.
- Silent best-effort evidence. Change Harness should emit `incomplete` and
  block (or explicitly downgrade to observe) when a required session is
  missing.
- Unsigned local evidence as if it were a permit.

## Microsoft Agent Governance Toolkit (AGT)

### What it is

A multi-language monorepo with a Python meta-package, `agent_os` (policy engine
and framework integrations), `agentmesh` (identity, trust, governance, OPA/
Cedar backends, approvals, Merkle audit), `hypervisor` (execution rings,
sessions, kill switch), `agent_sre` (SLOs, error budgets, chaos), and an `agt`
CLI (`doctor`, `verify`, `lint-policy`, `test`, `integrity`, `red-team`).
The primary integration is `govern(fn, policy=...)`, which wraps any callable.

### Design worth studying

**Policy schema and conflict resolution.** YAML rules with priority, actions
`allow|deny|warn|require_approval|log|rate_limit`, and conflict strategies
`deny_overrides`, `allow_overrides`, `priority_first_match`. The engine supports
YAML, JSON, OPA, and Cedar backends, plus `extends` and an authority resolver
for reputation/delegation. This is a good vocabulary for Change Harness's
policy layer, even if Change Harness keeps OPA as the authority.

**Approval abstraction.** `ApprovalHandler` with `AutoRejectApproval` and
`CallbackApproval`, timeout and on-timeout behavior. Fail-safe auto-reject is
the right default when a human is unavailable. Change Harness's reviewer
quorum can reuse the request/decision shape, but must bind it to reviewer
identity and the exact tree.

**Merkle audit chain.** `AuditLog` / `MerkleAuditChain` hash-chain entries,
support inclusion proofs, and verify integrity offline. The ADR explicitly
states the threat model: the chain alone cannot prove completeness; it must be
anchored externally. This is a useful reference for Change Harness's ledger,
but Change Harness should add signatures and a transparency anchor.

**Agent identity.** Ed25519 DIDs, sponsor/creation signatures, short-lived
credentials, DID document JWKs, and interop specs for SPIFFE/DID/OWASP ASI.
This is the richest identity vocabulary we saw. Change Harness's agent identity
is currently thinner; borrow the DID/JWK/W3C VC shape and the sponsor concept.

**Execution rings and SRE.** Ring-level resource constraints, circuit breakers
per session, kill switch, error budgets, and chaos drills. These are outside
Change Harness's merge-gate scope, but they are good integration points for a
future agent runtime adapter. Do not build them.

### Local trial observations (and defects)

Installing `agent-governance-toolkit==4.1.0` alone gives only the meta-package
and `agt` CLI. `[full]` installs `agent-governance-toolkit-core`, which provides
`agentmesh` and `agent_os`. The deprecation warning on import says
`agentmesh-platform is deprecated`.

A minimal policy and `GovernedCallable` trial worked for allow, deny, and
approval:

```text
ALLOW: read /data/report.txt
DENY: Action denied by policy rule 'deny-shell': Rule deny-shell matched
APPROVAL-REJECT: ... Approval rejected by system:auto-reject ...
APPROVAL-ALLOW: sent to a@b.c
```

But we found four defects that matter for a trust product:

1. `govern()` does not accept `audit_file`, although `GovernanceConfig` defines
   it; `GovernedCallable` constructs `AuditLog()` without the configured file,
   so `audit_file="audit.jsonl"` wrote nothing. Audit persistence is not wired
   through the convenience path.
2. `govern()` builds the action context only from an `action` kwarg or the
   first positional argument. The documented `safe_send(to=..., body=...)`
   style would produce an empty action and hit the default deny. The function
   must accept and forward an `action` kwarg, which is not obvious.
3. `agt lint-policy` rejects `require_approval` as an unknown action even
   though the runtime supports it. Schema/validator/runtime drift.
4. `agt doctor` reported `1/8 packages installed` after a `[full]` install, and
   `agt verify` still claimed "OWASP ASI 2026 Coverage: 10/10 (100%)" in
   components mode. A verification badge that passes while the doctor says
   most components are missing is exactly the overclaiming Change Harness's
   launch gates are designed to prevent.

### What to borrow

1. **Policy vocabulary**: priority, conflict strategy, actions, approval
   handlers, fail-safe auto-reject, rate limits.
2. **`doctor` / `lint-policy` / `test` / `integrity` CLI verbs** and structured
   output; these map directly to Change Harness's `ch doctor` and policy tools.
3. **Merkle audit + offline inclusion proofs**, with an explicit anchoring
   threat model.
4. **Agent DID/Ed25519 + JWK + sponsor/delegation** identity shape.
5. **OWASP ASI mapping** as a public compliance framework (but only claim what
   is actually exercised).

### What not to copy

- A broad multi-package surface with extras that change the importable API.
- Schema, validator, and runtime maintained separately.
- Configuration that is accepted but ignored (`audit_file`).
- Implicit action context with hidden default-deny traps.
- "100% coverage" badges that do not require the components to be present.

## Skylos

### What it is

A Python CLI and static-analysis platform for AI-written code. It combines
multi-language AST analysis, security rules, secrets, dependency hallucination
checks, CI/MCP security, test-tampering detection, dead code, architecture
advisories, a `done` gate, a structured receipt, `risk-review` approval classes,
and agent hooks for Claude Code, Codex, and Cursor.

### Design worth studying

**`done` gate.** `skylos done --base <ref>` compares the merge base with HEAD
and runs a set of checks: tests pass, tests were not deleted/skipped/weakened,
no test special-casing, no new secrets, imports resolve, CI/gate settings were
not weakened, changed lines are covered. It returns a verdict and writes a
receipt under `.skylos/receipts/` with `latest.json` and history. Our trial:

```text
Verdict: FAIL: tests were deleted, skipped or weakened.
FAIL  No tests deleted, skipped or weakened: 1 test change(s) weaken ...
      tests/test_app.py:5  SKY-A111 test_add now skips ...
6 checks passed
Receipt: .skylos/receipts/<base>-<head>.json
```

The receipt is a stable JSON object with `schema: skylos.done-receipt/v1`,
base/head SHAs, verdict, and checks:

```json
{"id":"test_tampering","rule":"SKY-A111","mode":"block","status":"fail",
 "evidence":{"tests_compared":1,"skipped":1,...},
 "findings":[{"rule":"SKY-A111","file":"tests/test_app.py","line":5,
              "message":"test_add now skips or expects failure (skip)"}]}
```

`status` distinguishes `pass`, `fail`, and `incomplete`; incomplete checks never
count as pass. This is the best decision-receipt UX we saw.

**Risk review and approval.** `skylos cicd risk-review` maps findings to veto
classes (`tests_weakened`, `auth_removed`, `dependency_changed`, `ci_weakened`,
`checks_silenced`, `secret_added`, `guardrail_config_changed`,
`migration_changed`, `large_diff`). A change with no class is eligible for an
automated approval; any class requires a human approval of the head commit.
Settings are read from the base, never from the change under review. This is a
strong default-policy design and a good source for Change Harness's default
risk classes.

**Agent hooks.** `skylos agent install-hooks` writes Claude/Codex/Cursor hook
configs. The hooks cover `session-start`, `pre-read` (secret files),
`pre-bash` (hallucinated packages, secret-printing commands, bypass flags),
`pre-edit`/`post-edit` (analysis), and `stop` (done gate). The hook commands
degrade to a no-op if Skylos is not on the machine, and `skylos doctor` verifies
the hook answers. In a live Claude Code session, a request to read
`.env.production` was blocked; Claude reported the block and refused to bypass
it. The hook log recorded `pre-read` `outcome=block` with two findings. This is
the strongest end-to-end developer experience in the three.

**No-account, local-first UX.** `pip install skylos`, `skylos . -a`, `skylos
doctor`, `skylos done`; no account, no Docker, no API key. The CLI prints
actionable next steps and writes a receipt that can be attached to a PR. The
scope is huge, but the first touch is small.

### Local trial observations

- Full scan of a tiny repo found unused code, a hallucinated dependency, a
  hardcoded credential, and missing policy files, with rule IDs and locations.
  It did **not** flag a string-built SQL query in an unused function; the
  reachability filter skipped it. A useful reminder that static findings are
  heuristic and must carry confidence labels.
- `skylos done` failed closed on a skipped test and produced a readable receipt.
- `skylos agent install-hooks` worked; the live Claude session honored the
  secret-read block.
- `skylos doctor` is excellent: it reports Python, version, Go/Rust engines,
  optional LLM/Dart support, ripgrep, config, CI workflow, community rules, and
  agent hooks, with copy-paste fixes.

### What to borrow

1. **Structured decision receipt** with `id`, `rule`, `mode`, `status`,
   `evidence`, `findings`, plus base/head, verdict, and history. Adopt the shape
   and make it signed.
2. **Risk-class taxonomy and default gate policy**; map each class to a required
   reviewer/approval and a user-facing explanation.
3. **Agent hooks** as evidence producers: session start, pre-read, pre-bash,
   pre/post-edit, stop. Change Harness does not need to duplicate every check;
   it should capture the session and consume Skylos-style findings.
4. **`doctor` self-tests**, including "the hook still answers" checks.
5. **Exit-code contract**: 0 pass, 1 block, 2 could not run; incomplete never
   passes.
6. **Local-first, no-account path**; no Docker or control plane for the first
   value.

### What not to copy

- The enormous analyzer scope (dead code, architecture, SBOM, graph, LLM, agent
  center, cloud). Change Harness should integrate analyzers, not become one.
- Heuristic security findings without confidence/provenance labels.
- Unsigned local receipts as final authority. A receipt is evidence; a permit
  is authorization.

## Wave 2: Bernstein, Cordum, git-ai

### Bernstein

**What it is.** A Python 3.12 governance layer for AI agents: a deterministic
scheduler, policy-as-code, 55 CLI agent adapters, per-task git worktrees, signed
run receipts, lineage, hardware-key evidence, and an offline verifier. Beta,
solo-maintained, 1.2k stars, Apache-2.0. It is the closest **philosophical**
competitor, not just a feature competitor.

**Design worth studying.**

- **Deterministic coordination.** No model sits in the scheduling loop; the
  task graph is plain Python. Models execute leaf tasks; the scheduler is
  reproducible. ADR-011 adds a third category: a model may **draft** an artefact
  that a human must sign, but it may never decide what runs next.
- **Governed vs observed.** ADR-012 makes the boundary directional: "governed"
  applies only to work the scheduler executed; "observed" applies to activity
  reported to it. The two are never rendered at the same confidence.
- **Coverage-gap receipts.** ADR-017 requires a receipt to state its own
  coverage gap in machine-readable form, so an offline verifier distinguishes
  "nothing happened here" from "we were not watching here".
- **Agents as principals.** ADR-014 projects an agent registry from the audit
  chain; grants re-decide at dispatch against current chain state; external
  directories sit behind a thin bridge and every resolution is recorded.
- **Result receipt.** A DSSE-signed bundle seals the patch, every gate's
  command/exit/log, task, sandbox selection, adapter/model, chain anchor, and
  manifest digest. Verification is fully offline and distinguishes pinned-key
  provenance from TOFU; `manifest` and `chain` checks are separately reported as
  `checked` or `not asked`.
- **Local-first wedge.** `bernstein demo` is a zero-key run that prints a run
  ID and project path; a key can be generated with `openssl` and the receipt
  verified offline. The README leads with a real demo GIF and its own proof.

**Local trial.** `uv pip install bernstein==4.0.4`; `bernstein demo` completed
and wrote `.sdd/runs/<id>/run-receipt.json` (the mock agents fixed 0/4 bugs in
this environment, but the run and receipt were real). Generating an Ed25519 key
and running:

```bash
bernstein verify run <run_id> --signing-key-path demo.key
bernstein verify receipt .sdd/runs/<run_id>/run-receipt.json --public-key demo.pub
```

both exited 0; the receipt uses `receipt_type:
https://bernstein.run/attestations/run-receipt/v1`, EdDSA, an embedded JWK,
subject digest, journal head, and lineage spine. It is custom-signed JSON, not
DSSE/Sigstore.

**Borrow.** Zero-key demo, offline verify UX, deterministic coordination
boundary, model-drafts-human-signs, coverage-gap statement, agents-as-principals
projected from the ledger, worktree isolation, hardware-key evidence. The
coverage-gap idea is a direct upgrade to Change Harness decision receipts and
ACA.

**Do not borrow.** Custom receipt envelope instead of DSSE/Sigstore; the broad
orchestration/agent-runner scope; a single-maintainer beta surface as a trust
dependency.

### Cordum

**What it is.** A source-available (BUSL-1.1) agent control plane: API gateway,
safety kernel, scheduler, workflow engine, workers, Redis/NATS, dashboard, and
Claude/Codex edge hooks. Its tagline is "Know what your AI agents are doing,
before they do it." It is pre-action governance, not merge admission.

**Design worth studying.**

- **Every unit of work is a contract.** CAP v2 `JobRequest` carries budgets
  (input/output/total tokens, deadline), tenant/principal labels, risk tags, and
  capability metadata; the Safety Kernel returns policy constraints (runtime,
  retries, artifact bytes, concurrency, sandbox profile, toolchain, diff limits)
  and optional remediations.
- **Approval gate workflow.** The quickstart exercises a real approval workflow;
  the dashboard shows jobs, policies, approvals, and audit.
- **Signed policy and execution grants.** `core/policysign` (boot, keys, strict
  mode) and `core/execgrant` (grant, trust, verify) are explicit; the audit
  chain is HMAC-chained with verification and export.
- **Pointer-first state.** The bus carries pointers; context/results/artifacts
  live in Redis and are dereferenced for audit. This keeps the wire protocol
  small and the evidence addressable.
- **Edge.** `cordumctl edge claude` launches a governed Claude Code session with
  generated hook settings, local policy evaluation, and a doctor/simulate/explain
  path. This is the developer wedge.

**Local trial.** Not run: the checked release had no Linux binary, Go was not
installed, and the full stack is eight services. The design and code were read
instead. The BUSL-1.1 license is a hard blocker for copying code into an
Apache-2.0 product; only interface/design ideas may be reused.

**Borrow.** The **change contract** vocabulary (budgets, constraints,
remediations), signed policy/grant modes, approval state machine, chain/export
UX, pointer-based evidence, and edge hook path. Do not copy code.

**Do not borrow.** The heavy multi-service control plane as a first-run, the
BUSL license, or pre-action scope creep into Change Harness's merge authority.

### git-ai

**What it is.** A Rust Git extension and open standard for AI-code attribution.
It attaches authorship logs to commits under `refs/notes/ai`: file path, line
ranges, session/trace keys, human attribution, agent/model, and prompt metadata.
Sessions are stored outside Git, scanned/redacted, and linked from the note.
3k stars, Apache-2.0.

**Design worth studying.**

- **Git-native, no workflow change.** No git hooks and no wrapping of the Git
  binary; attribution is attached at commit time and survives normal Git use.
- **Open standard v3.0.0.** The spec defines the note format, session/trace key
  derivation, legacy compatibility, metadata, and required fields. This is a
  real standard play, not just a tool.
- **Line-level attribution.** `git ai blame` is a drop-in `git blame` that shows
  agent/model per line; `git ai stats` reports AI/human additions, acceptance,
  and tool/model breakdown.
- **Privacy.** Prompt transcripts live outside the repository, are redacted, and
  are linked by digest/pointer; the repo stays lean.
- **Agent coverage.** Claude Code, Codex, Cursor, Copilot, OpenCode, Pi,
  Windsurf, Droid, Amp, Gemini, Continue, Junie, Rovo Dev, Firebender, with a
  documented add-an-agent path.

**Local trial.** Downloaded `git-ai-linux-x64` v1.7.7; started the daemon with
`git-ai bg start`; `git ai blame` worked on a temp repo after writing a standard
`refs/notes/ai` note manually. It displayed the agent name per line. `git ai
stats` failed on this host's Git 2.27 (`git diff` exit 129, likely an
unsupported flag); the environment is older than the project's supported Git.
No hooks or workflow changes were needed.

**Borrow.** **Adopt the Git AI standard v3 as the line-level attribution payload
inside ACA**, and use `refs/notes/ai` as the portable transport. Copy the
session/prompt metadata shape and redaction stance; use `git ai blame/stats` as
an evidence adapter. This avoids rebuilding line attribution and gives ecosystem
compatibility.

**Do not borrow.** Attribution as authorization; the daemon/agent dependency as
a trust root; the entire Rust implementation if an adapter can consume the note.

## Cross-cutting comparison

| Capability | Chainloop | AGT | Skylos | Bernstein | Cordum | git-ai | Change Harness |
|---|---|---|---|---|---|---|---|
| Local-first, no account | Partial (trace/policy) | Partial (SDK) | **Yes** | **Yes** (`demo`) | No (full stack/edge) | **Yes** | No (`ch demo` missing) |
| Agent session capture | **Best** (6 agents) | Partial (tool calls) | Hooks + findings | Adapters + journals | Edge hooks | Line attribution | None |
| Deterministic coordination | No | No | No | **Best** (no LLM in loop) | Scheduler | n/a | Deterministic verifier; no agent loop |
| Policy dev loop | **Best** (`init/lint/eval`) | Good (`lint-policy`/`test`) | Config only | Policy-as-code + doctor | `simulate`/`explain` | n/a | Shadow OPA |
| Structured receipt | Attestation | Audit entries | **Best** (`done` receipt) | Signed run receipt | Audit chain | Git Notes | Partial |
| Coverage-gap honesty | No | No | No | **Best** (ADR-017) | Partial | No | Not designed |
| Line-level attribution | Partial | No | Partial | Lineage | No | **Best** (standard v3) | None |
| Exact-tree authorization | No | No | No (head commit) | No | No | No | **Core design** |
| Role separation / root | No | Partial (identity) | No | No | No | No | **Core design** |
| Signed evidence | Sigstore bundle | Merkle chain | No | EdDSA receipt | HMAC/grants | No (notes) | in-toto/DSSE design |
| Merge queue binding | No | No | `merge_group` check | Merge gates | No | No | Missing |
| Developer UX | Good CLI, heavy setup | Broad but rough | **Best** | **Best** (demo/verify) | Heavy | Excellent | Enterprise-first |
| Scope discipline | Medium | **Poor** | **Poor** | Medium | **Poor** | **Best** | Medium |

The white space is unchanged: **exact-tree, signed, role-separated admission
with a replayable ledger and a human root.** None of the six does it. Bernstein
is the closest on philosophy (coverage honesty, deterministic coordination,
model-drafts-human-signs); git-ai is the closest on portable attribution; Cordum
is the closest on budgeted contracts and approval workflows. The borrow list is
about making the core usable and trusted, not about adding more checks.

## Design changes for Change Harness

### P0 — make the core usable before launch

1. **`ch demo` (Tier 0).** Zero credentials, zero control plane. Show:
   - a PR that edits its own CI workflow to fake a green check;
   - the native ruleset path would allow it;
   - `ch` recomputes evidence from the trusted main path and blocks;
   - a rebase invalidates the permit;
   - replaying a consumed permit is rejected.
   Reuse production modules; the demo must not be a toy implementation. Target
   under 60 seconds, one command, a GIF in the README.
2. **`ch onboard --tier shadow` (Tier 2).** No GitHub App, no root, no OIDC.
   Run on a real PR and emit a risk report plus "what would be blocked if
   enforced." This is the bridge from demo to design partner.
3. **Local evidence mode.** A `ch trace init --local` equivalent that writes an
   in-toto statement and a Skylos-style receipt to `.git/change-harness/`, with
   no login. Mark it clearly as **observation, not authorization**. Signing
   requires a key/root and upgrades to enforce mode.
4. **`ch doctor` and `ch policy init|lint|eval|test`.** Adopt the AGT/Skylos
   doctor verbs and Chainloop's policy dev loop. `doctor` should self-test the
   CLI, hook, verifier, and policy engine; `policy eval` should return nonzero
   in gate mode.
5. **Agent hooks installer** (`ch hooks install --claude|--codex|--cursor`)
   that records session identity/provenance and, optionally, blocks edits to
   C0 paths in enforce mode. Do not duplicate Skylos's secret/package scanner;
   consume its findings or call it as an optional adapter.

### P1 — make it trustworthy and interoperable

6. **Agent Change Attestation (ACA) predicate.** Publish an in-toto v1
   predicate with:
   - subjects: base tree, result tree, diff digest, changed paths;
   - predicate: agent identity (DID/OIDC), model/provider, session ID,
     transcript digest, prompt/tool-trace digest, redaction metadata, test
     evidence (JUnit/CTRF), reviewer attestations, policy digest, permit,
     landed tree, timestamps;
   - a JSON schema, test vectors, and a conformance suite.
   Map it to CycloneDX AIBOM and SPDX 3 AI profile. Submit to in-toto/SLSA/
   OpenSSF. This is the highest-leverage standards move.
7. **Signed decision receipt.** Adopt the Skylos receipt shape, add `identity`,
   `policy_digest`, `evidence_digests`, `permit_id`, `landed_tree`, and a DSSE
   signature. `incomplete` must never allow. Verify offline with `ch verify`.
8. **Merge queue exact-tree binding.** Bind the permit to the GitHub
   `merge_group` candidate tree and to the final landing tree; auto-revert on
   mismatch. This is the hardest technical moat and the clearest answer to
   "approved commit != landed tree."
9. **Evidence ingestion adapters.** Chainloop trace (and later git-ai /
   agentdiff), Skylos `done` receipt/risk-review, PR-Agent/OpenQodex review
   output, OPA decisions, cosign/SLSA/SBOM. Each adapter declares its trust
   level and evidence digest; Change Harness never treats a third-party
   self-report as authority.
10. **Policy authority and parity.** Keep a simple YAML default policy for the
    first run; make OPA/CEL the authority for enforce mode; sign policy
    bundles; bind the policy digest into the permit. Generate the policy schema
    and validator from one source and test runtime parity (the AGT defects are
    the cautionary example).

### P2 — scale and moat

11. **Identity**: SPIFFE/SPIRE + OIDC workload identity, DID/Ed25519, sponsor/
    delegation, short-lived credentials, agent seat registry. Borrow AGT's
    identity vocabulary and Chainloop's commit/session binding.
12. **Transparency**: sign ledger events, add Rekor inclusion proofs, offline
    trusted root, retention/restore drills. Borrow AGT's Merkle chain and its
    anchoring threat model.
13. **Launch evidence**: public launch-gates dashboard, external security
    review, adversarial benchmark with baselines (GitHub rulesets + merge queue,
    cosign, Skylos, Chainloop), formal model of permit/ledger/queue.
14. **Distribution**: Homebrew/winget/Scoop/Docker/npx/uvx; native packages are
    already built; make the first command work without Python 3.12.

## Product and scope discipline

- **Do not build another AI code reviewer.** Alibaba OCR, PR-Agent, OpenQodex,
  CodeRabbit, Greptile, and Skylos already cover review and AI-code checks.
  Consume them as evidence.
- **Do not build another agent firewall/sandbox.** AGT, Cordum, AgentSafe,
  Clawvisor, Daytona, OpenSandbox, and the coding agents themselves cover
  pre-action control. Change Harness should be the merge-time authorization
  layer and integrate the rest.
- **Do not support GitHub + GitLab + Gerrit + managed + R0–R3 on day one.**
  Launch GitHub + R0/R1 + exact-tree + C0; label the rest as roadmap. The
  current README's "day one" scope is a launch killer.
- **Do not let local evidence look like authorization.** Two clearly named
  modes: `observe` (local, unsigned, incomplete allowed but never called pass)
  and `enforce` (signed, exact-tree, root-backed).
- **Do not claim coverage that the doctor does not prove.** The AGT badge is a
  warning; Change Harness's launch gates should be public and green.

## Recommended next three experiments

1. **Build `ch demo` around the existing verifier** and measure time-to-deny
   with five external developers. Success: under 2 minutes, no credentials.
2. **Prototype `ch trace init --local` + ACA statement** for Claude Code and
   Codex; bind the commit and tree; write a signed receipt with an ephemeral
   key. Success: replayable after a rebase; missing session => `incomplete`.
3. **Prototype `ch policy init/lint/eval`** with a default policy (test
   tampering, workflow tampering, C0 path change, missing evidence) and an OPA
   parity test. Success: a policy author can block a forged check without a
   control plane.

## Limits

- Chainloop's control plane was deployed, but its policy provider was not
  configured and its frontend was not part of the stack; the policy gate is
  therefore from code/docs plus local `policy eval`, not a live control-plane
  enforcement run.
- The Claude Code sessions used this environment's model/provider; agent trace
  behavior can differ by version and provider.
- Skylos and AGT local trials were minimal; they are evidence of UX and
  implementation quality, not a full security review.
- This report does not approve any dependency or integration. License, pin,
  CVE, and maintenance review remain required before adoption.
