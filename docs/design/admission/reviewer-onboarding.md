# Reviewer Onboarding: guided BYO reviewer integration

Status: target design with first slices implemented (2026-12-10). The current
implementation provides the reviewer primitives, plan-based
`ch reviewer setup --plan`, `ch reviewer status --check`, the local reviewer
state file, fixture adapters in `ch reviewer test` that check findings,
binding, and a DSSE signature, setup-page reviewer cards backed by the same
status, root-handoff commands in status, an HTTP/JSON fixture adapter for
reviewers that return findings plus a signed attestation, and
human/import-attestation validation for existing signed results. The local
console can generate a per-seat reviewer key pair for local/self-hosted runner
adapters while keeping the private half only in the local SecretStore; the
browser receives only `public_key`, `key_id`, and `status`. Provider/agent
selection is a user-selectable adapter list (with optional presets/templates,
not hardcoded vendor requirements). The interactive setup and live canary are
still target.

Scope: make it easy for an adopter to bring an existing reviewer (an agent, a
hosted API, a human, or an already signing producer) into the seat registry
required by the selected risk profile (R1 one, R2 two distinct, R3
owner + independent/security, C0 two C0-scoped plus root) without giving Change
Harness custody of the reviewer runtime, private
keys, model credentials, or provider account. Change Harness supplies the
contract, enrollment, test, evidence, and fail-closed verification. It does not
supply or host the reviewer.

## 1. Problem

The reviewer trust model and low-level tools exist:

- `ch reviewer add` imports a public key, validates it, writes
  `root/seat-roster.json`, and copies only the public key to
  `root/reviewer-pubkeys/<agent>.pub`.
- `ch reviewer status` checks the configured seats, principals, key ids, and
  independence dimensions, and can request an unsigned registry candidate.
- `scripts/root_registry.py` and the offline root ceremony produce and sign the
  seat registry.
- `templates/hosts/reviewers/github-reviewer.yml` and
  `templates/hosts/reviewers/gitlab-reviewer.yml` show how a user-owned runner
  calls a reviewer command and signs an attestation with `scripts/agent_attest.py`.
- Admission and verdict code already consumes attestations, enforces quorum,
  TTL, and exact base/head/tree binding.

What is missing is the **adopter experience**. A new user still has to:

1. understand the difference between a reviewer, a seat, a principal, a public
   key, a registry, an attestation, and a runner;
2. obtain a reviewer public key and convince the reviewer owner to generate it;
3. write a CI workflow and a reviewer command without putting secrets in the
   repository;
4. discover that the command output must be structured and signed;
5. find the root signing command and know when it is safe to run it;
6. determine whether the seat is actually usable, rather than only registered.

That is too much protocol knowledge for a product whose purpose is to make
reviewer evidence usable. The missing layer is not another reviewer; it is a
guided integration path.

## 2. Goals and non-goals

### Goals

- A new adopter can enroll the seats required by the selected risk profile
  (independence claimed; verified only where evidence supports it) without editing
  YAML or reading the attestation schema.
- The reviewer owner can keep the private key, model credential, runner, and
  provider account; the adopter receives only a public key and a status. For a
  local/self-hosted runner, the local console may generate and manage that
  private key in the local SecretStore instead of asking the user to paste or
  upload a `.pub` key; for a remote runner/vendor-managed provider, the remote
  side generates its own key and returns only the public key via an invite/join
  flow.
- The tool makes the mechanical steps explicit and testable:
  seat plan, identity handoff, runtime adapter, fixture test, root signing,
  live canary.
- Every failure is actionable: the user sees what is missing and the exact
  command or owner action that fixes it.
- The tool never claims a seat is ready merely because a key exists. Readiness
  means a signed registry plus a successful canary attestation.
- The design supports HTTP APIs, local commands, humans, and already signing
  producers through the same seat contract.
- WorkBuddy Enterprise Managed Agents (OpenAPI + ACP) is a reference HTTP
  recipe, not a core dependency.

### Non-goals

- Hosting or operating a reviewer pool.
- Storing reviewer private keys in the repository, hosted service, or a shared
  store, or storing provider tokens/model credentials. The local console may
  keep a locally generated runner private key only in the local SecretStore
  (restrictive permissions, outside the checkout); it is never written to the
  repository, browser, response, or log.
