# C0-Critical manifest and lock split (target design)

Status: **target design**, 2026-12-13. This page specifies the P2 C0-C manifest
and the split between the root C0 lock and the non-root R2 integrity lock. The
validation module `src/change_harness/root/c0_manifest.py` exists and is pinned,
but it is not wired, no root-signed manifest exists, and `root/gates.lock`
remains the conservative monolith.

The authority model is [C0 definition](c0-definition.md). This page must not
redefine C0; it defines how C0-C is enumerated and how pinning stops implying
authority.

## 1. Goals

- Enumerate **C0-C** by a root-signed, exact file/hash manifest.
- Keep C0-C small: root trust, C0 invariants, verifier kernel, merge actuator,
  hidden oracle.
- Make R2 pin updates independent of root authority.
- Make a missing, stale, or inconsistent manifest fail closed.
- C0-S is not in the C0-C manifest; its policy/schema changes use the
  profile-selected C0 approval path (`single-owner` owner-signed root approval
  via verdict; `multi-custodian` per-change root + two C0-scoped seats).

## 2. Manifest shape

The target is a canonical JSON document (a YAML rendering may be accepted but
must serialize to the same canonical JSON). In the `multi-custodian` profile C0 is never a 1-of-1 profile; the
example uses Standard 2-of-3 and Basic cannot process C0:

```json
{
  "schema": "change-harness/c0-critical-manifest/v0.1",
  "repo": "owner/name",
  "epoch": 7,
  "created_at": "2026-12-13T00:00:00Z",
  "root_fingerprint": "sha256:<root-key-fingerprint>",
  "policy_digest": "sha256:<canonical-policy-envelope>",
  "root_threshold": {"threshold": 2, "key_ids": ["root-2026-01", "root-2026-02", "root-2026-03"]},
  "kernel": {
    "id": "change-harness-verifier",
    "entrypoint": "gate/github/check_run.mjs",
    "paths": [
      {"path": "src/change_harness/verification/verify.py", "sha256": "..."}
    ]
  },
  "merge_actuator": {
    "kind": "github-app-check",
    "app_id": 12345,
    "check_name": "change-harness/verdict",
    "required": true
  },
  "hidden_oracle": {
    "runner": "self-hosted-or-github-hosted-id",
    "image_digest": "sha256:<runner-image>",
    "tests_digest": "sha256:<hidden-test-closure>"
  },
  "c0_paths": [
    {"path": "root/trust-policy.json", "kind": "root", "sha256": "..."}
  ],
  "signature": {
    "bundle": "root/c0.lock.bundle",
    "payload_digest": "sha256:<canonical-manifest-without-signature>"
  }
}
```

Required fields and invariants:

- `schema` is exact; unknown schema versions fail closed.
- `repo` matches the checkout origin.
- `epoch` is monotonic and matches the root manifest/revocation counter.
- `root_fingerprint` matches the root trust anchor in force.
- `policy_digest` binds the C0-S/C0-C invariant envelope, not a mutable R2 pin.
- `root_threshold` is the target root threshold; the per-change C0Approval
  still carries the actual threshold proof.
- `kernel.paths` is the exact verifier-kernel closure; no unlisted kernel file
  may execute.
- `merge_actuator` binds the App id/check name/required flag; a workflow cannot
  substitute a different actuator.
- `hidden_oracle` binds the runner image and test closure that produce the
  authoritative green result.
- `c0_paths` is sorted, unique, and contains exact hashes. `kind` is one of
  `root`, `invariant`, `kernel`, `merge`, `oracle`.
- `signature` is a root-threshold bundle over the canonical payload without
  `signature`; a singleton/root-only approval is invalid for the
  `multi-custodian` profile, which requires real independent custodians.

C0-S policy/schema paths are **not** in `c0_paths`. They are governed by the
C0-S per-change approval path and the root-signed policy envelope.

## 3. Lock split

Target files:

- `root/c0.lock` — root-signed C0-C manifest plus its bundle.
- `gate/r2.lock` — non-root R2 integrity manifest (location may change; it
  must not be under `root/`).

Rules:

- Changing a `c0_paths` file or kernel/merge/oracle identity requires a new
  root-signed manifest and C0-C approval.
- Changing an R2 artifact updates `gate/r2.lock`; it is R2 and does not require
  root or a C0 approval.
- `gate/r2.lock` must never contain a C0-C path; a check fails if it does.
- `root/c0.lock` must not contain R2 product/gate adapter paths; a check fails
  if it does.
- A missing `root/c0.lock` means the conservative legacy `root/gates.lock`
  remains in force; it is not an empty C0 set.

## 4. Verification order

For a candidate change, the kernel must:

