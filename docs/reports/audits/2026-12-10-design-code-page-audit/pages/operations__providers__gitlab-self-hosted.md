# Page audit: docs/operations/providers/gitlab-self-hosted.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (operational target, not exercised against live GitLab)
Audit state: design-judged
Doc reader: Kilo (batch4-target-2)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: explicit and unusually good. L3-7 says "Status: **target, not
exercised against a live GitLab.** The adapter surface, the base-ref CI
template, and the unit tests exist at this HEAD. No live webhook, runner, MWPS,
or merge-train path has been run. The template ... is not active GitLab CI
configuration." §9 repeats the live gaps. This is a target runbook with a
current-evidence section, not a claim that private GitLab is live.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| G01 | "Status: **target, not exercised against a live GitLab.** The adapter surface, the base-ref CI template, and the unit tests exist at this HEAD. No live webhook, runner, MWPS, or merge-train path has been run. The template ... is not active GitLab CI configuration." (L3-7) | status | target | `docs/operations/providers/gitlab-self-hosted.md:3-7`; `src/change_harness/hosts/gitlab.py:1-9`; `templates/hosts/gitlab/gitlab-ci.yml:1-3`; `tests/integration/gate/test_gitlab_sandbox.py`. | verified | Correctly target. No live GitLab claim. |
| G02 | "Private GitLab uses a self-hosted change-harness bot and a user-owned token. There is no GitHub App in this path: no App JWT, no GitHub installation token, no check run, and no Managed App. The gate core is the same one used for GitHub: a webhook is verified and normalized to `HostEvent`, the gate produces a `Decision`, and the service publishes the status. The bot never merges." (L9-13) | architecture/authority | target/current adapter | `src/change_harness/hosts/gitlab.py:1-9,58-99,188-206`; `services/control-plane/src/control_plane/service.py:212-213,300-302,397-398`; `services/control-plane/src/control_plane/settings.py:577-583`; `services/control-plane/src/control_plane/clients.py:288-309` (status only, no merge). | verified | The adapter/gate shape matches. The control plane is experimental; no live GitLab path is exercised. |
| G03 | Bot/token setup: dedicated bot with no human session; smallest `api` scope; token in the deployment secret manager, never repository/Remote UI/CI variable visible to a fork; separate webhook and API tokens; rotate both; bot publishes only the configured check name and does not approve/merge/queue/change settings. (L28-45) | operations/security | target | L28-45; `services/control-plane/src/control_plane/settings.py:29,95,240-242,373-392` (separate webhook/API env names); `src/change_harness/hosts/gitlab.py:32-36` (`change-harness/verdict`); no token appears in payload/headers except `PRIVATE-TOKEN` on the outbound request. | verified | The runbook is executable design. Rotation and secret-manager integration are operator procedures, not automation. |
| G04 | "The current control plane reads the API token from the provider outbound configuration (`CHANGE_HARNESS_GITLAB_API_TOKEN` or its documented aliases). The webhook token is `CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN` or an alias." (L47-49) | configuration | current | `services/control-plane/src/control_plane/settings.py:29,95,240-242,373-392`; `services/control-plane/src/control_plane/service.py:300-302`. | verified | The aliases exist. The control plane is a target/experimental service, not a production GitLab deployment. |
| G05 | Webhook: `POST /webhooks/gitlab`, merge request events only; constant-time `X-Gitlab-Token`; only `Merge Request Hook` with `object_kind: merge_request` and action `open`/`update`; rejects push/other hooks, other actions, malformed IDs/SHAs, and a project path that does not match the configured expected project; no wildcard project. (L51-70) | webhook/security | current adapter | `src/change_harness/hosts/webhook.py:86-95` (`hmac.compare_digest`); `src/change_harness/hosts/gitlab.py:58-137,300-360`; `tests/test_control_plane_hosts.py:429-620`. | verified | The rejection surface is implemented and unit-tested. No live delivery is proven. |
| G06 | Protected runner: dedicated, project/group-scoped, unique tag `change-harness-protected`, protected runner, ephemeral or cleaned workspace, no fork access, runner token in protected config; base-ref test job receives no secret values, only the separate status job gets the API token. (L72-84) | operations/security | target | `templates/hosts/gitlab/gitlab-ci.yml:1-30`; §3 L72-84; local sandbox `tools/gitlab_sandbox.py:189-201` (protected-variable model). | verified | The design is sound. No live runner or fork-isolation test exists. |
| G07 | Every credential is protected and masked; a merely masked variable is visible to a source-branch pipeline. Table: webhook/API tokens protected+masked; test command/status name/install flag protected but not masked; do not use `CI_JOB_TOKEN` as the bot API token. (L86-101) | operations/security | target | L86-101; `tools/gitlab_sandbox.py:60-100,189-201` (protected model); `templates/hosts/gitlab/gitlab-ci.yml:20-30`. | verified | The variable model is explicit. It is a model, not a live GitLab audit. |
| G08 | Base-ref template checks out trusted base and MR head; overlays base-owned tests/profile/config/pytest onto head; installs from base metadata only and never installs/builds the head package; uses `PYTHONPATH` after overlay; runs the trusted base command with no credentials; writes an artifact and a separate advisory `change-harness/base-ref` status. (L103-120) | CI/trusted path | current template | `templates/hosts/gitlab/gitlab-ci.yml:32-120`; `tools/base_ref_sandbox.py`; sandbox matrix. | verified | Template is real and not active until copied. The advisory status is not the verdict. |
| G09 | GitLab MR pipelines read config from the source branch by default, so a MR can edit the template it is judged by. The bot's required `change-harness/verdict` status (or a GitLab external status check) is the authority; the copied template alone is not tamper-proof. (L122-125) | authority | current/design | L122-125; `templates/hosts/gitlab/gitlab-ci.yml:1-12`; `docs/operations/providers/gitlab-self-hosted.md:194-199`. | verified | The limitation is correctly stated. External status checks are GitLab Ultimate. |
| G10 | Commit status: `POST {gitlab_api_base}/projects/{url-encoded project path or id}/statuses/{head_sha}`; `PRIVATE-TOKEN` header, JSON body, bounded timeout; body carries `name/state/sha/description/target_url`; `pass`→`success`, `fail`/`unknown`→`failed`; `unknown` never becomes success. (L127-149) | status API | current adapter | `services/control-plane/src/control_plane/clients.py:288-309,572-577`; `src/change_harness/hosts/gitlab.py:188-206`; tests `tests/test_control_plane_hosts.py:196-224`. | verified | Payload and mapping are implemented. No live 2xx/4xx behavior is proven. |
| G11 | Retries only HTTP 429 and 5xx with bounded exponential backoff; 4xx fails immediately; timeout is not retried; errors/`repr()` never include token/body/response body. (L140-143) | reliability/security | current client | `services/control-plane/src/control_plane/clients.py:176-220` (retry only 429/5xx; transport/timeout not retried); `clients.py:560-577`; tests. | verified | Code matches. Live retry behavior is not exercised. |
| G12 | MWPS/merge train: required `change-harness/verdict` status; author agent may enable MWPS/add to merge train; bot does not merge; GitLab rebuilds the candidate tree and re-runs the status; changed base/reordered train invalidates verdict; root approval for C0; missing/timeout/failed blocks; no timeout-success. (L151-165) | authority/merge | target | L151-165; `src/change_harness/hosts/gitlab.py` (no merge method); `docs/design/permits/merger-identity.md:49-57`; no live MWPS/train run. | not-applicable | Target operation. The exact GitLab tier behavior and candidate rebuild are not tested. |
| G13 | Verification checklist: token reject before parsing; push/non-MR reject; open/update produce HostEvent; other actions/malformed IDs/SHAs/project mismatch reject; state mapping; exact project/head/body/header; 2xx/4xx/429/5xx/timeout behavior; no token in URL/body/log/artifact/repr; fork cannot read variables/use runner; MWPS/merge train re-runs status. (L167-183) | acceptance | target | L167-183; `tests/integration/gate/test_gitlab_sandbox.py`; `tests/test_control_plane_hosts.py:429-620`; `tools/gitlab_sandbox.py:651-1050`. | verified | Local/matrix coverage is strong. Live runner/MWPS/tier checks remain target. |
| G14 | Live gaps: no live private GitLab project/runner/webhook/MWPS/merge train; no live commit-status write; adapter maps `unknown` to `failed` and never emits `action_required`; external status checks are Ultimate; webhook dedup/replay/durable delivery absent; default `target_url` is MR-relative; token/runner rotation and audit retention are operator procedures. (L185-206) | gaps | current | L185-206; `src/change_harness/hosts/gitlab.py:311-343` (`_default_target_url` relative); no dedup/replay store; `services/control-plane` has no GitLab live runner. | verified | The gap list is accurate and complete enough. No hidden live claim. |
| G15 | Local sandbox: `tools/gitlab_sandbox.py` is no-network; imports the real adapter and base-ref sandbox; matrix covers positive webhook/CI, C0 blocking, failing head, test deletion/tamper, timeout, replay/duplicate, token failure, malformed project/SHA, symlink/absolute overlay, protected variables; deterministic JSON with no absolute paths/timestamps/durations/secrets; `--require-pass` exit codes. (L208-261) | evidence | current | `tools/gitlab_sandbox.py:1-30,189-201,651-1050`; `tests/integration/gate/test_gitlab_sandbox.py`; `tools/base_ref_sandbox.py`. | verified | The local evidence is real. It is not a live GitLab record or merge authority, as the page says. |