- Provisioning reviewer accounts, API keys, WeChat/SSO sessions, or vendor
  Agents.
- Automating a browser or a personal WeChat login as reviewer authority.
- Guaranteeing reviewer quality, model availability, or review latency.
- Making the adopter’s repository the reviewer signer by default.
- Replacing the root ceremony or allowing the wizard to root-sign a registry.
- Redefining admission independence or the reviewer-only trust model.

The product statement is:

> Change Harness does not provide a reviewer. It provides a guided, verifiable
> way to bring your own reviewer into a registered seat, and it fails closed
> until that reviewer can produce a valid attestation for the exact change.

### Support levels

| Level | Meaning | Commitment |
|---|---|---|
| L0 | Seat/attestation contract and verifier | already implemented |
| L1 | Guided BYO onboarding, fixture test, root handoff | v0.1 target |
| L2 | Vendor/transport adapter pack (for example HTTP/WorkBuddy) | optional, outside the core gate |
| L3 | Hosted/managed reviewer pool | explicitly not offered |

The product promises L1. L2 is useful convenience but remains reviewer-owned
and cannot weaken the root/registry boundary. L3 would make Change Harness a
reviewer provider and is out of scope.

## 3. Actor model

| Actor | Owns | Does not own |
|---|---|---|
| Adopter / repo owner | repo config, seat plan, public keys, registry review | reviewer private key, reviewer model credentials |
| Reviewer owner | reviewer runtime, model/provider account, runner, private key | root key, admission policy, merge authority |
| Root holder | per-deployment root, registry signature, freeze/revocation | reviewer runtime or per-PR approval |
| Change Harness | seat contract, enrollment, test, evidence/quorum, status | reviewer execution, reviewer hosting, reviewer quality |
| Reviewer seat | one signed attestation per exact change | merge, another seat, root authority |

The adopter may also be the reviewer owner for one seat, but the flow must make
that explicit and must not collapse the private key into the adopter’s repo
workspace.

## 4. Current baseline and gaps

| Capability | Current | Target |
|---|---|---|
| Seat roster and public-key import | `ch reviewer add` | wizard and noninteractive API |
| Three-seat readiness | `ch reviewer status` | status with state machine and per-seat remediation |
| Key generation | `--generate-key` on the reviewer host (cosign); local console per-seat keygen uses OpenSSL and the local SecretStore (no cosign required) | same, plus wizard handoff for remote owners |
| Unsigned registry | `ch reviewer status --write-registry` | same, with digest and root handoff |
| Root signature | manual offline ceremony | unchanged; no tool signing |
| Runner template | GitHub/GitLab templates | generated from an adapter recipe with minimal placeholders |
| Reviewer execution | user-supplied command | four adapter contracts: HTTP, command, human, import |
| Seat plan | plan-based `ch reviewer setup --plan` validates and emits handoff; setup UI shows the configured seat cards | interactive setup flow |
| Fixture test | command, HTTP/JSON, human, and import-attestation paths write local state and verify findings/binding/signature | richer diagnostics and live canary |
| Live canary | manual pilot | `ch reviewer test --live` after registry signing |
| UI | Step 2 reviewer cards with per-seat public-key state, preview/confirm plan write, and per-seat “生成本机 reviewer 密钥” local keygen for local runners | richer recheck/actions and interactive mutations |
| Vendor integrations | none | adapter packs, starting with a WorkBuddy HTTP recipe |

The existing operations runbook
[reviewer-runner](../../operations/r1/reviewer-runner.md) remains the detailed
manual path. This design makes that path the fallback rather than the default
user experience.

## 5. Target user journey

The user sees five steps, whether through `ch reviewer setup` or the local UI.
The CLI and UI use the same state and the same generated artifacts.

