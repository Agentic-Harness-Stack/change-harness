> ADR 0006: the local agent must not run secret uploads or read secret plaintext. The operator runs this command. A separate terminal/session or `D:\\secure` is not a local-agent trust boundary; see `docs/adr/0006-local-agent-trust-boundary.md`.

# Bootstrap the privileged GitHub environment

Status: current script, manually operated (2026-11-24). This runbook covers the
one-time migration of workflow credentials from repository secrets to the
protected `admission` environment. It does not create or handle root or agent
private keys.

The script is `scripts/bootstrap.py`. It creates the environment only when it
is missing, preserves existing reviewer and wait-timer settings, reconciles
only custom deployment branch policies to `main`, uploads environment secrets,
re-reads their names, runs the workflow-boundary guard, and can delete the
matching repository secrets only after every environment upload and name
verification succeeds and the guard exits 0.

The final delete step can run on its own with `--delete-only`, so the migration
does not need to keep the secret source material available or upload secrets a
second time. The full one-command bootstrap remains available.

## Scope and prerequisites

- Target repository: `Agentic-Harness-Stack/change-harness`.
- Environment: `admission`. The target state has no required reviewers and a
  custom deployment branch policy that allows only `main`. Existing protection
  rules are never overwritten: reviewers and the wait timer are preserved, and
  an existing environment that does not already use a custom branch policy is
  rejected for manual repair.
- A GitHub token in `GITHUB_TOKEN` (or the variable named by `--token-env`).
  The token needs administration/environment write and Actions secrets write
  permission. Do not paste it into shared terminals, logs, or agent context.
- Python 3.12 or newer.
- PyNaCl is needed only for a real upload. Install it with `pip install pynacl`
  or install this repository's optional dependency with
  `pip install -e ".[bootstrap]"`. `--dry-run` never imports PyNaCl.
- A secret source directory outside the repository with exactly one regular file
  per secret name. File names are the secret names, with no extension and no
  subdirectories. Symbolic links are rejected. It is required unless
  `--delete-only` is used; `--delete-only` rejects it.
- The GitHub API base is fixed to HTTPS. There is no public option to lower it
  to HTTP; tests inject a transport instead.

The allowlist is explicit. An unknown file name is an error; the script never
derives a secret name from arbitrary input.

```text
CHANGE_HARNESS_APP_ID
CHANGE_HARNESS_INSTALLATION_ID
CHANGE_HARNESS_APP_PRIVATE_KEY
CHANGE_HARNESS_EVIDENCE_KEY
CHANGE_HARNESS_EVIDENCE_PASSWORD
CHANGE_HARNESS_PERMIT_KEY
CHANGE_HARNESS_PERMIT_PASSWORD
CHANGE_HARNESS_MERGER_APP_ID
CHANGE_HARNESS_MERGER_INSTALLATION_ID
CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY
```

Each file is read as UTF-8 and trailing `CR`/`LF` characters are removed. Empty
or whitespace-only values are rejected. If a file is missing in a real run, the
script prompts with `getpass` only when standard input is a TTY. A non-TTY run
fails closed instead of reading a pipe or non-interactive input. Cancelling or
entering an empty value fails closed. Prompts and logs contain the secret name,
never the value.

## One-command flow

Run from the repository root after exporting the token through your secure
environment mechanism:

```powershell
python scripts/bootstrap.py --repo Agentic-Harness-Stack/change-harness --environment admission --secret-source C:\path\to\admission-secrets --delete-repo-secrets --confirm-environment-live
```

That single command performs these steps in order:

1. Read the `admission` environment. Create it only when it is missing. When it
   exists, preserve its reviewers and wait timer and require that it already
   uses a custom deployment branch policy; otherwise fail for manual repair.
2. Ensure the only deployment branch policy is `main` (add it, remove others).
   This changes branch policies only, never reviewer settings.
3. Upload the ten `CHANGE_HARNESS_*` environment secrets.
4. Re-read environment secret names and fail closed if any required name is
   missing.
5. Run `scripts/check_workflow_boundaries.py --root <repository> --environment
   admission` and require exit 0. The guard proves that every privileged job
   reads these secrets through `environment: admission`; it does not replace the
   human workflow review.
