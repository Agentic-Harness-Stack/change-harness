# Reviewer onboarding and user-owned runner

Status: candidate workflow. Scope: onboard the three reviewer seats, import one
public key per seat, check independence and registry readiness, and wire a
user-owned reviewer workflow that signs and uploads attestations. The wizard is
deterministic and offline: it uses no network, reads no private key, and never
root-signs anything.

The three seats are `primary_reviewer`, `adversarial_reviewer`, and
`contracts_reviewer`. A partial roster is allowed while onboarding; `status`
requires all three before it reports readiness.

## What the wizard owns

- `root/seat-roster.json`: the agent-to-seat roster.
- `root/reviewer-pubkeys/<agent>.pub`: one cosign public key per roster agent.
- `root/seat-registry.json`: an **unsigned** candidate written only on request.
- status output: seats, principals, key ids, independence dimensions, duplicate
  and waiver warnings, and candidate readiness.

It does **not** own reviewer execution, model credentials, runner capacity, or
root signing. Those stay with the reviewer owner and the offline root holder.

## Prerequisites

- Python 3.12 and this repository (or an installed `ch`) for the wizard.
- `cosign` on `PATH` for the CLI `--generate-key` path. The repository pins the
  supported version in `upstream/pins.yaml`; see
  `docs/operations/history/cosign-3.1.6-upgrade.md`.
- `openssl` on `PATH` for the local console per-seat keygen button (no cosign
  required for that path). If OpenSSL is unavailable, the UI fails closed with
  a Chinese error and writes nothing.
- `COSIGN_PASSWORD` exported for non-interactive key generation and for the
  reviewer signing job. Never pass a password as a command-line argument.
- A protected CI environment or protected variables for the reviewer private
  key, password, and any model-provider token. No secret belongs in a file that
  the repository tracks.

## Import an existing public key

Each reviewer generates its key pair in its own environment and ships only the
public half:

```bash
ch reviewer add \
  --root . \
  --agent primary-agent \
  --seat primary_reviewer \
  --principal agent:primary-agent \
  --vendor vendor-a \
  --model-family model-a \
  --framework framework-a \
  --context context-a \
  --public-key /secure/reviewer-keys/primary-agent.pub
```

`add` validates the file as a PEM/base64 DER **public** key, refuses anything
that looks like private-key material, copies the exact bytes to
`root/reviewer-pubkeys/<agent>.pub`, and writes the roster entry. The `key_id`
is the lowercase hex SHA-256 of those raw bytes, matching
`scripts/root_registry.py`.

Adding an existing agent requires `--force`. A duplicate seat, principal, or
`key_id` is refused even with `--force`. Use `--keys-dir` only when the public
keys live somewhere other than `root/reviewer-pubkeys`.

## Generate a key pair from the local console (local / self-hosted runners)

The local console Step 2 reviewer card is provider-agnostic and lets the user
choose an adapter/provider per seat (optional presets/templates such as
OpenClaw, Hermes, Kilo CLI, Kilo Cloud, WorkBuddy Managed Agent, custom; no
fixed vendor requirement):

1. **Local/self-hosted agent framework** (command): user selects/detects the
   agent command; model/API key are configured inside that agent and Change
   Harness does not ask for model endpoint/key.
2. **Vendor-managed agent API** (http-json): user authorizes/selects provider
   and supplies agent/workspace/enterprise identifiers + credential only via
   local secure input/keyring; model is vendor-managed and not a required user
   field.
3. **Optional raw-model API**: base URL + model + key; stateless model reviewer,
   not an agent framework, labeled lower-assurance/optional and not the default.

For a local/self-hosted runner seat, the card offers **“生成本机 reviewer 密钥”**:

- The backend invokes its internal OpenSSL helper to generate a fresh ECDSA
  P-256 key pair for that seat. Users do not install cosign for this path.
- The private key is written only to the local SecretStore (currently a 0600
  file fallback under the console state directory, outside the repository, with
  0700 directory permissions). It is never returned to the browser, logged in
  responses, written to repository files, or displayed in the UI.
- The response contains only `public_key`, `key_id`, and `status`; the UI fills
  the public-key field and shows
  `公钥已生成（私钥由本机 SecretStore 保管，不显示）`. Preview/confirm then
  writes only the reviewer plan, roster, and public key.
