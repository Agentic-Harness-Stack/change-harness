# R1 root-signed registry and per-agent attestations

> **Current-state gap (2026-12-11):** the node-key/cosign path is incompatible and author self-attestation is not rejected. Do not use this runbook as a runnable R1 claim.


Status: runnable test/operator path (2026-11-25). Scope: generate ephemeral
cosign-compatible agent keys, build and root-sign a
`change-harness/seat-registry/v0.1`, produce per-agent DSSE attestations, and
verify the quorum verdict. Production root signing remains offline and manual;
this runbook does not create or move the production root key.

The authority-bearing R1 tooling lives in
[`scripts/ops/r1/`](../../../scripts/ops/r1/), the operator tree. It is pinned in
`GATE_SCRIPT_FILES`, so a change requires a root-owned `root/gates.lock`
regeneration. Read-only R1 evidence helpers stay in `tools/`.

## Prerequisites

- Python 3.11+.
- Node.js 18+ for the ephemeral test keys, unless `cosign` is installed and you
  force `--backend cosign`.
- `cosign` only for the production-style sign/verify/attest flow. The one-command
  test path uses the same key shape with Node's crypto and does not need cosign.

## One command: prove the whole path

```bash
python scripts/ops/r1/r1_e2e.py
```

Exit 0 prints a JSON report and means every case below held. Exit 1 means a case
unexpectedly passed or failed for another reason; exit 2 is an input/tooling
error. `--keep` leaves the artifacts in a printed temp directory for inspection.

The command generates a test root key and two agent keys, builds a two-seat
roster, signs the registry, creates two DSSE attestations through
`scripts/agent_attest.py`, and evaluates them through
`scripts/check_admission_inputs.py`. It then runs the negative cases.

| Case | Expected result |
|---|---|
| Valid signed registry + two independent attestations | accepted: `ok: true`, 2 principals, `attestation_keys: per-agent` |
| Unsigned registry | rejected before quorum: `seat registry signature is missing` |
| Attestation claims another seat's `key_id` | rejected: `INVALID_SIGNATURE` |
| Two principals in the same seat | rejected: `DUPLICATE_SEAT` |
| Author attests for its own change | rejected: `AUTHOR_SELF_ATTESTATION` |
| Attestation for a different head | rejected: `SUBJECT_MISMATCH` |
| One principal counted in two seats | rejected: `DUPLICATE_PRINCIPAL` |

No key is written to the repository, no network is used, and the temp directory
is deleted when the command ends. The ephemeral password is random, held in
memory, and never printed or written to disk.

## Manual operator flow

### 1. Generate keys outside the repository

Keys must live outside the repository checkout. Pick a secure directory such as
`C:\secure\r1-keys` or `/secure/r1-keys`.

PowerShell:

```powershell
# One operator-managed password file outside the repo; do not commit it.
$passwordFile = "C:\secure\r1-key-password.txt"
python scripts/ops/r1/agent_keygen.py `
  --out-dir C:\secure\r1-keys `
  --agent root `
  --agent kilo `
  --agent workbuddy `
  --password-file $passwordFile `
  --backend auto
```

POSIX shell:

```bash
# One operator-managed password file outside the repo; do not commit it.
python scripts/ops/r1/agent_keygen.py \
  --out-dir /secure/r1-keys \
  --agent root --agent kilo --agent workbuddy \
  --password-file /secure/r1-key-password.txt \
  --backend auto
```

The command prints each `key_id` (sha256 of the raw `.pub` bytes) and the key
paths. It refuses an output directory inside the repository, a non-empty
directory, an existing key file, a password shorter than 16 characters, and a
missing password source. `--password-file <path>` is the primary form shown
above; `--password-env VAR` reads an already-exported variable instead (the
default is `AGENT_KEY_PASSWORD`). A password file must be outside the
repository. Never pass a password as an argument: it is visible in the process
list.

`--backend auto` uses `cosign generate-key-pair` when cosign is installed,
otherwise Node.js. Both produce cosign-compatible material: an encrypted
private key and an SPKI PEM `.pub`. Keep `.key` files on the agent/root host and
copy only `.pub` files into the staging keys directory. The encrypted PKCS#8
private key is also readable by cosign, so `scripts/agent_attest.py` can sign
with it when cosign is installed and `COSIGN_PASSWORD` is set.

### 2. Write the roster

```json
{
  "kilo": {
    "seat": "primary_reviewer",
    "principal": "agent:kilo",
    "vendor": "vendor-a",
    "model_family": "model-a",
    "framework": "framework-a",
    "context": "ctx-a"
  },
  "workbuddy": {
    "seat": "adversarial_reviewer",
    "principal": "agent:workbuddy",
    "vendor": "vendor-b",
    "model_family": "model-b",
    "framework": "framework-b",
    "context": "ctx-b"
  }
}
```