6. Delete the matching repository secrets, only after every environment upload,
   name verification, and the workflow-boundary guard succeeded.
7. Re-read repository secret names and fail closed if any required copy remains.

`--delete-repo-secrets` is deliberately explicit and, on a live run, also
requires `--confirm-environment-live`. The workflow-boundary guard is an
additional, independent condition that neither flag can waive. Without both
flags, the run fails before any write. Without `--delete-repo-secrets`, only
environment secrets are written and the guard does not run. If one upload or
verification fails, no repository secret is deleted. A dry run writes nothing,
so it does not require the live confirmation.

## Local console sync path (backend/domain only)

For local GitHub onboarding, the console backend also provides an explicit
preview+confirm path for the `admission` environment and the ten mapped
environment secrets. It does not change the browser assets and it does not
replace this script for repository-secret cleanup:

- `GET /api/v1/repos/{repo_id}/identity/environment` returns opaque non-secret
  status (`change-harness/environment-sync-status/v0.1`), including which of the
  ten secret names are locally available or missing.
- `POST /api/v1/repos/{repo_id}/identity/environment/sync` accepts
  `{"preview": true}` (read-only) and returns a short-lived preview token bound
  to the repo and non-secret plan digest, or `{"preview": false,
  "preview_token": "..."}` to confirm. Secret-like request fields are rejected.
- Confirm requires the local `gh` CLI to already be authenticated; it uses
  `gh api` and `gh secret set` with secret values on stdin, never in argv, logs,
  browser responses, or plaintext files. No token is read or returned.
- The environment is created/updated with `can_admins_bypass: false` and a
  custom deployment branch policy restricted to the configured protected branch
  (`branch`, falling back to `main`, with `environment.deployment_branch` equal
  to it); extra branch policies are removed. Repo/config/remote/credential
  mismatches, missing or placeholder App identities, and missing/replaced
  required App secrets refuse before any write.
- The mapping uses non-placeholder `root/apps.yaml` for both App IDs and
  installation IDs, local `SecretStore` private-key references for both Apps,
  and local `SecretStore` references for evidence/permit signing key/password
  when present. Missing signing names are reported as `missing_secrets`, never
  invented; confirm can still report `partial` with `complete: false` after
  writing the mapped App secrets. Status always reports `protected: false`,
  `verified: false`, and `protection_claimed: false`.
- Re-running an unchanged sync is idempotent: environment and branch-policy
  writes are skipped when already converged, and available secrets are re-set
  through GitHub's idempotent set operation because values are not readable.
- Missing values still come from the operator path in this runbook (for example
  evidence/permit signing values and `--delete-repo-secrets` cleanup). The local
  console sync path never generates or prints secret values.

## Migration order: upload, canary, then delete without re-uploading

The guard reads the workflows in the current checkout, so deleting repository
secrets is the last migration step, never the first. Use this order:

1. Upload environment secrets with the full bootstrap, **without**
   `--delete-repo-secrets`, to populate the `admission` environment.
2. Update every privileged workflow to use `environment: admission` and to take
   the `CHANGE_HARNESS_*` values from that environment, then run a positive and
   a negative canary through the gate. The canary is the live proof that the
   environment wiring works before the repository copies are removed.
3. Run the delete pass **without the secret source**:

   ```powershell
   python scripts/bootstrap.py --repo Agentic-Harness-Stack/change-harness --environment admission --delete-only --confirm-environment-live
   ```

   `--delete-only` runs the workflow-boundary guard, verifies that the
   environment already holds every required secret name, deletes the matching
   repository secrets, and re-reads them. It does not scan or read a secret
   source, does not prompt, and does not upload; the secret values never need to
   be available for this step.
4. Re-run the doctor and confirm that no repository-level copies remain.

As of the current tooling, the workflow-boundary guard passes when the
privileged jobs are wired to `environment: admission`. If it fails, fix the job
wiring; do not bypass the guard or delete repository secrets by hand.

## Delete-only mode

`--delete-only` is the safe final step for the upload -> live canary -> delete
order. It requires `--confirm-environment-live`, runs the workflow boundary
guard before any GitHub mutation, verifies the environment secret names exist
(names only; values are never read), deletes the matching repository secrets,
and fails if a re-read shows any copy remains.