- For a remote runner / vendor-managed provider (`runner_location=remote`), the
  local keygen button is hidden and the page shows a non-secret invite/join
  handoff (`reviewer-join: ...`): the remote runner generates its own key and
  returns only the `.pub` public key; the adopter never receives the private
  key.
- If the seat already has a published public key or a local key, generation is
  refused until the operator explicitly confirms replace/rotation; generated
  key material must be unique per seat. Missing/invalid OpenSSL fails closed.
- Metadata such as vendor/model_family/framework/context/signing is derived from
  provider presets or folded into advanced settings rather than forced on
  users. Existing `.pub` paste/file import remains available as a public-key
  fallback; the page still never accepts private keys, passphrases, or provider
  tokens in the plan form. Credential secure input/keyring and raw-model
  endpoint/model persistence remain follow-up adapter work outside this slice.

## Minimal personal GitHub Actions deployment contract

For PPTForge-style personal/local setup, the reviewer provider and runner
contract is intentionally small:

- Provider `kilo-cloud` is a cloud HTTP reviewer (`http-json`). It defaults to
  `runner_location=github-actions` and needs only the Kilo API key.
- Provider `workbuddy-code-cli` is the personal WorkBuddy Code CLI (headless
  command adapter). It defaults to `runner_location=github-actions` and needs
  only the WorkBuddy personal API key (`ck_...`). It does **not** require or
  accept Enterprise ID, Agent ID, Session ID, or workspace fields.
- Provider `workbuddy-managed-agent` remains a separate optional Managed Agent
  adapter. Only this provider requires `enterprise_id`, `agent_id`, and
  `session_id` (`workspace_id` optional); legacy plans using it keep working.
- `local-agent` and its local agent templates remain
  `runner_location=local`; cloud/HTTP providers default to `github-actions`
  (an explicit `local` override is allowed where compatible).
- Legacy reviewer plans without provider/runner fields keep their existing
  behavior and the existing ten-secret environment sync flow.

The backend provider presets are exposed through `/api/v1/repos/{id}/config`
and setup `plan_defaults.reviewer_providers`; plan fields are secret-free and
may include per-seat `provider`, `runner_location`, and provider fields
(`enterprise_id`, `agent_id`, `session_id`, `workspace_id`,
`internet_environment`, or the same fields under `provider_config`). When a
provider is selected, non-secret metadata such as agent/vendor/model_family/
framework/context/execution/signing is derived from the preset if omitted.

### GitHub Actions environment secret and variable contract

Environment sync (`POST /api/v1/repos/{id}/identity/environment/sync`) previews
and confirms the legacy ten admission secrets plus the minimal extra items
required by the reviewer plan. Values are read only from the local
`SecretStore`, written over stdin by the `gh` transport, and never returned in
responses, logs, preview documents, plans, audit records, or repository files:

| GitHub Actions environment secret/variable | Local SecretStore reference | Workflow runtime mapping |
|---|---|---|
| `CHANGE_HARNESS_KILO_API_KEY` | `change-harness/provider/kilo-api-key` | `KILO_API_KEY` |
| `CHANGE_HARNESS_WORKBUDDY_API_KEY` | `change-harness/provider/workbuddy-api-key` | `CODEBUDDY_API_KEY` |
| `CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY` (per `github-actions` seat) | `reviewer/<repo_id>/<seat>/private-key` | same secret env name for that seat |
| Variable `CODEBUDDY_INTERNET_ENVIRONMENT` (`internal`) | provider preset (`workbuddy-code-cli`), non-secret | `CODEBUDDY_INTERNET_ENVIRONMENT=internal` |

The workflow contract consumes the secrets by their
`CHANGE_HARNESS_*` names and maps the two personal API credentials to the
runtime environment variable names `KILO_API_KEY` and `CODEBUDDY_API_KEY`; the
region variable is `CODEBUDDY_INTERNET_ENVIRONMENT=internal` (non-secret).
Reviewer keys are mapped to `CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY` where
`<SEAT>` is the uppercase seat name with non-alphanumeric characters replaced
by `_`. The local backend credential endpoint
`POST /api/v1/repos/{id}/actions/provider-credentials` accepts only
`provider` and `api_key`, stores the key in the local SecretStore, and returns
no secret value.

Preview is read-only and reports missing provider API credentials and reviewer
keys as blockers; confirmation refuses until they are available, never invents
fake secrets, remains bound to the preview digest, and is idempotent on rerun
(environment/branch policy writes disappear when unchanged; available secrets
are re-set through the idempotent GitHub operation). Legacy plans with no
provider/runner fields still map exactly the original ten secrets.