`check_admission_inputs.py` requires distinct vendor, model family, framework,
and context across accepted seats, so two seats with identical values do not
form a quorum. Seats and principals must be unique for the registry generator.

### 3. Build the unsigned candidate registry

Stage only public keys, one file per roster agent:

```bash
mkdir -p /secure/r1-pubkeys
cp /secure/r1-keys/kilo.pub /secure/r1-keys/workbuddy.pub /secure/r1-pubkeys/
```

```bash
python scripts/root_registry.py \
  --keys-dir /secure/r1-pubkeys \
  --roster /secure/roster.json \
  --out /secure/seat-registry.unsigned.json
```

### 4. Sign the registry

Production root signing happens on the offline host that holds the root key.
Never generate or copy the production root key into CI or the agent workspace.
For a throwaway test root (as in the one-command path), pass the test key path and
its password source.

```bash
python scripts/ops/r1/sign_registry.py \
  --registry /secure/seat-registry.unsigned.json \
  --key /secure/r1-keys/root.key \
  --key-id root-test-2026-11 \
  --out /secure/seat-registry.json \
  --password-file /secure/r1-key-password.txt \
  --backend node
```

For a cosign root key, use `--backend cosign`; the tool invokes
`cosign sign-blob` and takes `COSIGN_PASSWORD` from the same
`--password-env`/`--password-file` source.

Verify with the public key only:

```bash
python scripts/ops/r1/sign_registry.py \
  --registry /secure/seat-registry.json \
  --verify \
  --public-key /secure/r1-keys/root.pub \
  --backend node
```

Exit 0 prints the registry digest, version, epoch, signature key id, and bound
key ids. Exit 1 means the signature, payload, or digest is wrong; exit 2 means
the input is unreadable.

### 5. Produce one attestation per seat

Each agent signs its own attestation with its own key and runs in its own
environment; do not copy private keys between agents.

```bash
# agent_attest.py shells out to cosign, so it needs COSIGN_PASSWORD.
export COSIGN_PASSWORD="$(cat /secure/r1-key-password.txt)"
python scripts/agent_attest.py \
  --key /secure/r1-keys/kilo.key \
  --public-key /secure/r1-keys/kilo.pub \
  --seat primary_reviewer \
  --principal agent:kilo \
  --vendor vendor-a \
  --model-family model-a \
  --framework framework-a \
  --context ctx-a \
  --change-id 42 \
  --repo owner/repo \
  --base <40-hex-base> \
  --head <40-hex-head> \
  --verdict APPROVE \
  --issued-at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --expires "$(date -u -d '+6 hours' +%Y-%m-%dT%H:%M:%SZ)" \
  --out /secure/attestations/kilo.json
unset COSIGN_PASSWORD
```

Repeat for `workbuddy` with its seat fields. Combine the DSSE envelopes into the
array the verdict tool expects:

```bash
python - <<'PY'
import json, pathlib
source = pathlib.Path("/secure/attestations")
docs = [json.loads(p.read_text(encoding="utf-8"))["envelope"] for p in source.glob("*.json")]
pathlib.Path("/secure/attestations.json").write_text(json.dumps(docs, indent=2) + "\n", encoding="utf-8")
PY
```

### 6. Validate the admission inputs

```bash
python scripts/check_admission_inputs.py \
  --seat-registry /secure/seat-registry.json \
  --attestations /secure/attestations.json \
  --repo owner/repo \
  --pr 42 \
  --base <40-hex-base> \
  --head <40-hex-head> \
  --required-seats 2 \
  --author agent:author \
  --public-key /secure/r1-keys/root.pub \
  --agent-keys-dir /secure/r1-pubkeys
```

Exit 0 is an accepted quorum verdict (it is still not merge authority by
itself). Exit 1 is a rejected quorum or subject/signature failure; exit 2 is an
input error. `--agent-keys-dir` is what makes verification per-agent: the tool
hashes every `.pub`, resolves the key bound to each `(seat, principal)`, and
rejects a missing or wrong binding instead of falling back to a shared key.

## Cleanup

Delete the ephemeral key directory when the test or agent no longer needs it:

```powershell
Remove-Item -Recurse -Force C:\secure\r1-keys
```

```bash
rm -rf /secure/r1-keys
```

The one-command test performs this automatically. Because its password exists
only in memory, a leftover `.key` file is useless after the run; do not add a
recovery path for test keys.

## Production boundary

- The production root key is offline. This tooling never generates it in CI and
  never signs a live registry as a side effect.
- Use the R1 test root only for the ephemeral proof. Do not reuse it for any
  repository or deployment.
- `r1_e2e.py` and the tests use a random password and delete the directory; they
  are not evidence that a production registry has been signed.
- Pinning the registry digest and enabling R1 remain a separate C0/root change.

## Verification

```bash
PYTHONPATH=src python -m unittest tests.integration.r1.test_r1_root_agent -v
python scripts/ops/r1/r1_e2e.py
make test
```