- It performs no uploads and no secret-file access, so it must **not** be
  combined with `--secret-source`; the combination is refused before any
  network call.
- It is a live deletion mode, so it is refused with `--dry-run`. Use the dry run
  on the full upload path to preview that flow.
- `--delete-repo-secrets` is for the one-command upload-and-delete flow.
  `--delete-only` already deletes, so it does not need that flag; the guard and
  the live confirmation still apply.
- A guard failure, a missing environment secret name, a failed deletion, or a
  repository copy that survives the re-read fails closed. Deletion is not
  retried or bypassed.

## Dry run first

The dry run prints only names and actions. It performs no network request, does
not require a token, does not prompt, does not import PyNaCl, and never prints
or uploads a value. It does **not** open or read secret file contents: it checks
directory entries, regular-file type, symlink refusal, and file size only. It
rejects unknown file names, symlinks, and zero-length files, but it cannot
detect a whitespace-only file because that requires reading the contents. It
also does not run the workflow-boundary guard, because it performs no deletion;
a live delete run runs the guard immediately before deleting.
Use a real run to catch whitespace-only values:

```powershell
python scripts/bootstrap.py --repo Agentic-Harness-Stack/change-harness --environment admission --secret-source C:\path\to\admission-secrets --dry-run
```

Review the listed uploads, prompts, and repository deletions before running the
real command. The dry run is safe to paste into a shared log; it never contains
secret values.

## Failure and output behavior

- Output contains actions and secret names only. Secret values are never written
  to stdout, stderr, or an error message.
- GitHub API errors report the method, URL, and status only; response bodies are
  not echoed.
- A sealer failure is reduced to a generic message for the affected secret
  name, except for the PyNaCl install guidance.
- PyNaCl is imported only for a real upload. If it is unavailable, the run fails
  before uploading a secret with `pip install pynacl` guidance.
- Secret files must be regular files. A symbolic link is rejected before any
  network call, and the read path re-checks the link before opening the file.
- Prompts require a TTY. A non-interactive run with a missing secret file fails
  closed without falling back to stdin.
- The API base must be absolute HTTPS and must not contain credentials, a query,
  or a fragment. The production transport is used for the default; tests inject a
  transport directly rather than exposing an API-base option.
- After upload, the script re-reads environment secret names; `--delete-only`
  does the same read before deleting. After deletion, it re-reads repository
  secret names. Missing names or remaining copies are failures, not warnings.
- The workflow-boundary guard runs immediately before repository deletion. A
  non-zero guard exit, a missing guard script, a timeout, or a guard that cannot
  start refuses deletion and leaves every repository secret in place. The error
  reports the first `FAIL` guard line only; it never prints secret values.
- In `--delete-only` mode the guard runs before the environment name check, and a
  missing required environment name blocks every deletion. The mode never
  prompts, reads a secret file, imports PyNaCl, or uploads.
- The script does not retry or rotate credentials. Re-running it is the
  idempotent repair path for an environment that already uses a custom branch
  policy. An environment that does not use one must be repaired manually because
  the script will not overwrite protection rules.

## What remains root-only or agent-only

This script does not handle root or agent private keys. It does not read,
generate, upload, rotate, delete, print, or validate them. Keep them offline and
outside the repository and agent context.

Remaining manual/root work includes:

- the root key ceremony and offline root private key;
- `root/trusted-evidence.pub`, `root/trusted-permit.pub`, `root/gates.lock`, and
  the root-signed trust policy;
- the root-signed seat registry and trust policy;
- per-agent cosign keys, attestations, and any seat credentials;
- the main-controlled hidden-test location and its owners.

The `CHANGE_HARNESS_*` files in the secret source are workflow credentials used
by GitHub Actions, including the bot and merger App private keys. They are in
scope for this migration; root and agent seat private keys are not.

## After the bootstrap

A run that only uploads environment secrets is an intermediate state, not the
finished migration. Point privileged jobs at `environment: admission`, run the
canaries, and then run the deleting pass last. The remaining R1 work still
applies: create the root-signed seat registry, add per-agent attestations, and
verify the gate with positive and negative canaries. Do not treat a successful
bootstrap as proof that R1 is enabled.