# Page audit: docs/operations/root/c0-approval-runbook.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (owner runbook, verified against a pinned commit)
Audit state: claims-extracted
Doc reader: batch3-doc-4 (Doc Reader)
Code verifier: unassigned

## Scope notes

- The page is a concrete PowerShell/CLI runbook with measured counts and observed failure messages; claims are current unless marked target.
- No code agreement is assessed; Evidence lists candidate implementation surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Candidate implementation surface | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|---|
| C01 | "Audience: the root key holder (owner). This is the only person who can run steps 3 and 4. Everything else an operator, or an agent, may run." (L3-L4) | permission | current | owner/operator role split | — | pending | Conflicts with the roles table row for step 4, which says "anyone" (L26); doc-internal inconsistency. |
| C02 | "Verified against: `origin/main` at `3f554b9`, 2026-11-28. Re-check `git log -1 --oneline` before trusting any command below." (L14-L15) | status/date | current | runbook revision pin | — | pending | Page is pinned to a commit, not HEAD. |
| C03 | "\| 3 **Sign** \| **owner only** \| needs the offline private key and an interactive terminal \|" ... "\| 6 Send the dispatch \| owner, or an operator holding a `repo`-scoped token \| writes to the repo via the GitHub API \|" (L25, L28) | permission | current | step 3 signing; step 6 dispatch | — | pending | Step 4 is listed as "anyone" at L26, contradicting C01. |
| C04 | "`ch root sign` refuses to run when stdin is not a terminal, and there is deliberately no `--yes` flag." ... "refused: refusing to sign: stdin is not a terminal (this command requires an interactive ceremony; there is no --yes bypass)" (L31-L38) | behavior/security | current | `ch root sign` CLI | — | pending | Non-interactive refusal is treated as the working control. |
| C05 | "git fetch origin \"refs/pull/$PR/head:refs/remotes/pr/$PR\"" ... "git worktree add --detach D:\project\approve\pr$PR \"refs/remotes/pr/$PR\"" ... "Success looks like two 40-character hashes." (L55-L64) | command/behavior | current | PR head/base resolution | — | pending | Worktree at detached commit; two 40-char hashes. |
| C06 | "\| `$BASE` equals `$HEAD` \| main has not moved past this PR: the merge base is the head itself. The builder accepts this only when you pass `--main $BASE` (see step 2) \|" (L72) | behavior/flag | current | `build_root_approval.py --main` | — | pending | Base==head only accepted with `--main $BASE`. |
| C07 | "python scripts\build_root_approval.py" ... "--base-repo ." ... "--gates root/gates.lock" ... "--revocations root/revocations.json" ... "--ttl 86400" ... "--out D:\project\approve\pr$PR\root-approval.json" (L84-L92) | command/flags | current | `scripts/build_root_approval.py` | — | pending | Exact argument set and paths. |
| C08 | "`--out` must end in `root-approval.json`. The builder refuses any other name, because `ch root sign` records the file name and the verifier compares it." ... "`--key-id` must match the `key_id:` field of the trustee block in `root/trustees.yaml`, not the trustee `id`." (L95-L100) | behavior/schema | current | builder output naming; trustee key lookup | — | pending | Two refusal conditions. |
| C09 | "\"changed_paths\": 7, \"c0_paths\": 2" ... "\"note\": \"unsigned; sign with `ch root sign --document ...`\"" (L110-L112) | count/schema | current | builder success JSON | — | pending | Exact counts for the measured example; fields also include `ok`, `head_sha`, `result_tree_sha`, `base_policy`. |
| C10 | "`note: gates.lock epoch (1) != revocations.json epoch (0); writing the revocation epoch` — the verifier compares against `revocations.json`, so that is the value written." (L118-L121) | behavior/field | current | epoch selection in builder/verifier | — | pending | Epoch source is `revocations.json`, not `gates.lock`. |
| C11 | "python -m change_harness.cli root sign" ... "`--key <PATH_TO_OFFLINE_ROOT_KEY>`" ... "`--key-id <ROOT_KEY_ID>`" ... "The bundle contains `document`, `fingerprint`, `key_id`, `schema`, `signature`; it never contains private material, and the module rejects any field containing `PRIVATE` or `BEGIN `." (L154-L163) | command/schema | current | `ch root sign`; bundle writer | — | pending | Five bundle fields; two forbidden-content markers. |
| C12 | "python -m change_harness.cli root verify" ... "`--bundle D:\project\approve\pr$PR\root-approval.json.bundle`" ... "`--public-key root/trustees.public.pem`" ... "Success: `\"verdict\": \"ok\"`, `\"ok\": true`, exit code 0." (L184-L191) | command/exit-code | current | `ch root verify` | — | pending | Exact success verdict and exit code. |
| C13 | "If you omit `--bundle`, `verify` looks for `root-approval.bundle` (no `.json`), while `sign` and `upload-approval` both use `root-approval.json.bundle`." (L201-L203) | behavior/path | current | default bundle-path resolution | — | pending | Known naming edge; passing `--bundle` avoids it. |
| C14 | "`endpoint`: `repos/<OWNER/REPO>/actions/workflows/verdict.yml/dispatches`" ... "`body.inputs`: exactly three keys, `pr`, `root_approval_b64`, `root_approval_bundle_b64`" ... "`binding`: `{\"pr\": <N>}`" (L222-L238) | endpoint/fields | current | `ch root upload-approval --print-plan` | — | pending | `body.ref` is `main` and a `refs/pull/` ref is refused (L223-L229). |
| C15 | "\| `root-approval.json` \| 734 \|" ... "\| `root-approval.json.bundle` \| 242 \|" ... "\| both, base64'd \| 980 + 324 = 1304 chars \|" ... "\| full request body (`ref` + three inputs) \| 1416 \|" ... "\| GitHub request-body cap \| 65536 \|" ... "\| **headroom** \| **64120 bytes, 97.8% of the cap** \|" (L245-L252) | count | current (measured) | dispatch request-body sizing | — | pending | Bytes and percentages; document+sidecar are stated as 92% of the body (L254). |
| C16 | "Before dispatching, the command reads the PR's **live head** with `gh api repos/<OWNER/REPO>/pulls/<PR>` and refuses if it is not the document's `head_sha`" ... "Pass `--head <sha>` to supply that value yourself, or `--no-head-check` to skip the read" (L287-L291) | behavior/command | current | `ch root upload-approval` dispatch path | — | pending | Live-head read precedes dispatch; two bypass flags. |
| C17 | "**Name and path.** The artifact is named `root-approval` and lives on the dispatched run, not on `workflow_run` executions." ... "**Lifecycle.** `retention-days: 7`." ... "**Concurrency.** The dispatch group is `upload-<run_id>`" (L356-L370) | path/count/timing | current | verdict.yml artifact configuration | — | pending | Artifact name, 7-day retention, per-run concurrency group. |
| C18 | "`expires_at` is checked against the *verifier's* clock at `workflow_run` time, not at upload time." ... "The default is 24 h and the ceiling is 72 h" (L372-L385) | timing/count | current | approval expiry enforcement | — | pending | Expiry is evaluated later, at `workflow_run`. |
| C19 | "Success: the dispatched run has `event: workflow_dispatch`, its `root-approval-upload` job is green, the log contains `head_sha=<40 hex>` matching the document, and the run lists an artifact named exactly `root-approval` containing `root-approval.json`, `root-approval.json.bundle`, and `pr.json`." (L328-L332) | behavior/schema | current | `verdict.yml` upload job/artifact | — | pending | Three artifact files; green upload is not the verdict (L334-L335). |
| C20 | "**`pr` input is inert at upload time.** The upload job validates that `pr` is numeric and then never uses it." (L416-L417) | behavior/field | current | upload job `pr` handling | — | pending | Design-gaps section L409-L432 lists five observations; this is item 2. |

## Findings

- Not judged. All claims are current runbook/CLI behavior or measured observations.
- Doc-internal inconsistency: C01 says only the owner can run steps 3 and 4, while the step table marks step 4 "anyone" (L26). The page's prose elsewhere repeatedly says verification uses only the public key and an operator may run it (L24-L25, L181-L182), so C01's "step 4" appears wrong.
- Doc-internal consistency: C18's 24 h default and 72 h ceiling agree with the builder's TTL ceiling error at L133 and the expiry section at L383-L385.
- Design/implementation conflict (if any): not assessed here.
- Target claim that is correctly not implemented: not assessed here.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: none
- `owner_decision`: no
- Next action: code verifier maps C04-C20 to the CLI, builder, verifier, upload, and `verdict.yml`; doc owner should resolve C01 vs the roles table.
