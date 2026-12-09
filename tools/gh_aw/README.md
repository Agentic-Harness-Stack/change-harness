# gh-aw tools

- `check_workflow.py`: static, dependency-free guard for keyless gh-aw reviewer
  sources and the main-controlled attestation template.
- It is intentionally not a YAML parser; it fails closed on merge/PR-write/
  APPROVE/PR-head/secrets/write permissions/check-name takeover.
- `scripts/ops/gh_aw/attest.py`: reference main-controlled signer helper. It
  validates an untrusted reviewer claim, checks subject/run/lock inputs, and
  signs a deterministic DSSE attestation with an ephemeral test key. The signer
  moved out of `tools/` because it produces the review attestation the gate
  consumes; `tools/` keeps only the read-only workflow check.
- `scripts/ops/gh_aw/attest.py` refuses production key names, PEM/cosign key
  material, and keys under `root/`; it never uses the network, merges, writes a
  pull request, or approves.
- Neither tool installs or compiles gh-aw. C0/root approval is required before
  using gh-aw in a gate path.