## Generate a key pair outside the repository

`--generate-key` takes a prefix, not a `.pub` path:

```bash
read -rsp 'cosign password: ' COSIGN_PASSWORD
export COSIGN_PASSWORD
ch reviewer add \
  --root . \
  --agent adversarial-agent \
  --seat adversarial_reviewer \
  --principal agent:adversarial-agent \
  --vendor vendor-b \
  --model-family model-b \
  --framework framework-b \
  --context context-b \
  --generate-key /secure/reviewer-keys/adversarial-agent
unset COSIGN_PASSWORD
```

The wizard invokes:

```text
cosign generate-key-pair --output-key-prefix /secure/reviewer-keys/adversarial-agent
```

It requires `COSIGN_PASSWORD`, refuses a prefix inside the repository or inside
the public-key directory, and copies only `<prefix>.pub`. The encrypted
`<prefix>.key` stays outside the checkout. Do not copy, commit, log, or paste it
into an agent context; the reviewer workflow materializes it at run time from a
protected environment secret.

## Check the seats

```bash
ch reviewer status --root . --json
```

Exit `0` means all three seats are present and valid: unique seats,
principals, and key ids; a readable public key per agent; and no unwaived shared
independence dimension. Exit `1` means the roster is incomplete or invalid. The
JSON document includes:

- `seats`: the three seats in canonical order, each with `agent`, `principal`,
  `vendor`, `model_family`, `framework`, `context`, `key_id`, and per-seat
  errors;
- `missing_seats`, `duplicate_seats`, `duplicate_principals`,
  `duplicate_key_ids`, and `unknown_seats`;
- `independence.duplicates`: every shared vendor/model/family/framework/context
  value, the seats sharing it, and whether a policy waiver covers it;
- `registry_candidate`: readiness, path, whether a registry already exists, and
  whether that registry is signed.

Independence follows `change_harness.review.reviewer_config.INDEPENDENCE_DIMENSIONS`:
`vendor`, `model_family`, `framework`, and `context`. A duplicate dimension is
invalid unless the `R3` rule in `root/review-policy.json` lists it under
`waivers`; a waived duplicate is reported as a warning, not silently dropped.

## Registry candidate and root signing

The wizard never produces authority. When all three seats are valid, an
operator may ask for the unsigned candidate:

```bash
ch reviewer status --root . --json --write-registry
```

This runs the existing `scripts/root_registry.py` with the roster and public-key
directory and writes `root/seat-registry.json`. It refuses to overwrite a signed
registry, and refuses a differing unsigned candidate without `--force`. The
candidate contains no signature and no private key material.

Promotion remains the manual offline path in
`docs/operations/root/root-registry.md` and `docs/operations/r1/r1-ceremony.md`:

1. Root reviews the roster, public keys, and key ids.
2. Root signs the registry with the offline root key, using
   `scripts/root_sign_registry.py`.
3. The signed registry, bundle, digest, and trust-policy pin go through the
   normal C0/root path.

An unsigned candidate is not a live registry. Do not sign it on a networked
host and do not describe it as admission evidence.

## Plan the three seats before enrollment

Keep the seat plan secret-free and offline:

```bash
ch reviewer setup --root . --plan reviewer-plan.json
# writes .change-harness/reviewer-plan.json and prints per-seat handoff commands
```

The plan names each seat, owner, agent, principal, execution shape, signing mode,
and independence dimensions. It must not contain a private key, token, password,
API key, or credential. `--no-write` renders the handoff without writing the
local plan. The plan is not a registry and grants no authority.

## Live connector ports

For a real runner, use `LiveCommandReviewerConnector` instead of the fixture
connector. It runs the configured reviewer command, parses structured findings,
and calls an injected content signer for the exact attestation bytes. For root
operations, `CustodyRootSigner` wraps an injected root-custody store and exposes
only the public key.

Both adapters are structural ports: the repository supplies the command,
signer, and custody store; neither adapter embeds a private key or a live
credential. The fixture-only adapters remain for tests and local demos and must
not be used for a live seat.

## Fixture test before root signing

After all three public keys are registered, run the command adapter against the
deterministic fixture before requesting a registry candidate:

```bash
ch reviewer test --root . --seat adversarial_reviewer \
  --command './scripts/review-workbuddy.sh'
ch reviewer status --root . --check
```

The command receives `CH_REVIEW_*` variables (repo, change id, base/head/tree,
policy/evidence digests, public key, key id, output paths, and the fixture diff).
It must write:

- `reviewer-output/findings.json` with the `reviewer-result/v0.1` shape;
- `reviewer-output/attestation.json`, using the same `agent_attest.py` producer
  and the reviewer key (the cloud runner's `ch reviewer run --provider ...`
  produces both files and signs internally).

For a cloud provider, the wrapper can simply invoke the product runner:

```bash
ch reviewer run --root . --seat adversarial_reviewer \
  --provider workbuddy \
  --request "$CH_REVIEW_REQUEST" --diff "$CH_REVIEW_DIFF" \
  --output-dir reviewer-output
```

The runner also accepts the fixture `CH_REVIEW_*` environment variables
directly, so a fixture command can call `ch reviewer run --provider http-json
--url "$REVIEWER_URL" --token-env REVIEWER_TOKEN` with the seat private key and
provider credentials supplied only through the environment.

For an HTTP/JSON reviewer that returns both findings and a signed attestation,
use the external-signer form:

```bash
ch reviewer test --root . --seat adversarial_reviewer \
  --url "$WORKBUDDY_REVIEW_URL" \
  --token-env WORKBUDDY_API_KEY
```

The endpoint receives the fixture repo/base/head/tree/policy/evidence and
reviewer metadata, and must return:

```json
{
  "findings": { "schema": "change-harness/reviewer-result/v0.1", "...": "..." },
  "attestation": { "envelope": { "payloadType": "...", "payload": "...", "signatures": [] } }
}
```

The HTTP adapter is an external-signer mode: the endpoint owns the signing key.
The tool only validates the returned findings and DSSE envelope; it never sends
a private key. A command wrapper is still the fallback for a service that only
returns findings.

For a human reviewer or any producer that already has a signed attestation,
use the import-attestation form:

```bash
ch reviewer test --root . --seat adversarial_reviewer \
  --attestation ./reviewer-output/adversarial_reviewer.attestation.json \
  --findings ./reviewer-output/adversarial_reviewer.findings.json
```

The human path is not a browser/WeChat authority: the human reviews the exact
diff, runs `scripts/agent_attest.py` with their own key, and supplies the two
files. The tool validates the same binding, statement, signature, key id, and
expiry as the command and HTTP paths.

The test verifies the findings binding, the attestation statement, the DSSE
signature, and the registered key id. It writes only local
`.change-harness/state/reviewer-tests.json`; that file is test-only, is ignored
by git, and is never admission evidence or a registry input.

`ch reviewer status --check` exits 0 only when every required seat has a
root-signed registry entry and a passed live canary. Without `--check`, the
existing status command still reports roster/registry readiness separately.
The command, HTTP/JSON, human, and import-attestation paths are implemented as
fixture tests; live canary remains target.

## Cloud reviewer runner (`ch reviewer run`)

`ch reviewer run` is the production runner path for runners without a local
reviewer host, including GitHub-hosted `ubuntu-latest` jobs. It accepts the
seat/provider, the PR diff, the change binding (`repo`, `change_id`,
`base_sha`, `head_sha`, `tree_sha`), optional policy/evidence/grant bindings,
request/output paths, and credentials from the environment. It is fail-closed:
missing configuration, provider errors, malformed findings, binding mismatch,
bad signatures, and timeouts return non-zero exit codes and leave no stale
findings or attestation files.

### Inputs and environment

CLI flags override a `--request` document, which overrides `CH_REVIEW_*`
environment values. `--request` accepts `change-harness/reviewer-request/v0.1`
with `repo`, `change_id`, `base_sha`, `head_sha`, `tree_sha`, optional
`policy_digest`, `evidence_bundle_digest`, `grant_id`, inline `diff` (or use
`--diff PATH`), and optional `reviewer` metadata. Seat metadata can also come
from the trusted base checkout's `root/seat-roster.json` via `--root`.

