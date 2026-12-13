# Root Key Ceremony (T0)

This is a solo 1-of-1 ceremony. The private key never enters the repository, CI, logs, or agent context. 1-of-1 is pilot-only and cannot process C0-critical; C0 requires Standard 2-of-3. A lost root is a new deployment root, not a silent replacement; see [root continuity](../../design/authority/root-continuity.md).

## Before you start

- Use a trusted/offline machine.
- Choose a long passphrase and store it separately from the key.
- Have an encrypted offline backup location ready.
- The public key and fingerprint are safe to commit; the private key is not.

## Generate (Windows, recommended)

Open PowerShell and run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/ceremony/root_ceremony.ps1 `
  -Repo <path to your checkout> `
  -KeyOut <path outside the repository for the encrypted key>
```

The script takes parameters instead of assuming a machine layout: `-Repo` (default:
current directory), `-KeyOut` (default: `$HOME\change-harness-root.pem`), `-PublicOut`
(default: `<Repo>\root\trustees.public.pem`), and `-Cosign` (default: `cosign` on
`PATH`).

The script prompts for the passphrase twice, passes it to Node over stdin, and never writes it to the environment or command history. It refuses to write the private key inside the repository and refuses to overwrite existing files. It prints only paths and the public-key fingerprint.

## Generate (manual)

From the repository root:

```bash
ROOT_KEY_PASSPHRASE='<long passphrase>' \
node scripts/ceremony/root_keygen.mjs \
  --key-out /secure/offline/change-harness-root-2026.pem \
  --public-out root/trustees.public.pem
```

## Commit only the public part

```text
root/trustees.public.pem
root/trustees.yaml  # update key_id, fingerprint, custody, backup
```

Never commit the private key, passphrase, or an unencrypted copy.

## Backup and recovery

- Keep the encrypted private key offline.
- Keep the passphrase separately.
- Test a restore on a second offline machine.
- Document that loss of the only key may be unrecoverable.

## Freeze and rotation

- A freeze token must be usable without the offline key.
- Publish a successor key before rotation.
- Rotation is a C0 change and requires the root principal.
- Record the ceremony date, fingerprint, and backup location in `root/trustees.yaml`.

## What this does not do

- It does not create the GitHub App.
- It does not configure rulesets.
- It does not enable required checks or merge.
- It does not make the system production-safe.