```text
1. Seat plan
   How many seats, which target risk, and who is the reviewer owner?

2. Identity handoff
   Each owner generates or imports one public key; only the .pub is imported.
   The adopter never enters a private key, password, or provider token in the
   tool.

3. Runtime adapter
   Choose how the reviewer runs: HTTP API, local command, human, or pre-signed.
   The tool writes a runner command/workflow and an .env.example with names
   only.

4. Fixture test
   Run the reviewer against a deterministic test change.
   Validate output shape, signature, seat/principal, key id, and binding.
   Test artifacts are explicitly not admission evidence.

5. Root + live canary
   Root reviews and signs the registry. Then run a live canary on the target
   repository. Only a signed registry plus a passing canary is "ready".
```

### 5.1 Seat plan

The wizard asks only:

- target risk profile (R1/R2/R3/C0); three seats is one R3 pilot shape, not a
  universal requirement;
- the configured seat names (R1 defaults to one; R2 two distinct; R3
  owner + independent/security; C0 two C0-scoped plus per-change root);
- reviewer owner for each seat;
- whether any seat is advisory-only.

It then creates a plan with no authority:

```json
{
  "schema": "change-harness/reviewer-plan/v0.1",
  "seats": [
    {
      "seat": "primary_reviewer",
      "owner": "team-a",
      "execution": "command",
      "signing": "runtime",
      "status": "planned"
    }
  ]
}
```

The plan is not a registry. It is safe to commit if the deployment wants a
reviewable declaration; it contains no keys or secrets.

### 5.2 Identity handoff

For a reviewer-owned key, the tool prints a handoff block for the reviewer
owner:

```bash
# Run on the reviewer owner's machine, never in the adopter workspace.
read -rsp 'cosign password: ' COSIGN_PASSWORD
export COSIGN_PASSWORD
ch reviewer add --root /secure/handoff/<deployment> \
  --agent adversarial-workbuddy \
  --seat adversarial_reviewer \
  --principal agent:workbuddy \
  --vendor workbuddy \
  --model-family <model-family> \
  --framework workbuddy-managed-agents \
  --context workbuddy-prod \
  --generate-key /secure/reviewer-keys/workbuddy
# Return only workbuddy.pub to the adopter.
```

The adopter imports it:

```bash
ch reviewer add --root . \
  --agent adversarial-workbuddy \
  --seat adversarial_reviewer \
  --principal agent:workbuddy \
  --vendor workbuddy \
  --model-family <model-family> \
  --framework workbuddy-managed-agents \
  --context workbuddy-prod \
  --public-key ./handoff/workbuddy.pub
```

For an already existing producer, the adopter may instead import a public key
and an adapter that returns a pre-signed attestation. The signing mode must be
declared:

- **runtime** (preferred): the reviewer runner holds the key and signs.
- **external signer**: KMS/HSM/signing service returns the DSSE envelope.
- **tool-held**: explicit, single-seat, risk-labeled; not a default and not a
  production boundary.

The wizard must refuse to generate a private key inside the adopter checkout.
The UI distinguishes three adapter classes through a provider/adapter picker
(optional presets/templates only, not fixed defaults):

1. **Local/self-hosted agent framework** (for example OpenClaw, Hermes, Kilo
   CLI): the user selects/detects the agent command; model and API key are
   configured inside that agent, and Change Harness does not ask for a model
   endpoint or key. The local console backend may generate the key pair with
   its internal OpenSSL helper and store the private half only in the local
   SecretStore outside the checkout; only the public key is returned to the
   form.
2. **Vendor-managed agent API** (for example Kilo Cloud, WorkBuddy Managed
   Agent): the user authorizes/selects the provider and supplies
   agent/workspace/enterprise identifiers plus a credential only through local
   secure input/keyring; the model is vendor-managed and is not a required user
   field. If the runner is local, the local backend generates/signs the reviewer
   key; if provider/runner is remote, use the invite/join flow and only the
   public key returns.
3. **Optional raw-model API**: base URL + model + key; this is a stateless model
   reviewer rather than an agent framework and is explicitly labeled
   lower-assurance/optional, not the default.

Metadata such as vendor/model_family/framework/context/signing is derived from
the provider preset or folded into advanced settings rather than forced on
users. The local console never asks for or returns private key material. A seat
that already has a public key requires an explicit replace/rotation confirmation
before keygen will overwrite anything.

### 5.2.1 Minimal GitHub Actions deployment contract

The backend reviewer provider contract (`change_harness.hosts.reviewer_providers`)
keeps provider identity separate from runner placement:

- `local-agent` (and local CLI templates such as `local-agent-kilo-cli`,
  `local-agent-openclaw`, `local-agent-hermes`) remains `runner_location=local`;
  an explicit `github-actions` location is rejected for local-agent providers.
- Cloud/HTTP and cloud-CLI providers default to
  `runner_location=github-actions`; `local` remains an explicit override where
  allowed. `kilo-cloud` is the HTTP Kilo Cloud provider; `workbuddy-code-cli` is
  the personal WorkBuddy Code CLI (headless command) adapter.
- `workbuddy-code-cli` is personal: it requires only the WorkBuddy personal API
  key (`ck_...`, stored locally, never in the plan) and accepts no Enterprise
  ID, Agent ID, Session ID, or workspace fields. Its provider preset declares
  the non-secret GitHub environment variable
  `CODEBUDDY_INTERNET_ENVIRONMENT=internal`.
- `workbuddy-managed-agent` remains an optional separate Managed Agent adapter.
  Its required provider fields (`enterprise_id`, `agent_id`, `session_id`, with
  optional `workspace_id`) are enforced only for that provider; other providers,
  including the WorkBuddy personal CLI, reject those fields.

Per-seat reviewer plans may carry `provider`, `runner_location`, and the
provider-specific fields (flat or under `provider_config`); when a provider is
present and metadata is omitted, the backend derives non-secret owner/agent/
principal/vendor/model_family/framework/context/execution/signing defaults from
the provider preset. A legacy plan without provider fields is unchanged. Plan
files, responses, logs, and errors stay secret-free; values matching `ck_`/`sk_`
or secret field names are rejected.

Environment sync uses the same contract for GitHub Actions seats:

| GitHub environment secret/variable | Source / runtime contract |
|---|---|
| `CHANGE_HARNESS_KILO_API_KEY` | Local SecretStore ref `change-harness/provider/kilo-api-key`; workflow maps it to runtime `KILO_API_KEY`. |
| `CHANGE_HARNESS_WORKBUDDY_API_KEY` | Local SecretStore ref `change-harness/provider/workbuddy-api-key` (WorkBuddy personal `ck_...`); workflow maps it to runtime `CODEBUDDY_API_KEY`. |
| `CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY` | Local reviewer key ref `reviewer/<repo_id>/<seat>/private-key` for each `github-actions` seat; `<SEAT>` is uppercased with non-alphanumerics mapped to `_`. |
| `CODEBUDDY_INTERNET_ENVIRONMENT=internal` | Non-secret GitHub environment variable emitted for `workbuddy-code-cli` GitHub Actions seats. |

The existing ten admission secrets remain the legacy base mapping; provider and
reviewer secrets are added only when the reviewer plan declares matching
providers or `github-actions` seats. Missing provider credentials or reviewer
keys are explicit blockers with no fake values; preview/confirm/idempotency and
existing ten-secret behavior are preserved.

### 5.3 Runtime adapter

The user chooses one execution shape. The adapter is a contract; the reviewer
implementation stays outside the core.

| Adapter | Input | Output | Signing |
|---|---|---|---|
| `http-json` | POST JSON to a configured URL | JSON findings | runner key or external signer |
| `command` | JSON on stdin/env; run in reviewer runner | `reviewer-output/findings.json` | runner key or external signer |
| `human` | local prompt/checklist | structured findings | human's own key |
| `import-attestation` | existing signed attestation | DSSE envelope | existing signer |

All adapters must return the same normalized result:

```json
{
  "schema": "change-harness/reviewer-result/v0.1",
  "verdict": "APPROVE",
  "repo": "ralf003/PPTForge",
  "base_sha": "40-hex",
  "head_sha": "40-hex",
  "tree_sha": "40-hex",
  "findings": [
    {
      "code": "WB-001",
      "severity": "critical",
      "target": "src/file.py:42",
      "message": "fact",
      "fix": "actionable fix"
    }
  ]
}
```

Validation rules:

- exact `repo`, `base_sha`, `head_sha`, and `tree_sha` binding;
- `verdict` is `APPROVE` or `REJECT`; anything else is invalid;
- output size is bounded; findings count is bounded;
- no private-key material or provider token in output;
- timeout is enforced; timeout always fails closed;
- a nonzero exit, malformed JSON, or missing signature is failure;
- the adapter is not allowed to write repository contents or merge.

