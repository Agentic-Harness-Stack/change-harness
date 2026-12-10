# Root handoff: OPA bundle and seat registry

This checklist is **root-only**. Agents must not hold or read the root private
keys, and must not mark these steps complete without the signed artifacts.

## 1. Signed OPA bundle

The shadow is already 50/50 on the parity corpus; `scripts/ops/opa_bundle.py` builds,
signs, and verifies a bundle. The Python classifier remains the authority until
this artifact is reviewed and the switch is deliberate.

```bash
# Build (any operator can do this; CI does it too)
python3 scripts/ops/opa_bundle.py build \
  --opa /path/to/opa \
  --out /tmp/policy-bundle.tar.gz \
  --revision "$(git rev-parse HEAD)"

# Sign on the root machine; never pass the key to an agent
COSIGN_PASSWORD='...' python3 scripts/ops/opa_bundle.py sign \
  --cosign /path/to/cosign \
  --key /root/keys/opa-bundle.key \
  --bundle /tmp/policy-bundle.tar.gz \
  --out /tmp/policy-bundle.tar.gz.bundle

# Verify with the public key
python3 scripts/ops/opa_bundle.py verify \
  --cosign /path/to/cosign \
  --key /root/keys/opa-bundle.pub \
  --bundle /tmp/policy-bundle.tar.gz \
  --signature /tmp/policy-bundle.tar.gz.bundle
```

Record the bundle SHA-256, signature digest, key id, OPA version, and revision.
The switch and rollback are a separate C0 change; do not enable authority from
this handoff alone.

## 2. Root-signed seat registry

```bash
# Candidate from public keys + roster; no private material
python3 scripts/root_registry.py \
  --keys-dir keys \
  --roster roster.json \
  --out root/seat-registry.candidate.json

# Sign offline
PYTHONPATH=src python3 scripts/root_sign_registry.py \
  --registry root/seat-registry.candidate.json \
  --key /root/keys/seat-registry.key \
  --key-id "$(sha256sum /root/keys/seat-registry.pub | cut -d' ' -f1)" \
  --out root/seat-registry.json

# Verify the envelope and the bindings
PYTHONPATH=src python3 scripts/root_sign_registry.py \
  --registry root/seat-registry.json \
  --verify \
  --public-key /root/keys/seat-registry.pub \
  --known-key-id "$(sha256sum /root/keys/seat-registry.pub | cut -d' ' -f1)"

PYTHONPATH=src python3 -c \
  "from change_harness.registry import load_seat_registry; load_seat_registry('root/seat-registry.json')"
```

Then run the read-only canary doctor:

```bash
python3 scripts/r1_doctor.py \
  --deployment <deployment> \
  --config change-harness.yaml \
  --profile profiles/doc-harness.r1.example.json \
  --registry root/seat-registry.json \
  --keys-dir keys \
  --hidden-tests hidden_tests
```

A missing signature, stale digest, missing per-agent key, or fewer than two
independent seats is a blocker; `r1_doctor.py` reports the exact reason.

## 3. Key custody and rollback

- Root keys stay offline; agents receive only public keys and short-lived
  delegated grants.
- Record key ids, registry version/epoch, bundle digest, and expiry.
- Revoke/rotate by publishing a new signed registry/bundle; keep the previous
  known-good artifact for rollback.
- Do not relax `r1_doctor.py` or the quorum checks to make a canary pass.

## 4. What this unblocks

- OPA authority switch and rollback rehearsal.
- R1 live reviewer quorum with root-signed seats and per-agent attestations.
- The remaining GitHub attestation flag, dependency-review, and Grype decisions
  are external-plan/product choices, not root-key work.