## Findings

- The page is an unusually honest target runbook. It separates the adapter/
  template/unit tests that exist from the live GitLab path that has never run,
  and §9 lists the exact gaps. This is the right model for a target operational
  page.
- The adapter is real: constant-time `X-Gitlab-Token` verification, merge-request
  event/action gating, project binding, SHA validation, status payload/mapping,
  and no merge method. The outbound client has the stated 429/5xx-only retry
  policy and `PRIVATE-TOKEN` header. The local sandbox matrix exercises the
  adapter and base-ref overlay without network.
- The base-ref trust shape is correctly described: the template is advisory and
  not active; GitLab source-branch pipeline config is not a tamper-proof gate;
  the required bot status or an external status check is the authority. That is
  the central security caveat and the page does not hide it.
- The current control plane supports GitLab provider settings/webhooks and
  status publication, but the control plane itself is target/experimental
  (single-tenant, no production claim). The page's "current control plane reads
  the token" is true at the code level, not a production deployment claim.
- The page's live-gap list matches the code and the tests: no live webhook,
  runner, MWPS, merge train, commit status, dedup/replay, or durable delivery;
  external status checks are Ultimate; target URL defaults relative; rotation
  and audit retention are operator procedures.
- One wording hazard: §7 says "the bot's required status ... is the authority"
  while the page also says the bot never merges. That is correct, but the
  authority depends on the GitLab tier's required-status/external-check support.
  On lower tiers the page says to use a required bot commit status or a required
  pipeline job and fail closed; that must be tested live.
