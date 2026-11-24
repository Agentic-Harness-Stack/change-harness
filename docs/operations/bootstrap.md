> ADR 0006: the local agent must not run secret uploads. Run this command in a separate trusted terminal/session; D:\\secure is not a security boundary.

# Bootstrap the privileged GitHub environment

Status: current script, manually operated (2026-11-24). This runbook covers the
one-time migration of workflow credentials from repository secrets to the
protected `admission` environment. It does not create or handle root or agent
private keys.

The script is `scripts/bootstrap.py`. It creates the environment only when it
is missing, preserves existing reviewer and wait-timer settings, reconciles
only custom deployment branch policies to `main`, uploads environment secrets,
re-reads their names, and can delete the matching repository secrets only after
every environment upload and name verification succeeds.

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
  subdirectories. Symbolic links are rejected.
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
5. Delete the matching repository secrets, only after every environment upload
   and name verification succeeded.
6. Re-read repository secret names and fail closed if any required copy remains.

`--delete-repo-secrets` is deliberately explicit and, on a live run, also
requires `--confirm-environment-live`. Without both flags, the run fails before
any write. Without `--delete-repo-secrets`, only environment secrets are
written. If one upload or verification fails, no repository secret is deleted.
A dry run writes nothing, so it does not require the live confirmation.

## Dry run first

The dry run prints only names and actions. It performs no network request, does
not require a token, does not prompt, does not import PyNaCl, and never prints
or uploads a value. It does **not** open or read secret file contents: it checks
directory entries, regular-file type, symlink refusal, and file size only. It
rejects unknown file names, symlinks, and zero-length files, but it cannot
detect a whitespace-only file because that requires reading the contents.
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
- After upload, the script re-reads environment secret names. After deletion, it
  re-reads repository secret names. Missing names or remaining copies are
  failures, not warnings.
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

The environment secrets exist, but the remaining R1 work still applies: point
privileged jobs at `environment: admission`, create the root-signed seat
registry, add per-agent attestations, and verify the gate with positive and
negative canaries. Do not treat a successful bootstrap as proof that R1 is
enabled.