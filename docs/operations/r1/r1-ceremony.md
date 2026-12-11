# R1 ceremony: from zero to a live seat registry

Status: runnable. This is the **high-assurance/offline** root path: the only step
that needs the offline root key, and two commands for the key holder. Managed
root custody (ADR 0010) is withdrawn; a separate OS principal/VM/TPM or external
signer is target convenience and never places root material in the local agent
account (ADR 0042). Everything before it runs
anywhere; everything after it is ordinary CI.

The registry binds each reviewer seat to one public key. Without a root signature it
is a document; with one it is authority. R1 stays blocked until the signed
registry is pinned.

## 0. Rehearse with throwaway keys

Before touching the offline key, prove this machine's cosign produces what the gate
accepts:

```bash
python3 /path/to/change-harness/scripts/ceremony_dryrun.py
```

It generates a throwaway root and two reviewer keys in a temporary directory,
builds and signs a registry, signs two attestations over the exact bytes the gate
verifies, runs the quorum verdict, prints the result, and deletes everything. It
never reads a real key and writes nothing outside that directory. If it fails, the
real ceremony will fail the same way; fix that first.

The `ceremony-dryrun` CI job runs the same rehearsal with the pinned cosign on
the configured push trigger, so a cosign upgrade that breaks the path is caught before an
operator reaches step 4.

## 1. Collect public keys (agent side)

Each agent, in its own environment, generates a key pair and keeps the private
half:

```bash
cosign generate-key-pair --output-key-prefix /secure/agents/kilo
```

Copy only `kilo.pub` into a staging directory, one file per agent:

```text
agent-keys/
  kilo.pub
  workbuddy.pub
```

Prove each pair before shipping the key (`docs/operations/root/root-registry.md`):

```bash
python3 /path/to/change-harness/scripts/agent_key_check.py \
  --public-key agent-keys/kilo.pub --payload check.txt --signature check.sig
```

Exit 0 prints the key id that will appear in the registry.

## 2. Write the roster

Copy `root/seat-roster.example.json` to a working file and give every reviewer its
seat and identity. Every field is required; two agents must not share a key id,
and a seat may hold only one principal per agent.

## 3. Build the unsigned registry

```bash
python3 /path/to/change-harness/scripts/root_registry.py \
  --keys-dir agent-keys \
  --roster roster.json \
  --out root/seat-registry.unsigned.json
```

The tool refuses a missing key, an orphan key, or a duplicate key id.

## 4. Sign it where the key lives (root holder only)

```powershell
$env:COSIGN_PASSWORD = Read-Host "cosign key password"
python scripts/root_sign_registry.py `
  --registry root/seat-registry.unsigned.json `
  --key <offline>/cosign-root.key `
  --key-id root-2026-01 `
  --out root/seat-registry.json
Remove-Item Env:COSIGN_PASSWORD
```

The tool never reads the private key itself; cosign signs the registry's canonical
bytes and the tool writes the envelope (`key_id`, base64 `payload`, hex `digest`,
base64 `value`). The registry digest is unchanged by signing.

`tests/integration/r1/test_r1_ceremony_end_to_end.py` exercises this whole path with injected
signers: real public-key files, the same envelope, the same verifier, and two
attestations that satisfy quorum through `check_admission_inputs`. If it passes,
the format is consistent before any offline step runs.

## 5. Verify with the public key

```bash
python3 /path/to/change-harness/scripts/root_sign_registry.py \
  --registry root/seat-registry.json \
  --verify \
  --public-key root/trustees.public.pem
```

Exit 0 prints `digest`, `version`, `epoch`, `signature_key_id`, and the bound key
ids. Exit 1 means the signature or envelope is wrong; exit 2 means the file is
unreadable.

## 6. Pin the digest and turn on R1

Pin the registry through the current detached signature/public-key-digest gate
(not a `seat_registry_digest` field in `root/trust-policy.json`), and commit the
signed registry and any required pin change together. The gate refuses a
registry whose signature or key binding is not valid.

Then open a tests-only pull request. It should reach `verdict: success` with one
registered reviewer attestation and merge without a human click. If it does not, the
`Common failures` table in `docs/operations/r1/r1-readiness.md` names the refusal.

## What this does not do

The registry contains reviewer seats only. It does not record author or fixer identity, and self-review prevention is not an admission property; a deployment that needs that separation must add a separate org policy (ADR 0009).

`workbuddy` and any other chat-only reviewer cannot hold a key or sign on demand,
so it stays advisory. A reviewer joins quorum only when it can run
`scripts/agent_attest.py` in an environment that keeps its key.