- The page's checklist items that require a live GitLab (MWPS/merge train,
  protected variable scoping, fork isolation, live 2xx/4xx/429) are target only.
  The local matrix is evidence about the adapter, not GitLab enforcement.
- Target claims correctly not implemented: any live GitLab project/runner/
  webhook/status/MWPS/merge train; external status check integration; dedup/
  replay/durable delivery; absolute target URL; rotation/audit automation.
- The page is internally consistent and does not present missing live
  implementation as stale documentation.

## Dependencies and blockers

- A private GitLab instance and a dedicated protected runner; no live instance
  is in this repository.
- Required status configuration and the correct tier: external status checks are
  GitLab Ultimate; lower tiers need a required bot commit status or required
  pipeline job with fail-closed behavior.
- GitLab webhook delivery and commit-status API access; bot identity/token in a
  secret manager; separate webhook/API tokens.
- Protected/masked variable scoping and fork isolation; runner token protection.
- Webhook deduplication, replay-window enforcement, and durable delivery state;
  currently absent from the skeleton.
- MWPS/merge-train behavior and candidate-tree re-run; live proof required.
- C0 root approval/break-glass outside the bot; #672/root path remains a
  separate blocker for the C0 claim.
- Control-plane production readiness/ADR 0043 gates; the GitLab path runs
  through the target service, not a production service today.
