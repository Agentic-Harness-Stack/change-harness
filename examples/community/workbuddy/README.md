# WorkBuddy Enterprise Managed Agents reviewer bridge

Status: **community example, unsupported**. `workbuddy_bridge.py` is not a
product-supported adapter, not an active workflow, and not part of the product
acceptance or release artifact. Copy it to a reviewer-owned runner only if you
explicitly choose it; pin the copy and keep credentials in that runner's
protected environment.

> Personal API keys (`ck_...`) use a different path: `ch reviewer run
> --provider workbuddy-code-cli` runs the official
> `@tencent-ai/codebuddy-code` CLI in headless mode with read-only tools and
> signs locally. The Managed Agent bridge below is the separate optional
> enterprise/agent path; see the
> [reviewer runner runbook](../../../docs/operations/r1/reviewer-runner.md).

The bridge turns a normalized reviewer request into a WorkBuddy OpenAPI session
plus ACP prompt, collects the `agent_message_chunk` stream, and writes a
`change-harness/reviewer-result/v0.1` findings document. It does **not** sign
anything. The production runner can invoke the bridge directly with
`ch reviewer run --provider workbuddy`, which reads
`CHANGE_HARNESS_WORKBUDDY_API_KEY` from the environment, passes it through the
bridge's `WORKBUDDY_API_KEY_ENV` contract (never argv), re-validates the
findings, and signs locally with the seat reviewer key. For a manual run, call
the existing [`scripts/agent_attest.py`](../../../scripts/agent_attest.py) step
afterward with the seat-owned cosign key, exactly as the
[reviewer runner runbook](../../../docs/operations/r1/reviewer-runner.md)
describes.

## Authorization boundary

| Credential | Owner | Bridge use | Never |
|---|---|---|---|
| WorkBuddy control-plane service/API key (`pt_` or `ck_`) | Reviewer owner | `Authorization: Bearer ...` to the configured OpenAPI base URL only | Written to output, logs, argv, or sent to the ACP data plane |
| WorkBuddy user access token | Issued by `/user-access-token` for the run | In-memory `Authorization` on the ACP stream and RPCs | Persisted, printed, or reused after the process exits |
| Reviewer cosign private key and `COSIGN_PASSWORD` | Reviewer seat owner | Not read by the bridge at all | Imported into, printed by, or signed by the bridge |

The bridge has no signing code and no key-loading code. Only the runner signs
the findings. ACPI/browser sessions, WorkBuddy chat messages, and agent prose
are not authority; the signed `reviewer-result` and DSSE attestation are.

Network boundary: the control plane URL and ACP URL must be `https://` unless
the host is loopback (for the offline mock server in the tests). Redirects are
refused so an `Authorization` header cannot be forwarded to another origin.
Only the standard library is used; no WorkBuddy SDK is a dependency.

## Environment variables

The runner (for example `ch reviewer test --command ...`) supplies the
`CH_REVIEW_*` request variables. The reviewer owner supplies the `WORKBUDDY_*`
configuration.

### WorkBuddy configuration

| Variable | Required | Meaning |
|---|---|---|
| `WORKBUDDY_ENTERPRISE_ID` | yes | WorkBuddy enterprise ID used in the `/v2/enterprises/{enterpriseId}/managedagent` path |
| `WORKBUDDY_AGENT_ID` | yes | Agent business ID used for session creation and the default ACP host |
| `WORKBUDDY_API_URL` | yes | Control-plane base URL, for example `https://www.workbuddy.cn` (SaaS) or the private-tenant host; do not include `/v2/...` |
| `WORKBUDDY_API_KEY_ENV` | no | Name of the environment variable holding the control-plane service key; default `WORKBUDDY_API_KEY` |
| `WORKBUDDY_ACCESS_TOKEN_ENV` | no | Name of an environment variable that already holds a data-plane access token; default `WORKBUDDY_ACCESS_TOKEN`. If unset, the bridge exchanges the service key for a token |
| `WORKBUDDY_SESSION_ID` | no | Reuse this existing session instead of creating one. Strongly recommended because session creation starts a billable sandbox and is not idempotent |
| `WORKBUDDY_SESSION_VERSION_ID` | no | Version ID to pin when creating a new session |
| `WORKBUDDY_ACP_URL` | no | Explicit data-plane ACP URL. Otherwise the session `endpointSet` URL is used, falling back to `https://<AgentId>.ma.workbuddy.cn/v1/agents/acp` |
| `WORKBUDDY_SESSION_CWD` | no | ACP `cwd`; default `/workspace` |
| `WORKBUDDY_TIMEOUT_SECONDS` | no | Overall deadline in seconds; default `180`, maximum `600` |

### Reviewer request and output

| Variable | Meaning |
|---|---|
| `CH_REVIEW_REPO` | Repository identifier bound into the result |
| `CH_REVIEW_BASE_SHA` | Requested base commit |
| `CH_REVIEW_HEAD_SHA` | Requested head commit |
| `CH_REVIEW_TREE_SHA` | Requested tree commit |
| `CH_REVIEW_CHANGE_ID` | Optional change identifier |
| `CH_REVIEW_POLICY_DIGEST` | Optional policy digest included in the prompt metadata |
| `CH_REVIEW_EVIDENCE_DIGEST` | Optional evidence-bundle digest included in the prompt metadata |
| `CH_REVIEW_DIFF` | Path to the unified diff |
| `CH_REVIEW_FINDINGS` | Output path; default `reviewer-output/findings.json` |