The generated runner is user-owned. Change Harness never executes the adapter
inside the root or verdict authority process.

### 5.4 Fixture test

`ch reviewer test` is the main convenience feature. It runs the adapter against
a deterministic test change and checks the whole chain:

```bash
ch reviewer test --root . --seat adversarial_reviewer
```

Checks:

1. the seat exists in the roster and has a readable public key;
2. the adapter returns valid JSON within the timeout;
3. the normalized result binds the fixture repo/base/head/tree;
4. the verdict is valid;
5. the attestation signature verifies against the registered public key;
6. the key id and principal match the registry candidate;
7. the attestation expires within policy;
8. duplicate seat/principal/key and independence rules still pass;
9. no private key or provider token appears in output or logs.

The test is **not** admission evidence. It must carry a `test-only` marker and
must never be uploaded as a reviewer attestation for a real PR. It exists to
prove the wiring, not to grant authority.

A test failure returns a stable code and an owner-specific action:

```text
REV-KEY-MISSING      ask the reviewer owner to import or generate a public key
REV-KEY-MISMATCH     the private key does not match the imported .pub
REV-RUNNER-MISSING   generate/copy the runner workflow and set its variables
REV-COMMAND-FAILED   show the last bounded stderr and the adapter contract
REV-TIMEOUT          increase only within the policy; check provider health
REV-OUTPUT-INVALID   show the schema path and the rejected field
REV-BINDING-MISMATCH the reviewer did not review the requested change
REV-ATTESTATION-BAD  the signature/key id/principal does not match the seat
REV-INDEPENDENCE     two seats share a non-waived dimension
REV-ADVISORY         the reviewer cannot sign; it cannot enter quorum
```

### 5.5 Root signature and live canary

After all configured fixture tests pass:

```bash
ch reviewer status --root . --write-registry
# inspect candidate and digest
# root holder signs offline:
ch root sign-registry --store file --path /secure/offline/root.enc \
  --registry root/seat-registry.json --out root/seat-registry.signed.json
mv root/seat-registry.signed.json root/seat-registry.json
```

When the root is a cosign key, use `scripts/root_sign_registry.py` with that
cosign key instead; `ch root sign-registry` is for the local encrypted root
envelope. The tool prints the candidate digest and the exact command for the
selected root custody mode; it does not sign. After the signed registry is
present:

```bash
ch reviewer test --root . --live --seat adversarial_reviewer
```

The live canary uses a dedicated canary PR or fixture repository and records the
same checks as the fixture test plus the real registry, trust policy, and
admission inputs. Only then does the seat show `ready`.

## 6. State model

Each seat has one state. The overall deployment is ready only when the policy's
required seats are `ready`.

```text
planned
  -> identity_pending       no public key / reviewer owner handoff not done
  -> registered             public key + roster entry valid
  -> adapter_pending        runner/command/workflow not generated or configured
  -> test_pending           adapter exists, fixture test not run
  -> test_failed            actionable failure; no authority
  -> test_passed            fixture attestation verifies; still not admission evidence
  -> registry_pending       candidate produced, awaiting root signature
  -> registry_signed        root-signed registry present
  -> canary_pending         live canary not run
  -> canary_failed          live canary failed; no claim of protection
  -> ready                  signed registry + live canary + required quorum
  -> advisory               reviewer cannot sign; excluded from quorum

terminal/blocking states:
  blocked_key_custody       owner cannot provide a key or signer
  blocked_provider          reviewer API/account unavailable
  revoked                   key/seat revoked by root
```

`ch reviewer status --json` should expose:

- `seats[].state`, `seats[].owner`, `seats[].next_action`;
- `required_seats`, `ready_seats`, `advisory_seats`;
- `registry_candidate_digest`, `registry_signed`, `canary_passed`;
- `overall_state` (`not_ready` / `ready_for_root` / `ready` / `blocked`);
- stable error codes and remediation commands.

The state is derived from files and test results, not hand-edited. A user cannot
mark a seat ready in YAML.

## 7. CLI surface

