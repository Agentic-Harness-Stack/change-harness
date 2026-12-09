# R1 admission tools

**R1 is a risk class**: tests-only changes may be admitted with one registered
reviewer plus hidden/verification evidence. It is not "release 1" or "round 1".
The full narrative is in
[`docs/operations/r1/r1-root-agent.md`](../../../docs/operations/r1/r1-root-agent.md).

These tools build and prove the R1 root path without production keys:

| File | Purpose |
|---|---|
| `agent_keygen.py` | Generate per-seat cosign-compatible encrypted ECDSA P-256 key pairs outside the repository. Private keys never enter the repo. |
| `node_keys.py` | Ephemeral ECDSA keys plus a Node-backed signing/verification port used by the test path. |
| `sign_registry.py` | Sign or verify a `change-harness/seat-registry/v0.1` candidate through an injected signer. |
| `r1_e2e.py` | One-command proof: ephemeral root and two agent keys, signed registry, two DSSE attestations, quorum verification, and fail-closed negative cases. |

Run the proof:

```bash
python scripts/ops/r1/r1_e2e.py
```

Exit `0` means every positive and negative case held. `--keep` leaves the
ephemeral artifacts in a printed temp directory for inspection. The command
uses no network, no production key, and no repository secret.

Production root signing stays offline on the root host. These operator tools
are pinned in `GATE_SCRIPT_FILES`; a change here moves `root/gates.lock` (C0)
and needs the root/pin regeneration ceremony.
