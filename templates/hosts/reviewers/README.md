# Reviewer workflow templates

These templates wire consumer repository reviewer seats to the change-harness
reviewer runner. They are templates only: copy and adapt them in the consumer
repository, pin `vars.CHANGE_HARNESS_REPO` and `vars.CHANGE_HARNESS_REF` to a
reviewed change-harness commit, and never enable a target-style pull-request
event that gives PR code write access or secrets.

## GitHub Actions cloud reviewer template

Copy `github-reviewer.yml` to `.github/workflows/reviewer.yml` in the consumer
repository. It:

- runs on `pull_request` from the same repository only; a same-repository guard
  skips draft and fork PRs before any environment secret is used;
- checks out the trusted base ref only and fetches the PR head object as data
  to render the diff and head tree SHA; PR code is never executed;
- calls `ch reviewer run` against the configured provider (`http-json`,
  `workbuddy`, `workbuddy-code-cli`, `kilo-cloud`, or `coze`) using the pinned
  change-harness tooling; each seat's provider can be overridden by
  `vars.CHANGE_HARNESS_REVIEWER_PROVIDER_{PRIMARY,ADVERSARIAL,CONTRACTS}`;
- signs normalized findings with the seat key from GitHub environment secrets
  and uploads `findings.json` and `attestation.json` (the DSSE envelope plus compatibility summary);
- writes each seat verdict/finding summary to the job summary and emits a
  visible warning annotation when the signed verdict is `REJECT` (the job stays
  successful so enforce/verdict can still publish the final failing check).

Required protected environment (`reviewer-attestations`) secrets:

| Secret | Purpose |
|---|---|
| `CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY` | Base64-encoded encrypted cosign/PKCS#8 private key for that seat. For example `CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_PRIVATE_KEY`, `CHANGE_HARNESS_REVIEWER_ADVERSARIAL_REVIEWER_PRIVATE_KEY`, and `CHANGE_HARNESS_REVIEWER_CONTRACTS_REVIEWER_PRIVATE_KEY`. |
| `CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY_PASSWORD` | Password for the encrypted seat key (fallback: `COSIGN_PASSWORD`). |
| `CHANGE_HARNESS_KILO_API_KEY` | Kilo Gateway API key for `--provider kilo-cloud`. |
| `CHANGE_HARNESS_WORKBUDDY_API_KEY` | WorkBuddy credential for `--provider workbuddy` (Managed Agent) or `--provider workbuddy-code-cli` (personal `ck_...` API key mapped to `CODEBUDDY_API_KEY`). |
| `CHANGE_HARNESS_COZE_API_KEY` | Coze（扣子）Personal Access Token for `--provider coze` (mapped to `COZE_API_TOKEN`; never put it in the plan or logs). |

Optional repository variables: `CHANGE_HARNESS_REPO`,
`CHANGE_HARNESS_REF`, `CHANGE_HARNESS_POLICY_PATH`,
`CHANGE_HARNESS_COZE_BOT_ID` (required when any seat uses `coze`),
`CHANGE_HARNESS_COZE_BASE_URL` (default `https://api.coze.cn`),
`CHANGE_HARNESS_COZE_USER_ID` (optional), and per-seat
`CHANGE_HARNESS_REVIEWER_PROVIDER_{PRIMARY,ADVERSARIAL,CONTRACTS}` (defaults to
the consumer policy at `policies/consumer.policy.json` (or `vars.CHANGE_HARNESS_POLICY_PATH`)). The consumer base checkout
must contain `root/seat-roster.json` and the matching
`root/reviewer-pubkeys/<agent>.pub` for each seat; the runner derives the seat
metadata and key id from that trusted base tree. Provider credentials are read
from the environment only and are never placed on a command line or logged.
`http-json` additionally accepts `--url` / `CHANGE_HARNESS_REVIEWER_URL` and an
optional bearer token environment variable named by `--token-env`.

## Coze Agent API provider

Set a seat's provider variable to `coze`, set
`CHANGE_HARNESS_COZE_BOT_ID` (and optional `CHANGE_HARNESS_COZE_BASE_URL` /
`CHANGE_HARNESS_COZE_USER_ID`), and store `CHANGE_HARNESS_COZE_API_KEY` as a
protected `reviewer-attestations` secret. The runner calls Coze chat v3
(`POST /v3/chat`, then `GET /v3/chat/retrieve` and
`GET /v3/chat/message/list`), parses the assistant answer as strict
`reviewer-result/v0.1` JSON, and signs the normalized findings locally. Missing
token/bot id, API errors, timeouts, missing answers, or malformed JSON fail
closed without signed evidence.

## WorkBuddy Code CLI personal headless mode

The template's `primary_reviewer` job selects `--provider workbuddy-code-cli`.
Official docs verified for this template:

- Installation: `npm install -g @tencent-ai/codebuddy-code` (Node.js 18.20+),
  pinned in the workflow to `@tencent-ai/codebuddy-code@2.191.3` after
  `actions/setup-node` with Node 20.
- Headless invocation: `codebuddy -p -y --output-format json`, with
  `--json-schema` for the strict reviewer-result object, `--setting-sources
  user`, and a read-only tool whitelist (`--tools "Read,Grep,Glob"` and
  `--allowedTools "Read,Grep,Glob"`) plus disallowed `Bash,Edit,Write,
  MultiEdit,NotebookEdit,WebFetch,WebSearch,Agent`.
- Authentication: the workflow maps `CHANGE_HARNESS_WORKBUDDY_API_KEY` to
  `CODEBUDDY_API_KEY`; `CODEBUDDY_INTERNET_ENVIRONMENT=internal` is the default
  for the China/`copilot.tencent.com` personal key path.

No Enterprise ID, Agent ID, or Session ID is required; the Managed Agent
bridge remains a separate optional `workbuddy` provider. `-y` is required by
CodeBuddy headless mode and bypasses normal approval prompts, so the adapter
runs only in a fresh temporary working directory on an ephemeral
`ubuntu-latest` runner, with no PR checkout, no GitHub write/merge token in the
child environment, a read-only tool whitelist, base-only data diff, protected
same-repository environment secrets, and stdin-only prompt delivery. It never
sets `CODEBUDDY_IS_SANDBOX=1`. Missing CLI/auth, non-zero exits, malformed
`structured_output`, or binding mismatch fail closed without signed evidence.

The workflow only checks out the base ref, uses pinned action SHAs, installs
the pinned cosign 3.1.6 binary (checksum verified) for signing, requests
`contents: read`, and fails closed when a provider, key, or policy input is
missing. The local self-hosted runner command template was replaced by this
cloud-provider template; see `docs/operations/r1/reviewer-runner.md` for the
runner contract and fail-closed provider details.