The current primitives remain. The target adds:

```text
ch reviewer setup [--non-interactive --plan plan.json] [--json]
ch reviewer test --root <dir> --seat <seat> [--live] [--json]
ch reviewer status --root <dir> [--json] [--check]
ch reviewer sign --root <dir> --seat <seat>   # manual human signing helper
ch reviewer export-handoff --root <dir> --seat <seat>
```

Rules:

- `setup` is deterministic and offline by default; it writes only plan, roster,
  public-key imports, generated workflow/command templates, and `.env.example`.
- `setup --non-interactive` accepts a JSON plan and is suitable for CI or a UI.
- `test` is the only command that may call a reviewer adapter; it is explicit,
  time-bounded, and redacts secrets.
- `status --check` exits nonzero unless `overall_state == ready`.
- `export-handoff` produces a copyable, secret-free handoff block for the
  reviewer owner.
- No command accepts a private key, password, or provider token in argv.

The existing `ch reviewer add` and `ch reviewer status` remain the primitive
API; the new commands are orchestration on top.

## 8. UI surface

The local console’s “接入 → 身份与凭据” Step 2 shows reviewer seat cards with public-key state (`公钥已导入` / `公钥未导入` / `公钥已生成`), reviewer state, and owner/principal metadata in a collapsed advanced section. It supports triple (3 seats) and dual (2 automated, provider-selectable seats; dual shows the C0 blocked note). Each seat has a provider/adapter picker (local/self-hosted agent framework, vendor-managed agent API, optional lower-assurance raw-model API, custom, plus optional templates such as OpenClaw/Hermes/Kilo CLI/Kilo Cloud/WorkBuddy Managed Agent) and a key/runner ownership selector. For a local/self-hosted runner, the seat offers **“生成本机 reviewer 密钥”**: the backend generates a fresh ECDSA P-256 key pair per seat via the internal OpenSSL helper (cosign is not required), stores the private key only in the local SecretStore (0600 file fallback outside the repository), and returns only `public_key`, `key_id`, and `status`. The UI fills the seat public-key field automatically and shows `公钥已生成（私钥由本机 SecretStore 保管，不显示）` without any private-key input or CLI instruction. For a remote runner/vendor-managed provider, the card hides local keygen, shows a non-secret invite/join handoff (`reviewer-join: ...`) and expects only the remote-generated public key (paste/read `.pub`). The existing preview/confirm write flow then writes only the public key/plan; preview remains read-only.

If a seat already has a published public key or a local seat secret, keygen refuses duplicate/overwrite (`ui.reviewer.key_exists`) unless the UI’s explicit replace/rotation confirmation sends `replace: true`; generated key material must also be unique per seat (`ui.reviewer.key_duplicate`). Missing/invalid OpenSSL or invalid generated material fails closed with a clear Chinese error and writes nothing. Metadata fields such as vendor/model_family/framework/context/signing are derived from provider presets or folded into advanced settings rather than forced on users; `.pub` paste/read remains a public-key fallback. The page never accepts a private key, passphrase, token, or provider credential. Remaining design assumption: vendor-managed agent/workspace/enterprise identifiers and credentials use a dedicated local secure input/keyring flow, and raw-model base URL/model/key fields are not yet persisted in the reviewer plan schema; both stay outside this slice's keygen path and are documented as follow-up adapter work. Risk-profile-specific seat counts beyond triple/dual remain a backend/future target.

If a seat already has a published public key or a local seat secret, keygen refuses duplicate/overwrite (`ui.reviewer.key_exists`) unless the UI’s explicit replace/rotation confirmation sends `replace: true`; generated key material must also be unique per seat (`ui.reviewer.key_duplicate`). Missing/invalid OpenSSL or invalid generated material fails closed with a clear Chinese error and writes nothing. Existing `.pub` paste/read remains available as a public-key fallback, but the page never accepts a private key, passphrase, token, or provider credential. Advanced vendor/model/framework/context metadata stays collapsed by default. Risk-profile-specific seat counts beyond triple/dual remain a backend/future target.

