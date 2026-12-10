# TUF, Tekton Chains, and Witness teardown — 2026-12-10

Status: point-in-time research for ADR 0046–0048. Sources were cloned and read;
local trials are recorded below. No product code changed.

## Sources

| Source | Version | Commit | License | Trial |
|---|---|---|---|---|
| TUF specification | v1.0.37 | `e2bc7d8` | No license file in spec repo; specification text is publicly published | Read roles/metadata/rotation/client workflow |
| python-tuf | v7.0.1 | `e7cfe11` | MIT OR Apache-2.0 | Ran the reference `manual_repo/basic_repo.py`; inspected threshold/rotation metadata |
| Tekton Chains | v0.30.0 | `e9cd81a1` | Apache-2.0 | Code/CRD/docs only; no Kubernetes/kind available |
| in-toto Witness | v0.12.0 | `1eaafd5` | Apache-2.0 | Local `witness run`, policy sign/verify, tamper and expired-policy negative tests |

Environment: Linux x86_64, Python 3.12, no Kubernetes/kind/kubectl, no Docker
daemon during this trial. Tekton Chains was therefore not deployed.

## TUF

### Design worth studying

TUF separates four top-level roles with independent keys and thresholds:

- **Root** delegates trust for all top-level roles and itself; it is the offline
  root of trust. Keys must be kept offline; a threshold compromise requires
  out-of-band recovery.
- **Targets** signs the list of trusted targets and can delegate partial trust.
- **Snapshot** signs the set of targets metadata versions and prevents
  mix-and-match attacks.
- **Timestamp** signs a fresh statement over the snapshot hash; it is online
  and short-lived, and protects against rollback/replay/freeze.

Root metadata carries `spec_version`, `version`, `expires`, `consistent_snapshot`,
a `keys` map, and per-role `keyids`/`threshold`. Clients pin a trusted root and
update it incrementally. Root rotation requires the new root to be signed by a
threshold of the old root **and** a threshold of the new root, establishing
continuity. Revocation is removing a key from the role; expiry bounds freeze
attacks; version monotonicity and snapshot/timestamp prevent rollback and
mix-and-match. Consistent snapshots keep a reader on one immutable metadata set.

### Local trial

The python-tuf `manual_repo/basic_repo.py` example was run with
`tuf==7.0.1` and `cryptography`:

```bash
python examples/manual_repo/basic_repo.py
```

It generated `1.root.json` (threshold 2, two root keys, two signatures) and
`2.root.json` after rotating one root key (threshold 2, one revoked key, one new
key, three signatures). Verification:

```text
v2 against v1 OK
v2 self OK
v1 threshold 2 keys 2 sigs 2
v2 threshold 2 keys 2 sigs 3
v1 keyids revoked in v2: [...]
v2 new keys: [...]
```

This confirms the two-sided rotation rule and threshold accounting. Freeze,
rollback, and consistent-snapshot client behavior were read from the spec, not
exercised end to end with `ngclient`.

### Borrow / avoid

**Borrow the model:** root metadata with role thresholds, version/expiry,
two-sided root rotation, revocation by key removal, freeze/rollback defenses,
and an offline root. **Do not claim TUF snapshot/targets/consistent-snapshot
protection:** Change Harness v0.1 does not implement a snapshot/targets role;
cross-artifact mix-and-match is handled by epoch + policy/evidence digests, and
the residual risk is stated.

**Do not adopt TUF as a runtime dependency** for v0.1: Change Harness needs a
small RootManifest and checkpoint discipline, not a package-update framework.
If a TUF-backed root is later desired, it must pass the upstream pin/license/
conformance gates.

## Tekton Chains

### Design worth studying

Chains is a controller that observes completed `TaskRun`/`PipelineRun` objects,
takes a snapshot, formats a payload (in-toto or SLSA v1), signs it, and stores
the signed payload. It never trusts the workload to format its own provenance.

Provenance shape (SLSA v1):

- `subject`: output artifacts/images with digest.
- `buildDefinition.buildType`: the Chains build type URI.
- `buildDefinition.externalParameters`: the run spec.
- `buildDefinition.internalParameters`: feature flags and platform context.
- `buildDefinition.resolvedDependencies`: Git commit, OCI images, inputs.
- `runDetails.builder.id`: the builder identity.
- `runDetails.metadata`: invocation ID, start/finish time.
- `runDetails.byproducts`: results/logs descriptors.

