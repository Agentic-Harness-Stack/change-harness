# Page audit: docs/operations/start/doctor.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (active readiness check)
Audit state: claims-extracted
Doc reader: batch3-doc-4 (Doc Reader)
Code verifier: unassigned

## Scope notes

- The page is a current, read-only readiness doctor with exact check names, exit codes, and a JSON schema; claims are current.
- No code agreement is assessed; Evidence lists candidate implementation surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Candidate implementation surface | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|---|
| C01 | "Doctor is a readiness check, not a security boundary. It does not prove the local agent cannot read keys." (L1) | authority/limitation | current | `scripts/doctor.py` | — | pending | Explicit non-security-boundary warning. |
| C02 | "Status: active (2026-11-24). Scope: one-command, read-only readiness check for the privileged `admission` environment and the local R1 verification profile." (L5-L6) | status/scope | current | doctor command | — | pending | Date and two scopes. |
| C03 | "`scripts/doctor.py` reads the GitHub environment/deployment-policy/secret metadata and the verification profile. It issues only HTTP `GET` requests and never writes to the repository, the environment, or any secret store." (L8-L10) | path/behavior | current | `scripts/doctor.py` | — | pending | GET-only and three no-write guarantees. |
| C04 | "\| `local` \| `profile`, `root-instance`, `template-identity`, `live-root-identity`, `repository` \| no \|" (L20) | count/check-set | current | local doctor checks | — | pending | Five local checks; no token needed. |
| C05 | "\| `remote` \| `token`, `remote-unaddressed`, `environment`, `environment-admin-bypass`, `transport`, `branch-policy`, `environment-secrets`, `repository-secrets` \| yes \|" (L21) | count/check-set | current | remote doctor checks | — | pending | Eight remote checks; token needed. |
| C06 | "When the token variable is unset or empty, the remote layer is **not applicable**: it emits no checks at all and its status is `SKIP`. `SKIP` is not `PASS` -- it means *not checked* -- and it is not `FAIL` either" ... "without one it returns before the first request. With a token, it always runs" (L23-L31) | behavior/status | current | layer/status logic | — | pending | SKIP semantics and no partial remote run. |
| C07 | "python scripts/doctor.py" ... "--repo owner/repo" ... "--environment admission" ... "--profile profiles/change-harness.json" ... "--token-env GITHUB_TOKEN" (L38-L43) | command/flags | current | doctor CLI | — | pending | `--json` variant at L48-L54; defaults listed at L69-L71. |
| C08 | "A directory is that tree and only that tree -- it is never searched upward into an enclosing checkout -- and the repository name is then resolved separately (the tree's `change-harness.yaml`, then its git remotes, then a loud `local/<dirname>` placeholder warning)." (L65-L68) | behavior/path | current | `--repo` directory resolution | — | pending | No upward search; three-step name resolution. |
| C09 | "The token must be able to read the environment, its deployment branch policies, its secret names, and repository-level Actions secret names. Secret **values** are never requested; the GitHub API returns names and metadata only." (L73-L75) | permission/field | current | GitHub API token scope | — | pending | Name/metadata only, never values. |
| C10 | "Profile loads and defines the `static` and `tests` phases (a `docs` phase is optional and must not be required), the `verify` and `merge` cadences, and `R0`/`R1` risks. `R1` must require `tests`, and no risk class may name a phase that is not declared." (L81) | schema/behavior | current | `profile` check | — | pending | Required phases/cadences/risks; `docs` optional. |
| C11 | "Every `root/*.example.*` file is free of factory App ids, trustee ids, and fingerprints." ... "A template carries `5871655`, `5875157`, `ralf003`, a `c6:6f:23` fingerprint prefix, or an `Agentic-Harness-Stack` name." (L83) | permission/field/count | current | `template-identity` check | — | pending | Two App ids, one trustee id, fingerprint prefix, stack name. |
| C12 | "`can_admins_bypass` is `false`." (L89) ... "Deployment uses a custom policy whose list is exactly one entry: `main` with type `branch`." (L91) | field/permission | current | `environment-admin-bypass`, `branch-policy` checks | — | pending | Exact branch list and admin-bypass value. |
| C13 | "The doctor is a readiness aid, not an authority or a complete audit. It does **not** verify:" ... "the offline root key, root custody, root signatures, or `root/gates.lock` contents" ... "actual secret values, secret validity, rotation age, or that a key matches a public key" ... "rulesets, required checks, hidden tests, verification reports, permits, or merge-queue behavior" (L193-L207) | limitation | current (negative) | doctor scope | — | pending | Seven non-verification areas in L194-L208. |
| C14 | "All required `CHANGE_HARNESS_*` secret **names** exist in the environment." (L92) ... "No repository-level secret has a required environment secret name." (L93) | permission/field | current | environment/repository secret checks | — | pending | Name-only checks in both scopes. |
| C15 | "Repository-level same-name copies are a blocking failure because they bypass the environment protection. Secret names are compared case-insensitively because GitHub names are case-insensitive" ... "A malformed `secrets` payload or a `total_count` that does not equal the returned list length is a `FAIL`" (L98-L103) | behavior/field | current | secret-payload validation | — | pending | Case-insensitive comparison; malformed/count mismatch fails closed. |
| C16 | "The three root checks are local and run before any API call, so they work without a token. They enforce ADR 0007" ... "a tree either declares itself a self-hosting deployment instance or is treated as a consumer, and neither templates nor a consumer's live root may carry this project's App ids, trustee ids, or fingerprints." (L107-L111) | order/authority | current | local root checks; ADR 0007 | — | pending | Three local checks before API calls. |
| C17 | "`template-identity` warns rather than fails when no `root/*.example.*` templates exist, because a consumer tree legitimately has none. That warning does not fail the run: the layer and exit code stay `0`." (L113-L115) | behavior/exit-code | current | `template-identity` warning path | — | pending | WARN does not change exit 0. |
| C18 | "CHANGE_HARNESS_APP_ID" ... "CHANGE_HARNESS_INSTALLATION_ID" ... "CHANGE_HARNESS_APP_PRIVATE_KEY" ... "CHANGE_HARNESS_EVIDENCE_KEY" ... "CHANGE_HARNESS_EVIDENCE_PASSWORD" ... "CHANGE_HARNESS_PERMIT_KEY" ... "CHANGE_HARNESS_PERMIT_PASSWORD" ... "CHANGE_HARNESS_MERGER_APP_ID" ... "CHANGE_HARNESS_MERGER_INSTALLATION_ID" ... "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY" (L120-L129) | count/field | current | required environment secret names | — | pending | Exactly ten names; doctor compares names only (L134). |
| C19 | "`0`: no `FAIL` check in any layer that ran. A clean local layer with no token exits `0` even though `remote_status` is `SKIP`." ... "`1`: at least one `FAIL` check." ... "**Exit `0` does not mean the remote layer passed.**" (L140-L146) | exit-code/behavior | current | doctor exit/status contract | — | pending | Two exit codes; SKIP does not imply PASS. |
| C20 | "`remote_ok`: the remote layer ran and has no `FAIL`. `false` for `SKIP`, because a layer that did not run is not verified." ... "`ok`: no check failed. Equal to `local_ok` when the remote layer is skipped." (L183-L185) | schema/field | current | JSON result fields (`change-harness/doctor/v0.1`) | — | pending | `remote_ok=false` on SKIP; `ok` equals local_ok then. |

## Findings

- Not judged. All claims are current behavior of the readiness doctor.
- Doc-internal consistency: C06's SKIP semantics agree with C19's exit-code explanation and C20's `remote_ok` field.
- C13 and C16 intentionally bound what the local checks prove; the page says they enforce ADR 0007 identity separation but not live secret values.
- Design/implementation conflict (if any): not assessed here.
- Target claim that is correctly not implemented: not assessed here.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: none
- `owner_decision`: no
- Next action: code verifier maps C03-C20 to `scripts/doctor.py` and its tests; no source or doc change from this reader.
