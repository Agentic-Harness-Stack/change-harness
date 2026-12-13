# New deployment root (2-of-3) after key loss

Status: **owner runbook**, selected path B, 2026-12-13. Not executed. The old
1-of-1 root is treated as retired; the new root is a **new deployment root**, not
a recovery of the old identity. No private key is generated or read by an agent.

## 0. Decision

- Old root: `root-2026-01`, fingerprint
  `c6:6f:23:29:34:d0:b9:a9:d7:45:0e:e7:0e:90:95:14:94:18:44:f9:b0:fc:b7:48:57:49:c3:50:7d:60:a3:75`.
- Old private threshold: unavailable.
- New root: new deployment identity, **2-of-3** offline root, Standard profile.
- Continuity: **none claimed**. Consumers must explicitly re-adopt the new
  fingerprint. Do not move the old fingerprint or present the new root as its
  recovery.
- ADR 0037 bootstrap remains until the new root is provisioned and C0 root
  approval is exercised.

## 1. Trustees and custody

Choose three trustees/operators with separate custody. At least two must be
able to act for C0. Do not place any root key on the agent's Windows account,
the repository, CI, or a shared `D:\secure` directory reachable by the agent.

Record for each trustee:

- id, role (`root`, `c0-approver`, `revoker`, `freeze`);
- key id and fingerprint;
- custody (offline hardware/encrypted offline file);
- backup location and restore test result.

## 2. Generate three offline keys

The interactive helper does the mechanical key generation and candidate
assembly. It never reads a private key after creation and writes only public
files/candidate YAML into the repository:

```bash
python tests/contract/authority/root_2of3_setup.py \
  --key-dir D:/offline/change-harness-root-2026 \
  --trustee alice --trustee bob --trustee carol
```

It prompts for three passphrases, writes `root/trustees.a/b/c.pub` and
`root/trustees.2of3.yaml`, then runs the trustees validator. It refuses to
overwrite an existing candidate or public key and does not replace
`root/trustees.yaml`.

If you prefer fully manual custody, run on three separate trusted/offline
machines with a distinct public path for each trustee:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/ceremony/root_ceremony.ps1 `
  -Repo <checkout> `
  -KeyOut D:\offline\root-2026-a.key `
  -PublicOut D:\offline\public\root-2026-a.pub
```

Repeat for `root-2026-b` and `root-2026-c` on separate custody. Do **not**
overwrite `root/trustees.public.pem` with any single trustee's public key.

Collect only the three `.pub` files and their fingerprints. Never copy private
keys/passphrases into the repository or agent context.

## 3. Assemble the 2-of-3 trustees file

Use [trustees-2of3.example.yaml](trustees-2of3.example.yaml) as the shape. It
must contain three trustees, `mode: threshold`, `threshold: 2`, three distinct
`public_key_file` paths, and no placeholder. Validate before committing:

```bash
python tests/contract/authority/root_trustees_validator.py \
  --trustees root/trustees.yaml --repo .
```

The validator checks schema, threshold, distinct ids/keys/fingerprints, public
key file existence, and fingerprint matches. It reads public keys only. Replace
`root/trustees.yaml` in one C0 change only after the three public keys and
fingerprints are independently verified.

## 4. Build and sign the RootManifest

The new root is a new deployment, not a rotation of the old root:

- new deployment id;
- `previous: null` (new deployment genesis);
- profile `standard`;
- three root keys, threshold 2;
- policy/spec/gate/verifier/merger/ledger/checkpoint roles as designed;
- expiry/checkpoint, successor, revocation fields.

The C0-C manifest/root manifest signing tooling is a **P2 implementation
prerequisite**. Do not fake a 2-of-3 signature with three copies of one key or
with a single cosign signature.

## 5. Sign trust policy and publish the fingerprint

Sign `root/trust-policy.json` with two distinct root trustees and verify both
signatures. Publish the new fingerprint through an out-of-band channel:

- signed release/Git tag/offline bundle; and
- the consumer's own expected-root pin.

A repository-only fingerprint is not an external anchor.

## 6. Retire the old root and re-adopt consumers

- Publish a retirement notice for `root-2026-01`; keep its public artifact and
  history, but never sign new authority with it.
- Publish the new deployment fingerprint and an external establishment/retirement
  record; state the residual risk explicitly.
- Require each consumer to **explicitly re-adopt** the new fingerprint. A
  consumer that sees a root change without an explicit re-adoption must fail
  closed.
- Invalidate/re-verify any in-flight permits/approvals from the old epoch.

## 7. Enable C0 root approval

After the new root is live:

1. required `change-harness/verdict` (including docs-only coverage);
2. per-change root threshold + two C0-scoped seat proofs;
3. C0-C manifest and lock split;
4. root rotation/loss drill;
5. remove the ADR 0037 bootstrap claim.

Until all five are done, the new root is provisioned but C0 enforcement is not
live.

## 8. Acceptance

- Three distinct root public keys; threshold 2; no key reused.
- No private key/passphrase in the repository, CI, logs, or agent context.
- New fingerprint is externally pinned; consumers require explicit re-adoption.
- The old fingerprint is retired, not silently reused.
- A new root without old threshold or external establishment is rejected by
  policy/review.
- 1-of-1 cannot process C0-critical.
- Required verdict and per-change C0 approval are exercised before any "live
  root" claim.