| Input | Value |
|---|---|
| `--seat` / `CH_REVIEW_SEAT` | One of the configured reviewer seats. |
| `--provider` / `CH_REVIEW_PROVIDER` | `http-json`, `workbuddy`, `workbuddy-code-cli`, `kilo-cloud`, or `coze`. |
| `CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY` | **Secret.** Base64-encoded encrypted cosign/PKCS#8 reviewer private key (PEM or a key file path is also accepted for local tests). `<SEAT>` is the seat name uppercased with non-alphanumerics replaced by `_`; for example `CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_PRIVATE_KEY`. |
| `CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY_PASSWORD` or `COSIGN_PASSWORD` | **Secret.** Password for the encrypted reviewer private key. Required when the key is encrypted. |
| `CHANGE_HARNESS_KILO_API_KEY` | **Secret.** Kilo Gateway API key for `--provider kilo-cloud`. |
| `CHANGE_HARNESS_WORKBUDDY_API_KEY` | **Secret.** WorkBuddy credential: the Managed Agent service key for `--provider workbuddy`, or the personal `ck_...` API key for `--provider workbuddy-code-cli` (mapped to `CODEBUDDY_API_KEY` in the CLI child environment). |
| `CHANGE_HARNESS_COZE_API_KEY` / `COZE_API_TOKEN` | **Secret.** Coze Personal Access Token for `--provider coze` (mapped to `COZE_API_TOKEN` in the runner). |
| `CHANGE_HARNESS_COZE_BOT_ID` | Coze Bot/Agent ID required by `--provider coze` (or `--coze-bot-id`). |
| `CHANGE_HARNESS_COZE_BASE_URL` | Optional Coze API base URL (default `https://api.coze.cn`; use `https://api.coze.com` for international accounts). |
| `CHANGE_HARNESS_COZE_USER_ID` | Optional Coze end-user identifier (default `change-harness-<seat>`). |
| `CH_REVIEW_DIFF` / `--diff` | Unified diff file; non-empty and at most 4 MiB. |
| `CH_REVIEW_OUTPUT_DIR` / `--output-dir` | Output directory (default `reviewer-output`). |
| `CH_REVIEW_FINDINGS` / `--findings` | Normalized findings path (default `<output-dir>/findings.json`). |
| `CH_REVIEW_ATTESTATION` / `--attestation` | Signed review path (default `<output-dir>/attestation.json`). |
| `--timeout` / `CH_REVIEW_TIMEOUT_SECONDS` | Overall provider deadline in seconds (default 180, maximum 600). |
| `--attempt-timeout` / `CH_REVIEW_ATTEMPT_TIMEOUT_SECONDS` | Per-attempt provider deadline in seconds; defaults to `timeout / (retries + 1)` when retries are enabled. |
| `--retries` / `CH_REVIEW_RETRIES` | Bounded retries for retryable transport, timeout and invalid-output failures (0-5, default 1). Binding mismatches and secret material are rejected immediately without retry. |
| `--signing-backend` | `auto`, `node`, or `cosign`; `auto` prefers cosign when installed, otherwise Node.js. |

Credentials are read only from environment variables or secret files; they are
never accepted on the command line, never logged, and are redacted from error
messages. Provider output is scanned for configured secret values and key
material before anything is written.

### Providers

- **`http-json`**: POSTs the `reviewer-request/v0.1` JSON (with reviewer
  metadata and diff) to `--url` / `CHANGE_HARNESS_REVIEWER_URL` /
  `CH_REVIEW_URL`. An optional bearer token is read from the environment
  variable named by `--token-env` (or `CHANGE_HARNESS_REVIEWER_HTTP_TOKEN`).
  The endpoint may return a `reviewer-result/v0.1` object directly or
  `{"findings": {...}}`; the runner always validates and signs locally.
- **`workbuddy`**: invokes the repository's
  [WorkBuddy bridge](../../../examples/community/workbuddy/workbuddy_bridge.py)
  as a bounded subprocess (override path with `CHANGE_HARNESS_WORKBUDDY_BRIDGE`).
  The runner maps `CHANGE_HARNESS_WORKBUDDY_API_KEY` into the bridge's
  `WORKBUDDY_API_KEY_ENV` contract without putting it on argv, passes the
  existing `WORKBUDDY_*` configuration, and strictly re-validates and re-binds
  the bridge's findings before signing.
- **`coze`**: calls ByteDance Coze chat v3 API with the Personal Access Token
  (`CHANGE_HARNESS_COZE_API_KEY`), `bot_id`, optional `base_url`/`user_id`.
  It posts `additional_messages` containing the reviewer prompt, waits for the
  chat to complete, reads the assistant `answer` message(s), requires strict
  `reviewer-result/v0.1` JSON (fenced JSON is unwrapped; prose fails closed),
  and emits redacted bounded diagnostics. It refuses missing token/bot id,
  Coze API `code != 0`, failed/timeout chats, and missing/empty answers.