```text
adversarial_reviewer                          [需处理]
Owner: WorkBuddy team
Execution: HTTP API
Signing: runtime key
State: test_failed
Next: reviewer returned invalid findings.json (REV-OUTPUT-INVALID)

[复制 reviewer 接入命令] [运行测试] [查看失败原因]
```

The UI:

- never asks for a private key, cosign password, provider token, or WeChat
  session;
- uses “复制命令 + 我已执行，重新检查” for actions that must happen on the
  reviewer owner’s host;
- shows the exact next action and stable error code;
- shows the registry digest and “等待 root 签名” rather than pretending the seat
  is live;
- never displays a vendor API token;
- distinguishes `test_passed` from `ready` and from `已受保护`.

The UI and CLI share `reviewer-plan.json`, `seat-roster.json`, status JSON, and
the same test result. No UI-only state is authoritative.

## 9. Adapter recipes

### 9.1 `http-json`

Use for WorkBuddy Enterprise Managed Agents or an internal review service.

Configuration contains names, not secrets:

```yaml
schema: change-harness/reviewer-adapter/v0.1
kind: http-json
endpoint_env: REVIEWER_URL
token_env: REVIEWER_TOKEN
timeout_seconds: 180
response:
  verdict_path: /verdict
  findings_path: /findings
```

The generated runner calls the endpoint with the normalized request and passes
the JSON result to the signing step. The reviewer service must bind its result
to the requested base/head/tree; the runner rejects a mismatch.

For WorkBuddy Enterprise, the adapter recipe documents the official
OpenAPI + ACP flow:

```text
control plane:
  POST /v2/enterprises/{enterpriseId}/managedagent/agents/{agentId}/sessions
  POST /v2/enterprises/{enterpriseId}/managedagent/user-access-token

data plane:
  https://<AgentId>.ma.workbuddy.cn/v1/agents/acp
  GET SSE, initialize, session/load, session/prompt
  collect agent_message_chunk

runner:
  normalize JSON -> reviewer-result
  sign with the WorkBuddy seat key
```

WorkBuddy is a **recipe**, not a core dependency. The core does not import
WorkBuddy SDKs or store its API key. The reviewer owner holds the enterprise ID,
Agent ID, API key, and key pair; the adopter imports only the public key and
reviewer metadata.

### 9.2 `command`

Use for a local agent CLI or a self-hosted runner. The command receives the
change context and writes `reviewer-output/findings.json`. The generated
workflow runs it in a protected environment, then signs.

### 9.3 `human`

Use when a human reviews in a web UI. The human gets a local signing helper and
reviews the exact diff. A browser click, WeChat message, or web session is not
an attestation; the human’s local key is.

### 9.4 `import-attestation`

Use when the reviewer already produces a DSSE attestation. The wizard imports
the public key and validates the existing attestation; it does not re-sign.
This path must still pass the fixture/live canary and exact binding checks.

## 10. Security model

- **Authority boundary:** only the root signature on the seat registry grants a
  seat. A wizard, plan, key import, or test result never does.
- **Key custody:** reviewer private keys stay with the reviewer owner
  (runtime or external signer). The adopter imports only public keys. The
  local console may generate a local runner key only into the local
  SecretStore outside the checkout; it never returns/logs the private key or a
  passphrase, never puts it in the repository or browser, and requires explicit
  replace/rotation for an existing seat key. The tool does not become a remote
  reviewer signer except in explicit mode A, which is single-seat and
  risk-labeled.
- **Provider credentials:** model/provider tokens belong to the reviewer owner
  and are never read by `setup`, `status`, or the core verifier.
- **Test is not evidence:** fixture attestations are marked test-only and cannot
  enter admission.
- **Exact binding:** the result and attestation must bind repo, change id,
  base/head/tree, policy digest, evidence digest, and grant when present.
- **Fail closed:** missing key, invalid signature, timeout, malformed output,
  stale TTL, wrong binding, duplicate key/seat, or unwaived independence blocks.
- **No browser authority:** WeChat/web login is never an attestation. It can be
  a UI session for a human, not a reviewer key.
- **Redaction:** status, test, and logs redact tokens, private-key markers, and
  provider secrets.
- **Root ceremony:** root signing remains offline/manual; the wizard only emits
  the command and digest.

## 11. Failure and recovery

The user must be able to recover without reading the protocol:

- key lost: root revokes the old key, new public key enrolled, new registry
  signed; no reuse.
- key mismatch: owner re-exports the public key; adopter re-imports; no
  registry signature until test passes.
- runner unavailable: seat stays `adapter_pending`; advisory mode is explicit,
  never counted in quorum.
- reviewer output invalid: show schema path and a sample; do not retry into
  success.
- reviewer returns REJECT: that is a valid attestation; the PR must be revised,
  not forced.
- root unavailable: `registry_pending`; no live claim.
- canary fails: `canary_failed`; do not claim “已受保护”.
- revoked seat: remove from quorum immediately; re-enroll with a new key.

## 12. Acceptance criteria

A deployment is reviewer-onboarding-ready only when:

1. the configured seat cards exist (R1 one, R2 two distinct, R3 owner +
   independent/security, C0 two C0-scoped plus root) and each has an owner,
   execution shape, signing mode, public key, and immutable key id;
2. no private key or provider token was entered into the adopter workspace or
   UI; a locally generated runner key exists only in the local SecretStore
   (restrictive permissions, outside the repository) and never in responses or
   logs;
3. all configured fixture tests pass;
4. the registry candidate is shown and root-signed; printing a candidate digest from `root_handoff` is target;
5. all required live canaries pass;
6. `ch reviewer status --check` exits 0 and distinguishes `ready` from
   `advisory`;
7. a missing/expired/duplicate/wrong-binding attestation fails closed;
8. the generated runner contains no secret and runs in a protected environment;
9. docs and UI never claim “reviewer provided” or “已受保护” before the signed
   registry and canary.

## 13. Implementation slices

1. **State and status contract** — implemented as `status --check`, local
   `.change-harness/state/reviewer-tests.json`, per-seat state and next action.
2. **Guided setup** — plan-based `--plan` implemented with secret scanning and
   handoff commands; interactive/UI setup and generated workflows remain target.
3. **Fixture test** — command, HTTP/JSON, human, and import-attestation paths
   implemented; richer diagnostics and live canary remain target. The test is
   test-only and writes no admission evidence.
4. **UI seat cards** — implemented: configured read-only cards in setup (pilot: three) with state,
   next command, and no secret fields; richer recheck/actions remain target.
5. **Root handoff (partial)** — exact `ch root sign-registry` command and
   signed-registry detection; `root_handoff` does not yet expose a candidate
   digest or print it. Add the digest or keep this slice partial.
6. **Live canary** — after root signing, one canary per seat; readiness only on
   pass.
7. **Adapter recipes** — generic HTTP/command/human/import; WorkBuddy Managed
   Agents as the first HTTP recipe.
8. **Docs** — one page per adapter, plus the existing
   [reviewer-runner](../../operations/r1/reviewer-runner.md) as the manual
   fallback.

## 14. Open decisions

Canonical status, owner, dependency, and next action are tracked in the
[design decision register](../research/design-decision-register.md). This page records context only; it does not
duplicate the open-decision list.

## 15. Out of scope

- A managed reviewer pool or reviewer marketplace.
- Hosted reviewer credentials or browser automation.
- Automatic model selection, prompt quality, or reviewer ranking.
- Root signing automation.
- Changing quorum/independence policy.
- Treating a test attestation or a web session as admission evidence.
- Making WorkBuddy, Kilo, or any vendor a hard dependency of the gate.

## References

- [Role contract](role-contract.md) — reviewer-only trust model.
- [R1 live admission](r1-live-admission.md) — reviewer connector port and modes.
- [R3 standing grants](c0-standing-grants.md) — root-signed grant boundary; C0 grants are rejected.
- [Reviewer runner](../../operations/r1/reviewer-runner.md) — manual path.
- [Root seat registry](../../operations/root/root-registry.md) — registry and key
  rules.
- [Provisioning and onboarding](../adoption/provisioning-and-onboarding.md) —
  product onboarding direction.
- [WorkBuddy Managed Agents OpenAPI](https://www.workbuddy.cn/docs/enterprise/228916014920032256)
  and [existing Agent access](https://www.workbuddy.cn/docs/enterprise/228916011828277248)
  — official HTTP/ACP reference for one adapter recipe.