1. Load `root/c0.lock`; verify root threshold/signature, `repo`, `epoch`,
   `root_fingerprint`, `policy_digest`.
2. Verify every `c0_paths` hash exists and matches the candidate tree.
3. Verify the candidate tree did not add/remove a kernel/merge/oracle path
   without the manifest change.
4. Verify the merge actuator is the required App/check/ruleset binding.
5. Verify the hidden oracle runner/test digest.
6. Verify the per-change C0Approval: root threshold + two distinct C0-scoped
   seats (at least one verified independent/security), same candidate/policy/
   epoch/C0-path/evidence, nonce, TTL, revocation.
7. If any check fails, deny. A missing manifest is the legacy mode, never a
   pass for a C0-C path.

## 5. Update flows

### C0-C change

```text
change C0-C path
  -> compute new manifest hashes
  -> C0Approval: root threshold + two C0-scoped seats (one verified independent/security)
  -> sign root/c0.lock
  -> update root/c0.lock
  -> verify
```

### C0-S change

```text
change policy/schema/verifier config
  -> C0Approval: root threshold + two C0-scoped seats (one verified independent/security)
  -> verify invariant envelope (no C0-C expansion, no default-risk lowering)
  -> update policy/schema
  -> no C0-C manifest rewrite
```

### R2 change

```text
change gate adapter/tool/test/build input
  -> update gate/r2.lock
  -> normal R2 review/checks
  -> no root/c0.lock change
```

## 6. Migration

1. Present this design and the root ceremony checklist to the owner.
2. Add a read-only preview that lists proposed `c0_paths` and `r2_paths`; do not
   write `root/c0.lock`.
3. Run the root ceremony offline; commit public keys/signed manifest only.
4. Land dual-lock: legacy `root/gates.lock` + preview `root/c0.lock`; CI
   compares and fails closed on mismatch.
5. Cut over: `root/c0.lock` authoritative; `gate/r2.lock` used for R2.
6. Remove the legacy pin path only after a full release cycle and rollback
   rehearsal.

## 7. Acceptance

- A manifest validates against the fields/invariants above.
- Every C0-C path has exactly one hash; no R2 path is present.
- A missing/invalid/stale manifest fails closed.
- C0-C without root threshold + two C0-scoped seats (one verified independent/security) fails.
- R2 lock changes do not require root or a C0 approval.
- A C0-C path cannot be moved into R2 lock.
- The merge actuator and hidden oracle identities are bound and checked.
- Rollback to `root/gates.lock` is tested before cutover.

## 8. Read-only preview

The current candidate split can be inspected without writing authority:

```bash
PYTHONPATH=src python3 tests/contract/authority/c0_manifest_preview.py
PYTHONPATH=src python3 tests/contract/authority/c0_manifest_preview.py --json
```

The preview:

- lists exact candidate C0-C files (root authority, merge/verdict actuators,
  gate kernel, hidden oracle, verifier kernel and trusted entrypoints) with
  sha256 values;
- lists candidate C0-S policy/schema data;
- excludes root READMEs/examples, ordinary tests, CI-only workflows and product
  paths from C0-C;
- fails the contract test if scopes overlap or a candidate is missing;
- explicitly says it is not root-signed and not authority.

At the 2026-12-13 snapshot the preview yields 43 C0-C and 54 C0-S candidates
with no overlap and no missing candidates. These are candidate counts, not an
approved manifest.

The preview is a design aid, not a manifest. It must not be copied into
`root/c0.lock` without the root ceremony and the C0Approval path.

## 9. Implementation status (2026-12-17)

- `src/change_harness/root/c0_manifest.py` validates the target schema,
  threshold >=2, kernel/merge/oracle binding, path hashes and signature via an
  injected verifier; file loading is fail-closed on missing/invalid JSON.
- `src/change_harness/root/c0_lock.py` provides read-only dual-lock validation
  (legacy when root/c0.lock is absent; split mode validates the C0 manifest and
  rejects R2 overlap).
- No root-signed C0-C manifest, `root/c0.lock`, R2 lock or live wiring exists.
- Unit tests cover valid/path hash/missing/threshold/signature/kernel failures.

## 10. Open decisions

- Exact kernel boundary and entrypoint.
- Hidden oracle runner/image ownership.
- R2 lock location and signing/update owner.
- Root threshold for `multi-custodian` C0: 2-of-3 minimum; Basic/1-of-1 cannot
  process that profile. `single-owner` uses explicit owner-signed root approval
  and makes no separation claim.
- Whether C0-S policy/schema can share the C0-C manifest transaction or must
  be a separate policy envelope.

Until those are decided, this page is a design target, not an implementation
claim.