- **`workbuddy-code-cli`**: runs the official personal
  WorkBuddy/CodeBuddy Code CLI in headless mode. Verified from the official
  docs (`https://www.codebuddy.ai/docs/cli/installation` and
  `https://www.codebuddy.ai/docs/cli/headless`): install
  `npm install -g @tencent-ai/codebuddy-code`, pinned in the workflow template
  to `@tencent-ai/codebuddy-code@2.191.3` (Node.js 18.20+). No Enterprise ID,
  Agent ID, or Session ID is required; this is a separate optional path from
  the Managed Agent bridge (`workbuddy`). The adapter maps
  `CHANGE_HARNESS_WORKBUDDY_API_KEY` to the child's `CODEBUDDY_API_KEY` only
  (never argv), defaults `CODEBUDDY_INTERNET_ENVIRONMENT=internal` for the
  China endpoint (override with
  `CHANGE_HARNESS_WORKBUDDY_CODE_INTERNET_ENVIRONMENT`; set it empty to omit),
  and sets `CODEBUDDY_DISABLE_AUTO_MEMORY=1`,
  `CODEBUDDY_DISABLE_PARENT_MEMORY=1`, and
  `CODEBUDDY_CODE_DISABLE_BACKGROUND_TASKS=1`. It runs in a fresh temporary
  directory with no PR checkout and pipes the untrusted diff prompt via stdin:

  ```bash
  codebuddy -p -y --output-format json \
    --json-schema '<reviewer-result schema>' \
    --tools "Read,Grep,Glob" \
    --allowedTools "Read,Grep,Glob" \
    --disallowedTools "Bash,Edit,Write,MultiEdit,NotebookEdit,WebFetch,WebSearch,Agent" \
    --setting-sources user
  ```

  `-y`/`--dangerously-skip-permissions` is required for headless CodeBuddy
  execution and bypasses ordinary approval prompts. It is limited here to
  read-only tools (`Read`, `Grep`, `Glob`; write/edit/Bash/web/sub-agent tools
  are disallowed/not in the whitelist), an ephemeral GitHub-hosted runner,
  same-repository trusted PRs with protected environment secrets, base-only
  checkout, and no GitHub write/merge token passed to the child. The agent
  never receives `CODEBUDDY_IS_SANDBOX=1` (full-pass bypass). Output must
  contain a strict JSON `structured_output` object matching the schema and
  `reviewer-result/v0.1`; missing CLI, missing key, non-zero exit, invalid
  JSON/structured output, or binding mismatch fail closed with no signed
  evidence written.

- **`kilo-cloud`**: calls the documented Kilo Gateway OpenAI-compatible chat
  completions API (`POST https://ai-gateway.kilo.ai/api/v1/chat/completions`,
  `Authorization: Bearer $CHANGE_HARNESS_KILO_API_KEY`, model default
  `deepseek/deepseek-v4.1-flash-1214`, override with `CHANGE_HARNESS_KILO_MODEL` or
  `--model`; URL override with `CHANGE_HARNESS_KILO_API_URL`). It sends a
  stateless review prompt with the diff marked as untrusted input and parses
  the assistant message as strict JSON. Missing credentials, unavailable
  endpoints, non-2xx responses, and malformed or non-JSON messages fail closed;
  the adapter never fabricates a successful provider response.

  **Kilo Cloud Agent CLI research:** the official Kilo CLI exposes
  `kilo cloud start --prompt-stdin --repo <owner/repo> --repo-type github
  --branch <branch>` (prints a JSON start response containing
  `kiloSessionId`/`cloudAgentSessionId`, `messageId`) followed by
  `kilo cloud result --session-id <id> --message-id <id>` (prints JSON with
  `status` and, on `completed`, `assistant.text`). That CLI path requires a
  signed-in Kilo account store (`kilo auth login`), which a bare
  `CHANGE_HARNESS_KILO_API_KEY` cannot provision in GitHub Actions. The adapter
  auto-selects the CLI when `kilo` is on `PATH` and no explicit API URL is set,
  can be selected explicitly with `--kilo-cloud-command` /
  `CHANGE_HARNESS_KILO_CLOUD_COMMAND` or `CHANGE_HARNESS_KILO_BACKEND=cli`, and
  fails closed when the command is missing, exits non-zero, or the task ends
  `failed`/`interrupted`. Set `CHANGE_HARNESS_KILO_BACKEND=gateway` (or an
  explicit `CHANGE_HARNESS_KILO_API_URL`) to force the Gateway API path, which
  is the headless CI adapter on stock `ubuntu-latest` runners.

