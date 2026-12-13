# Permit Signing and Consumption

> Current implementation notes for the local signing/consumption path. Production
> key custody, signed ledger events, and the required verdict check are target;
> see Residual limits.

## Model

Evidence and permits use separate signing keys:

| Key | Signs |
|---|---|
| evidence key | EvidenceBundle |
| permit key | MergePermit |
| root key | trust policy, C0; revocation is an unsigned digest-bound record |

The permit signature is **detached**: the permit JSON is signed as a blob, and the cosign bundle is stored next to it. `signatures` in the permit may be empty; the detached bundle is the signature.

## Trust pinning

For a PASS, the signing path needs:

```text
--public-key PATH --public-key-digest sha256:<pem-file-digest>
--permit-public-key PATH --permit-public-key-digest sha256:<pem-file-digest>
```

The workflow path reads the digests from `root/gates.lock`. The local CLI path accepts caller-supplied key files and digests and only checks that the key file matches the supplied digest; it does **not** compare the digest to `gates.lock`. `ch verify` accepts missing keys and returns `INCOMPLETE`/exit 3; `ch consume` requires all four key arguments. Treat local CLI keys as operator-supplied trust, not root-pinned trust.

## TOCTOU

The CLI reads the bundle and permit bytes once, parses those bytes, and passes the same bytes to cosign via a temporary file. It does not re-read the files between structural verification and signature verification.

## Consumption

`ch consume` verifies before writing:

- bundle/permit structure and bindings;
- permit phase is `consumption`;
- evidence signature;
- permit signature;
- trusted key digests.

Only then does it write the single-use ledger record. A forged or unsigned permit is refused and the ledger remains empty.

## Local end-to-end

```text
permit issue
-> sign evidence with evidence key
-> sign permit with permit key
-> ch consume (verifies both, then consumes)
-> ch verify with ledger
= verdict PASS / conclusion success / exit 0
```

Negative checks:

- forged/minimal permit -> REFUSED, no ledger write;
- tampered permit -> cosign failure;
- wrong key digest -> refusal;
- missing signature bundle -> non-success;
- replay/request mismatch -> rejected.

## Residual limits

- Permit audit fields are only partly derived: `epoch`/`gate_digest` come from `root/gates.lock`, `revocation_digest` from `root/revocations.json`, and `app`/`installation` from CLI/workflow inputs; `authority_set_hash` is real for R1-R3 and legacy/placeholder for R0/C0, while issued-time `ledger_seq` remains advisory (it can be derived from a chain-verified ledger with `--ledger-events`). Ledger events have an optional Ed25519 signature and a verifier, and `scripts/receipt_issue.py` produces a bound receipt; the default live merger still needs a root-pinned ledger key, and the report is not yet chained to a receipt (D-07/G-07/D-19).
- A1 uses `--insecure-ignore-tlog=true`; there is no transparency-log audit.
- The reference repository carries committed preview evidence/permit public keys and a signed v0.1 trust policy, but it has no active root private key (ADR 0037/0040); production key custody and consumer root signing are target.
- A local Ed25519 ledger/checkpoint primitive now exists, and it is wired into `ch consume`/`ch verify`; gate events are signed only when `GH_LEDGER_SIGNING_KEY`/`GH_LEDGER_KEY_ID` are provisioned, and that key is not root-pinned yet.
- The v0.1 preview reported a required verdict and signed-report auto-merge. The live ruleset now requires only `test`, `test-311`, and `ledger-integrity`, with an `always` bypass and no `change-harness/verdict`/root-approval check (#672 closed without applying it); the required verdict remains target.

## Reviewed target: split objects (ADR 0045)

A receipt is evidence; a permit is authorization. The reviewed target keeps them
separate:

| Object | Signer | Authorizes merge? |
|---|---|---|
| EvidenceEnvelope | collector/verifier | No |
| ReviewAttestation | reviewer seat | No (quorum input) |
| ACA | collector/agent adapter | No (observation) |
| Permit | gate signer authorized by root/policy (not a per-PR root signature) | **Yes** |
| DecisionReceipt | gate (DSSE envelope) | No (records decision) |
| LandingReceipt | merger/observer (DSSE envelope; v0.1 detached is legacy) | No (records landing) |

- The permit references the evidence/ACA digest; ACA never references a permit
  (no circularity).
- The permit carries the canonical landing object: repo/change,
  base/head/candidate tree, policy digest, evidence collection + summary
  digests, verifier provenance digest, review attestations, seat-registry
  digest/version/epoch, root manifest/epoch, root checkpoint seq/digest/state, freeze_seq/digest,
  ledger checkpoint seq/digest, threshold proof, evidence/provenance expiry, landing
  group/members, nonce, expiry, and audience. The canonical schema is
  [landing authority](../admission/landing-authority.md) §1; the permit does not
  re-list fields indefinitely.
- A decision receipt uses a DSSE envelope in the target profile; signatures are
  over the DSSE PAE and never inside the payload. It is not authority. A consumer must verify the separate
  permit and ledger consumption.
- Current detached signing/consumption remains a preview until the split
  objects, candidate tree, and authoritative ledger exist.