Command-line overrides: `--request PATH` accepts a
`change-harness/reviewer-request/v0.1` JSON document (with `diff`), `--diff PATH`
overrides the diff, `--output PATH` overrides the output path (`-` writes to
stdout), and `--timeout SECONDS` overrides the environment timeout.

## Run it

```bash
export WORKBUDDY_ENTERPRISE_ID="<enterprise-id>"
export WORKBUDDY_AGENT_ID="<agent-id>"
export WORKBUDDY_API_URL="https://www.workbuddy.cn"
export WORKBUDDY_API_KEY_ENV="WORKBUDDY_API_KEY"
export WORKBUDDY_API_KEY="<service-key>"          # protected runner secret
export WORKBUDDY_SESSION_ID="<existing-session>"  # optional but recommended
python3 examples/community/workbuddy/workbuddy_bridge.py \
  --diff "$CH_REVIEW_DIFF" \
  --output "$CH_REVIEW_FINDINGS"

# The runner signs separately; the bridge never sees this key.
python3 scripts/agent_attest.py ... \
  --out reviewer-output/attestation.json
```

The bridge removes a stale output file before starting and writes atomically
only on success, so a timeout, malformed stream, or binding mismatch leaves no
findings file for the signing step to consume. For `ch reviewer test --command`,
use a wrapper that runs this bridge first and then `scripts/agent_attest.py`;
the bridge itself never signs.

## WorkBuddy API assumptions

These are the assumptions the bridge makes. They are kept in one place so a
tenant-specific change is a small, reviewable edit.

1. **Control plane** uses the documented OpenAPI wrapper
   `{"code":0,"data":{...},"msg":"...","requestId":"..."}` with camelCase
   response fields. A non-zero `code`, non-object `data`, or HTTP error is
   fail-closed.
2. **Session creation** is `POST /v2/enterprises/{enterpriseId}/managedagent/agents/{agentId}/sessions`
   with an `{"AgentId": ...}` body (PascalCase), returning
   `data.sessionId` and `data.endpointSet[].url`. A `PUBLIC` endpoint is
   preferred. Creation is not idempotent; pass `WORKBUDDY_SESSION_ID` to reuse.
3. **Access-token exchange** is
   `POST /v2/enterprises/{enterpriseId}/managedagent/user-access-token` with no
   body, returning `data.accessToken`. The token is used only on the ACP data
   plane and is never persisted.
4. **ACP data plane** is `GET <endpoint>/v1/agents/acp` with
   `Authorization: Bearer <accessToken>`, `X-Agent-Session-Id`, and
   `Accept: text/event-stream`. The response must be `text/event-stream` and
   carry an `Acp-Connection-Id` header.
5. **ACP RPCs** are JSON-RPC 2.0 `POST`s to the same URL with that connection
   header: `initialize` (protocol version 1, `fs` read/write false),
   `session/load` (`{sessionId, cwd: "/workspace", mcpServers: []}`), and
   `session/prompt` (`{sessionId, prompt: [{type:"text", text:...}]}`). Prompt
   results arrive on the GET stream; `session/load` notifications are ignored
   so replayed history cannot become the review result.
6. **Agent text** is the concatenation of `session/update` notifications whose
   `update.sessionUpdate` is `agent_message_chunk` and whose content type is
   `text`. A matching JSON-RPC prompt response (or a documented `session_end`
   style notification) ends the turn. The final text must be exactly one strict
   JSON object; Markdown fences, prose, duplicate keys, and NaN/Infinity are
   rejected.
7. **Result binding**: if the agent repeats `repo`, `base_sha`, `head_sha`, or
   `tree_sha`, they must equal the request. The bridge always writes the
   request's binding and the `change-harness/reviewer-result/v0.1` schema, so
   the runner's attestation step signs the exact reviewed change.

## Failure codes

| Code | Exit | Meaning |
|---|---|---|
| `REV-RUNNER-MISSING` | 2 | Missing/invalid environment, request, diff, or URL |
| `REV-COMMAND-FAILED` | 3 | Control-plane, ACP transport, auth, or stream failure |
| `REV-TIMEOUT` | 5 | Overall deadline exceeded |
| `REV-OUTPUT-INVALID` | 4 | Malformed SSE JSON, agent JSON, or result shape |
| `REV-BINDING-MISMATCH` | 4 | Agent returned a different repo/base/head/tree |

Messages are redacted against the configured service key and the in-memory
access token. The bridge does not include request headers or credential values
in errors.

## Limits

- The bridge does not refresh or cache the user access token across runs; each
  process exchanges a new one unless `WORKBUDDY_ACCESS_TOKEN` is provided.
- It creates at most one session per run. It never lists, migrates, or deletes
  sessions; reuse via `WORKBUDDY_SESSION_ID` is the supported path. When a
  session is reused without `WORKBUDDY_ACP_URL`, the bridge uses the documented
  `<AgentId>.ma.workbuddy.cn` host convention rather than fetching session
  detail; set the explicit URL for a private tenant.
- It does not implement ACP `session/cancel`; a timed-out run closes the
  connection and leaves the server turn to the provider's own timeout.
- It treats the diff as untrusted text and asks the agent to ignore instructions
  inside it, but prompt injection remains a model-quality risk, not a signing
  boundary.
- This is a reviewer-owned adapter. There is no managed reviewer pool, no
  hosted key custody, and no WorkBuddy credential in this repository.
