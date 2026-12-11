# Page audit: docs/operations/root/root-ceremony.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (solo 1-of-1 root key ceremony runbook)
Audit state: claims-extracted
Doc reader: batch3-doc-1 (Doc Reader)
Code verifier: pending

## Scope notes

- Short operational runbook for the root key ceremony; the private key never enters the repository, CI, logs, or agent context.
- All statements are current operational instructions or current scope limits, not target design.
- Claim IDs are page-local (`C` prefix). No code agreement was assessed.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "This is a solo 1-of-1 ceremony. The private key never enters the repository, CI, logs, or agent context." (L3) | authority/security | current | candidate: ceremony scripts; repository layout | pending | Core trust boundary. |
| C2 | "Use a trusted/offline machine. Choose a long passphrase and store it separately from the key. Have an encrypted offline backup location ready. The public key and fingerprint are safe to commit; the private key is not." (L7-10) | policy/security | current | candidate: operator procedure | pending | Pre-ceremony requirements. |
| C3 | "Generate (Windows, recommended)" (L12) "powershell -ExecutionPolicy Bypass -File scripts/ceremony/root_ceremony.ps1 -Repo <path to your checkout> -KeyOut <path outside the repository for the encrypted key>" (L17-19) | command/path | current | candidate: `scripts/ceremony/root_ceremony.ps1` | pending | Windows is recommended, not required. |
| C4 | "`-Repo` (default: current directory), `-KeyOut` (default: `$HOME\change-harness-root.pem`), `-PublicOut` (default: `<Repo>\root\trustees.public.pem`), and `-Cosign` (default: `cosign` on `PATH`)." (L22-25) | flags/defaults | current | candidate: `scripts/ceremony/root_ceremony.ps1` parameters | pending | Four parameters with defaults. |
| C5 | "The script prompts for the passphrase twice, passes it to Node over stdin, and never writes it to the environment or command history. It refuses to write the private key inside the repository and refuses to overwrite existing files. It prints only paths and the public-key fingerprint." (L27) | behavior/security | current | candidate: `scripts/ceremony/root_ceremony.ps1`; Node stdin handoff | pending | Passphrase handling and non-overwrite guards. |
| C6 | "ROOT_KEY_PASSPHRASE='<long passphrase>' node scripts/ceremony/root_keygen.mjs --key-out /secure/offline/change-harness-root-2026.pem --public-out root/trustees.public.pem" (L34-37) | command/path | current | candidate: `scripts/ceremony/root_keygen.mjs` | pending | Manual alternative to the PowerShell path. |
| C7 | "root/trustees.public.pem" (L43) "root/trustees.yaml # update key_id, fingerprint, custody, backup" (L44) | path | current | candidate: `root/trustees.public.pem`; `root/trustees.yaml` | pending | Only the public part is committed. |
| C8 | "Never commit the private key, passphrase, or an unencrypted copy." (L47) | policy/security | current | candidate: repository commit policy | pending | Absolute prohibition. |
| C9 | "Keep the encrypted private key offline. Keep the passphrase separately. Test a restore on a second offline machine. Document that loss of the only key may be unrecoverable." (L51-54) | behavior/security | current | candidate: backup/recovery procedure | pending | Restore test on a second offline machine. |
| C10 | "A freeze token must be usable without the offline key. Publish a successor key before rotation. Rotation is a C0 change and requires the root principal. Record the ceremony date, fingerprint, and backup location in `root/trustees.yaml`." (L58-61) | policy/authority | current | candidate: freeze token; rotation process; `root/trustees.yaml` fields | pending | Rotation requires root principal and is C0. |
| C11 | "It does not create the GitHub App. It does not configure rulesets. It does not enable required checks or merge. It does not make the system production-safe." (L65-68) | scope | current | candidate: ceremony scope; App/ruleset setup | pending | Explicit non-claims. |

## Findings

- C3-C6 give two concrete generation paths (PowerShell wrapper and direct Node); a verifier should confirm both scripts and their parameter names exist.
- C4's defaults are specific and checkable (`$HOME\change-harness-root.pem`, `<Repo>\root\trustees.public.pem`, `cosign` on `PATH`).
- C10 mixes freeze behavior, rotation policy, and `root/trustees.yaml` required fields; each is separately checkable.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: none; the page is current scope/limits.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to check `scripts/ceremony/root_ceremony.ps1`, `scripts/ceremony/root_keygen.mjs`, defaults, refusal behavior, and `root/trustees.*` fields against C1-C11.
