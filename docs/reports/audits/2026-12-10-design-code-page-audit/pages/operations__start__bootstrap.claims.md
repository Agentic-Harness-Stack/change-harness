# Page audit: docs/operations/start/bootstrap.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (manually operated migration runbook, 2026-11-24)
Audit state: claims-extracted
Doc reader: batch3-doc-1 (Doc Reader)
Code verifier: pending

## Scope notes

- Status is current script, manually operated (2026-11-24): a one-time migration of workflow credentials from repository secrets to the protected `admission` environment; it does not create or handle root or agent private keys.
- The page distinguishes the full upload flow, delete-only mode, dry run, and the required migration order.
- Claim IDs are page-local (`B` prefix). No code agreement was assessed.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| B1 | "ADR 0006: the local agent must not run secret uploads or read secret plaintext. The operator runs this command. A separate terminal/session or `D:\secure` is not a local-agent trust boundary" (L1) | authority/security | current | candidate: ADR 0006; operator session | pending | Local agent is outside the secret-upload boundary. |
| B2 | "Status: current script, manually operated (2026-11-24)... one-time migration of workflow credentials from repository secrets to the protected `admission` environment. It does not create or handle root or agent private keys." (L5-8) | status/scope | current | candidate: `scripts/bootstrap.py`; `admission` environment | pending | Scope excludes root/agent keys. |
| B3 | "The script is `scripts/bootstrap.py`. It creates the environment only when it is missing, preserves existing reviewer and wait-timer settings, reconciles only custom deployment branch policies to `main`, uploads environment secrets, re-reads their names, runs the workflow-boundary guard, and can delete the matching repository secrets only after every environment upload and name verification succeeds and the guard exits 0." (L10-15) | behavior/order | current | candidate: `scripts/bootstrap.py` | pending | Full behavior summary. |
| B4 | "The final delete step can run on its own with `--delete-only`, so the migration does not need to keep the secret source material available or upload secrets a second time." (L17-19) | behavior | current | candidate: `scripts/bootstrap.py --delete-only` | pending | Delete-only is standalone. |
| B5 | "Target repository: `Agentic-Harness-Stack/change-harness`. Environment: `admission`. The target state has no required reviewers and a custom deployment branch policy that allows only `main`." (L23-26) | config/path | current | candidate: GitHub environment `admission`; branch policy | pending | Existing reviewer/wait-timer settings are preserved. |
| B6 | "A GitHub token in `GITHUB_TOKEN` (or the variable named by `--token-env`). The token needs administration/environment write and Actions secrets write permission." (L29-30) "Python 3.12 or newer." (L32) "PyNaCl is needed only for a real upload... `--dry-run` never imports PyNaCl." (L33-35) | permissions/requirements | current | candidate: token scopes; `pyproject.toml` extra `bootstrap` | pending | Token scope and Python/PyNaCl requirements. |
| B7 | "A secret source directory outside the repository with exactly one regular file per secret name. File names are the secret names, with no extension and no subdirectories. Symbolic links are rejected." (L36-38) | path/behavior | current | candidate: secret source directory; `scripts/bootstrap.py` reader | pending | Required unless `--delete-only`; delete-only rejects it (L39). |
| B8 | "The allowlist is explicit. An unknown file name is an error; the script never derives a secret name from arbitrary input." (L43-44) with the ten `CHANGE_HARNESS_*` names (L47-56) | count/policy | current | candidate: `scripts/bootstrap.py` allowlist | pending | Ten names: APP_ID, INSTALLATION_ID, APP_PRIVATE_KEY, EVIDENCE_KEY, EVIDENCE_PASSWORD, PERMIT_KEY, PERMIT_PASSWORD, MERGER_APP_ID, MERGER_INSTALLATION_ID, MERGER_APP_PRIVATE_KEY. |
| B9 | "Each file is read as UTF-8 and trailing `CR`/`LF` characters are removed. Empty or whitespace-only values are rejected... the script prompts with `getpass` only when standard input is a TTY. A non-TTY run fails closed... Prompts and logs contain the secret name, never the value." (L59-64) | behavior/security | current | candidate: `scripts/bootstrap.py` file/prompt handling | pending | TTY-only prompting. |
| B10 | "python scripts/bootstrap.py --repo Agentic-Harness-Stack/change-harness --environment admission --secret-source C:\path\to\admission-secrets --delete-repo-secrets --confirm-environment-live" (L72) | command | current | candidate: `scripts/bootstrap.py` | pending | One-command flow. |
| B11 | "That single command performs these steps in order: 1. Read the `admission` environment... 2. Ensure the only deployment branch policy is `main`... 3. Upload the ten `CHANGE_HARNESS_*` environment secrets. 4. Re-read environment secret names... 5. Run `scripts/check_workflow_boundaries.py --root <repository> --environment admission` and require exit 0... 6. Delete the matching repository secrets... 7. Re-read repository secret names" (L75-91) | order/behavior | current | candidate: `scripts/bootstrap.py`; `scripts/check_workflow_boundaries.py` | pending | Seven ordered steps. |
| B12 | "`--delete-repo-secrets` is deliberately explicit and, on a live run, also requires `--confirm-environment-live`. The workflow-boundary guard is an additional, independent condition that neither flag can waive... If one upload or verification fails, no repository secret is deleted. A dry run writes nothing, so it does not require the live confirmation." (L93-99) | behavior/flags | current | candidate: `scripts/bootstrap.py` flag handling | pending | Guard cannot be waived by flags. |
| B13 | "Use this order: 1. Upload environment secrets with the full bootstrap, **without** `--delete-repo-secrets`... 2. Update every privileged workflow to use `environment: admission`... then run a positive and a negative canary through the gate... 3. Run the delete pass **without the secret source**" (L104-114) | order | current | candidate: bootstrap migration procedure; canary path | pending | Upload -> canary -> delete. |
| B14 | "python scripts/bootstrap.py --repo Agentic-Harness-Stack/change-harness --environment admission --delete-only --confirm-environment-live" (L115) | command | current | candidate: `scripts/bootstrap.py --delete-only` | pending | Delete pass with no secret source. |
| B15 | "`--delete-only` runs the workflow-boundary guard, verifies that the environment already holds every required secret name, deletes the matching repository secrets, and re-reads them. It does not scan or read a secret source, does not prompt, and does not upload" (L118-122) | behavior | current | candidate: `scripts/bootstrap.py --delete-only` | pending | Names only; values never read. |
| B16 | "It performs no uploads and no secret-file access, so it must **not** be combined with `--secret-source`; the combination is refused before any network call. It is a live deletion mode, so it is refused with `--dry-run`." (L137-141) | behavior/flags | current | candidate: `scripts/bootstrap.py` validation | pending | Two refusal rules. |
| B17 | "The dry run prints only names and actions. It performs no network request, does not require a token, does not prompt, does not import PyNaCl, and never prints or uploads a value. It does **not** open or read secret file contents: it checks directory entries, regular-file type, symlink refusal, and file size only." (L151-155) | behavior/security | current | candidate: `scripts/bootstrap.py --dry-run` | pending | Dry run cannot detect whitespace-only values (L155-159). |
| B18 | "Output contains actions and secret names only. Secret values are never written to stdout, stderr, or an error message. GitHub API errors report the method, URL, and status only; response bodies are not echoed." (L171-174) | behavior/security | current | candidate: `scripts/bootstrap.py` output/redaction | pending | No secret values in errors. |
| B19 | "After upload, the script re-reads environment secret names; `--delete-only` does the same read before deleting. After deletion, it re-reads repository secret names. Missing names or remaining copies are failures, not warnings. The workflow-boundary guard runs immediately before repository deletion. A non-zero guard exit, a missing guard script, a timeout, or a guard that cannot start refuses deletion" (L186-192) | behavior/verification | current | candidate: `scripts/bootstrap.py`; `scripts/check_workflow_boundaries.py` | pending | Fail-closed deletion path. |
| B20 | "This script does not handle root or agent private keys. It does not read, generate, upload, rotate, delete, print, or validate them. Keep them offline and outside the repository and agent context." (L203-205) with the remaining root-only list: root key ceremony, `root/trusted-evidence.pub`, `root/trusted-permit.pub`, `root/gates.lock`, root-signed trust policy and seat registry, per-agent cosign keys (L207-214) | authority/scope | current | candidate: root/agent key handling; root artifacts | pending | Explicitly out of scope for `bootstrap.py`. |

## Findings

- B3, B11, and B19 give the same multi-step flow at different depths; a verifier should confirm the exact order and fail-closed conditions in `scripts/bootstrap.py`.
- B8 and B20 bound the script's scope: the ten `CHANGE_HARNESS_*` workflow credentials are in scope, while root/agent private keys and root-signed artifacts are not.
- B13 is the required migration order (upload, canary, delete) and is a live-procedure claim, not just script behavior.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: none; the page describes the current script and its limits.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to check `scripts/bootstrap.py` allowlist, flag interactions, prompt/TTY behavior, output redaction, guard ordering, and delete-only semantics against B1-B20.