### Runner contract

For every provider the runner:

1. Treats the diff as untrusted text; it never executes PR code, finding
   targets, fixes, or commands returned by a model.
2. Parses provider output as strict JSON (duplicate keys, NaN/Infinity, prose,
   and Markdown fences are rejected), requires `verdict` `APPROVE`/`REJECT`,
   normalizes findings to `code`/`severity`/`target`/`message`/`fix`, and binds
   `repo`/`base_sha`/`head_sha`/`tree_sha` to the request.
3. Signs the `Attestation` with the seat reviewer key (DSSE over canonical
   payload, same fields/encoding as `scripts/agent_attest.py`) and verifies the
   signature against the seat public key when one is configured.
4. Writes findings atomically and `attestation.json` with the existing
   `{"envelope": ..., "compatibility": ...}` shape consumed by
   `ch reviewer test` and the verdict attestation path, plus duplicated
   top-level `payloadType`/`payload`/`signatures` fields so
   `check_admission_inputs.load_attestations` can consume the file directly;
   then writes `attempts.json` (`change-harness/reviewer-attempts/v0.1`) with
   per-attempt model, outcome, failure class/code, elapsed and limit, including
   on failure; then prints a JSON summary. Error codes match the bridge contract: `REV-RUNNER-MISSING` (2),
   `REV-COMMAND-FAILED` (3), `REV-OUTPUT-INVALID` / `REV-BINDING-MISMATCH` /
   `REV-KEY-MISMATCH` / `REV-ATTESTATION-BAD` (4), `REV-TIMEOUT` (5), and
   `REV-KEY-MISSING` (2).

## User-owned reviewer runner

There is no managed reviewer pool. The reviewer owner supplies the runner,
model/provider credentials, and the token/cost budget. A typical setup is one
self-hosted runner per seat, or one runner with three protected environments
and seat-specific variables. The runner executes the reviewer agent against the
PR diff, accepts only structured findings (JSON/SARIF), maps the reviewer
decision to `APPROVE`/`REJECT`, and signs one attestation per seat.

Cost and token ownership stay explicit:

- the model/provider token belongs to the reviewer owner, not the consumer repo;
- the runner minutes and queue cost belong to the reviewer owner;
- the `COSIGN_PASSWORD` and private key belong to the reviewer seat and are
  scoped to the protected environment that runs that seat;
- the consumer repo receives only the public key, the attestation artifacts,
  and the resulting verdict.

Templates are provided as starting points, not active workflows:

- `templates/hosts/reviewers/github-reviewer.yml` — GitHub Actions cloud
  provider template for `ubuntu-latest` consumer repos (same-repo `pull_request`
  only, base checkout + data-only head fetch, environment secrets, signed
  evidence upload). Its primary seat uses `workbuddy-code-cli` with a pinned
  Node.js setup and `@tencent-ai/codebuddy-code@2.191.3`; the other examples
  select `kilo-cloud` and the optional Managed Agent `workbuddy` path.
- `templates/hosts/reviewers/gitlab-reviewer.yml` — self-hosted GitLab reviewer
  example.
- [WorkBuddy Managed Agents bridge](../../../examples/community/workbuddy/README.md)
  — community example, not a product-supported adapter; `ch reviewer run
  --provider workbuddy` invokes it and signs locally.

Copy one into the consumer repository's CI configuration, replace the
placeholders, and keep the key/password and provider keys in a protected
environment. The templates do not contain secrets. They assume the reviewer
command writes structured findings and that the signed attestation is uploaded
as an artifact for the verdict path to consume. The GitHub template's required
environment secrets are `CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY`,
`CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY_PASSWORD` (or `COSIGN_PASSWORD`),
`CHANGE_HARNESS_KILO_API_KEY`, and `CHANGE_HARNESS_WORKBUDDY_API_KEY`; see
`templates/hosts/reviewers/README.md`.

### GitHub protection checklist