- Token/runner rotation, audit retention, and absolute target URL configuration
  are operator procedures.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | Private GitLab consumers need a non-GitHub path; the bot/status/merge-train design addresses it without pretending GitLab has GitHub Apps. |
| Authority/security fit | adequate | Bot cannot merge, required status is the authority, C0 root approval stays outside, and the token boundary is explicit. External-check tier, dedup/replay, and live runner isolation are unproven. |
| Advancedness | adequate | The adapter, base-ref overlay, commit-status mapping, and merge-train design are competent; the page does not overreach into a custom merge authority. |
| Dependency readiness | weak | No live GitLab, runner, webhook, status write, MWPS, or merge train; external status is tier-dependent. |
| Operability | adequate | The local sandbox/matrix and template are runnable; live operations (rotation, dedup, audit retention) are still manual. |
| Alternatives | adequate | GitLab-hosted merge authority and required status fit; the page rejects a bot merge and a timeout-success path. |
| Cost/benefit | moderate | The adapter is already built; live validation and tier configuration are the remaining cost. Post-v0.1 priority. |

## Proposed disposition

- `recommendation`: **implement-later** (the target is valid and the adapter is
  ready; it needs a live private GitLab validation before any production claim).
- `drift_type`: `valid-unimplemented` for the live webhook/runner/status/MWPS/
  merge-train path and the dedup/replay/durable delivery gaps.
- `repair_target`: implementation and operations; no design rewrite needed.
- `owner_decision`: yes for the private GitLab deployment/tier, the bot token
  custody, C0 root approval, and any production support claim.
- Prerequisites: (a) stand up a private GitLab project and dedicated protected
  runner; (b) configure the webhook with a secret-manager token; (c) make the
  verdict status required or use an external status check on the deployed tier;
  (d) prove 2xx/4xx/429/5xx/timeout behavior and fork isolation live; (e) prove
  MWPS/merge-train candidate rebuild and re-run; (f) add dedup/replay/durable
  delivery; (g) set an absolute target URL; (h) document rotation/audit
  retention; (i) keep C0 root approval outside the bot.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T2-07.
- **Pages/claims**: `operations/providers/gitlab-self-hosted` G02-G14; related
  `design/hosts/host-adapters`, `adr/0041`, `adr/0044`,
  `operations/r1/r1-readiness`.
- **Decision requested**: Fund live private-GitLab validation and a supported
  GitLab tier now, or keep the adapter/template as a tested preview until the
  GitHub R3 path is live?
- **Options**:
  - A. Keep the preview; run one live private-GitLab validation after GitHub R3
    and before any GitLab support claim.
  - B. Validate now on a chosen GitLab tier (Ultimate external status or lower
    tier required status) and publish a scoped private-GitLab support claim.
  - C. Drop GitLab from v0.1 and keep only the adapter code/tests as a post-v0.1
    option.
- **Evidence**: adapter/template/sandbox verified locally; no live webhook/
  runner/status/MWPS; external status is Ultimate; dedup/replay absent; token
  rotation operator-only; C0 root path separate.
- **Recommendation (proposed)**: A, with one live validation before any support
  claim; B only after the tier and secret-manager design are owner-approved.
- **Decision owner**: product/ops + architecture/security; owner sign-off for
  the private-GitLab deployment and token custody.