Input/output discovery uses explicit type hints (`CHAINS-GIT_URL`/
`CHAINS-GIT_COMMIT`, `*ARTIFACT_INPUTS`, `*ARTIFACT_OUTPUTS`), and the commit
digest must be precise, not a branch/tag. Signing supports x509, cosign, KMS, and
keyless Fulcio; storage supports Tekton annotations, OCI (DSSE or Sigstore
bundle), GCS, docstore, Grafeas, Pub/Sub, and Archivista; transparency can post
to Rekor. OCI DSSE vs Sigstore bundle changes the storage layout (`.att` tags vs
OCI 1.1 Referrers).

### Trial

No local deployment: Kubernetes/kind/kubectl were unavailable and the plan
explicitly allowed code/CRD/docs-first for Chains. Read:
`docs/slsa-provenance.md`, `docs/signing.md`, `docs/config.md`,
`docs/oci-encoding-format.md`, `pkg/chains/formats/slsa/**`, and
`pkg/chains/signing|storage/**`.

### Borrow / avoid

**Borrow:** observe-the-run model; explicit input/output type hints; SLSA v1
buildDefinition/runDetails; builder identity; precise digest inputs; signing and
storage as separate ports; DSSE/Sigstore bundle storage; optional transparency.

**Avoid:** a Kubernetes/Tekton dependency; format selection per workload;
untyped result discovery. Change Harness should emit the same provenance shape
from its own trusted runner, not run Chains.

## in-toto Witness

### Design worth studying

Witness wraps a command, runs attestors (environment, git, material,
command-run, product, SBOM, SARIF, secrets, etc.), compiles an in-toto
attestation collection, wraps it in DSSE, signs it, and can upload it to
Archivista. Verification evaluates a signed policy:

1. verify collection signatures against policy public keys/X.509 roots;
2. map each signer to a trusted functionary for the step;
3. verify optional timestamp authority;
4. verify materials/products consistency across steps (`artifactsFrom`);
5. evaluate embedded Rego policies (a `deny` set fails the step).

The policy is itself a DSSE-signed document with `expires`, `roots`,
`publickeys`, `steps`, `functionaries`, `attestations`, and
`timestampauthorities`. An expired policy always fails.

### Local trial

`witness v0.12.0-afeb5a1` was downloaded from the release. In a temp Git repo:

```bash
openssl genpkey -algorithm ed25519 -outform PEM -out testkey.pem
openssl pkey -in testkey.pem -pubout > testpub.pem
witness run --step build -o test-att.json \
  --signer-file-key-path testkey.pem -- sh -c 'echo hello > artifact.txt'
```

The collection was a DSSE envelope with predicate type
`https://witness.testifysec.com/attestation-collection/v0.1` and attestations
for environment, git, material, command-run, and product. A policy with the
public-key functionary and no Rego rules was signed and verified:

```text
Verification succeeded
```

Negative tests:

- tampering with `artifact.txt` -> `witness verify` exit 1;
- an expired policy -> exit 1 with "policy expired".

This confirms the signature -> functionary -> artifact consistency -> policy
order and the fail-closed behavior. Keyless/SPIFFE and Archivista were not
exercised.

### Borrow / avoid

**Borrow:** attestation collection, signed evidence policy, functionary
mapping, artifact consistency, Rego `deny`, expiry, and a
signature/consistency/policy verification order. **Do not claim `artifactsFrom`
/ step-graph support:** Change Harness v0.1 uses per-item subject binding and
stages, not a Witness step graph.

**Avoid:** treating Witness as the authority or vendoring its CLI. Change
Harness should define an EvidenceCollection/EvidencePolicy contract and consume
Witness-style collections as input, with its own permit/ledger authority.

## Cross-cutting conclusions

- **Root is a metadata lifecycle, not just a key.** TUF supplies the missing
  vocabulary: thresholds, version/expiry, two-sided rotation, revocation,
  freeze/rollback, consistent snapshots.
- **Verifier provenance is the missing self-proof.** Tekton Chains shows how to
  bind builder identity, inputs, outputs, invocation, and storage without
  trusting the workload.
- **Evidence collection needs a policy, not a pile of receipts.** Witness shows
  the functionary/collection/Rego/expiry verification order and fail-closed
  behavior.
- None of the three is a merge-authorization layer. They are inputs to
  Change Harness's exact-tree permit/ledger design, not substitutes.

## Limits

- Tekton Chains was not deployed; no Kubernetes/kind.
- TUF freeze/rollback and consistent-snapshot client behavior were not exercised
  end to end.
- Witness keyless/SPIFFE, timestamp authorities, and Archivista were not
  exercised.
- This teardown does not approve a runtime dependency. Any future adoption needs
  the upstream pin, license, conformance, and fallback gates.