- Trigger on `pull_request` from the same repository only; never use
  `pull_request_target` to run PR-controlled code or expose secrets to forks.
- Use a protected `environment` for each seat or one reviewer environment with
  required reviewers.
- Store the seat private key and password, plus provider API keys, as
  environment secrets; do not put them in repository-level secrets.
- Check out the trusted base ref only and fetch the PR head object as data for
  `git diff`; do not check out or execute PR head code in a secrets job.
- Keep `permissions: contents: read`; add only what artifact upload needs.
- Upload the attestation JSON and the structured findings as artifacts; do not
  publish a required check from an untrusted runner.
- Pin change-harness tooling (`vars.CHANGE_HARNESS_REF`) and GitHub Actions to
  reviewed commit SHAs before enabling the workflow.

### GitLab protection checklist

- Trigger on `merge_request_event`.
- Use a protected environment and protected/masked CI variables.
- Keep the private key in a protected variable or an external secret manager;
  materialize it only in the job workspace outside the checkout.
- Keep artifacts for the attestation JSON and findings.
- Do not mark the reviewer job as a deploy or give it repository write access.

## Failure handling

| Symptom | Meaning |
|---|---|
| `duplicate seat` / `duplicate principal` | The roster already binds that seat or principal to another agent. Reassign the agent, do not force. |
| `duplicate key_id` | Two agents share the same public-key bytes. Generate or import a distinct key per seat. |
| `refusing private-key material` | The imported file is a private key or an encrypted cosign key. Import the `.pub` only. |
| `COSIGN_PASSWORD is required` | Export the password in the environment; the wizard never prompts. |
| `cosign executable not found` | Install the pinned cosign version or pass `--cosign`. |
| status exit `1` with shared dimensions | Use independent vendor/model/framework/context values, or record an explicit `R3` waiver in the review policy. |
| `signed registry present` | The candidate path is already root-signed. Root must promote a new candidate through the offline ceremony; the wizard will not overwrite it. |
| `REV-RUNNER-MISSING` / exit `2` | Missing seat metadata, request/diff, provider URL, or credential environment variable; no provider call was accepted as evidence. A diff over 200000 bytes is refused as too large for the provider prompt with guidance to split/exclude binary assets; the GitHub template generates a binary-filtered diff using `scripts/reviewer_diff.py`. |
| `REV-COMMAND-FAILED` / exit `3` | Provider transport, HTTP status, or CLI failure; retryable 429/5xx failures are bounded by `--retries`, jittered backoff, and `--timeout`; final diagnostics retain all attempt failure classes (`provider_unavailable`, `timeout`, etc.). |
| `REV-OUTPUT-INVALID` / `REV-BINDING-MISMATCH` / exit `4` | Provider returned non-strict JSON, invalid findings/verdict, a mismatched repo/base/head/tree binding, or secret material. Retryable invalid output is retried up to `--retries`; binding mismatches and secret material fail immediately. |
| `REV-KEY-MISSING` / `REV-KEY-MISMATCH` / `REV-ATTESTATION-BAD` / exit `2` or `4` | Reviewer private key/password missing, key does not match the public key/key_id, or DSSE signing failed. |
| `REV-TIMEOUT` / exit `5` | Overall provider deadline elapsed; no signed evidence is written. `attempts.json` is still written and uploaded by the GitHub template's always-run diagnostics step. |

The GitHub reviewer template also supports a `kilo-cloud` fallback model
(`CHANGE_HARNESS_REVIEWER_FALLBACK_MODEL_<SEAT>` / `--fallback-model`) used
after the first failed attempt. It stays on the same provider and must preserve
the seat's declared model-family and independence; cross-provider fallback and
cross-run provider health remain follow-ups under ADR 0056. Seat jobs have a
15-minute workflow ceiling in addition to `--timeout`.

## Remaining gaps

- The wizard does not execute reviewer agents, provision runners, or manage
  model credentials.
- There is no managed reviewer pool, hosted key custody, or automatic remote key
  rotation; each seat owner keeps and rotates its own key outside the repo.
- The wizard does not root-sign, pin, or publish the registry candidate.
- The templates are not active workflows and may need adaptation to the
  consumer's runner labels, reviewer command, and cosign version. Verify the
  exact `sign-blob` flags against the pinned cosign release before enabling
  them.
- Reviewer output must remain structured (JSON/SARIF). Prose PR comments are UX
  only and never authority.
