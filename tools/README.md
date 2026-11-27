# Tools

`tools/` contains developer and operator utilities. It is not a home for gate
code, and nothing here is allowed to authorize a merge.

| Directory | Meaning |
|---|---|
| `r1/` | **R1 risk-class admission tooling**: root-signed seat registry, per-agent keys, attestations, and the one-command R1 end-to-end proof. R1 means the tests-only automated-merge risk class, not "release 1" or "round 1". |
| `gh_aw/` | Phase 0 helpers for the gh-aw reviewer integration: a static workflow guard and a reference attestation signer. gh-aw is an execution substrate, not an admission authority. |

These tools deliberately live outside `scripts/` so that adding them does not
require a `GATE_SCRIPT_FILES` update and a root-owned `root/gates.lock`
regeneration. Do not copy gate-critical tools into or out of `scripts/` without
that ceremony.

`check_encoding.py` is the repository-wide UTF-8 BOM guard (issue #319). Run
`python3 tools/check_encoding.py --root .` before pushing. It fails closed on
any BOM that is not a declared, documented exception; the exception set is
technical debt to shrink, not an allowlist to grow. The declared baseline
lives in [`.editorconfig`](../.editorconfig) and
[`.gitattributes`](../.gitattributes).

`live_pins.py` is a **read-only** preflight for the two live pins in
`root/gates.lock`. Both digests are computed over the file sets
`GATE_SCRIPT_FILES` / `GATE_WORKFLOW_FILES`, so a pin that is correct on a PR
branch goes stale when another change to a pinned file lands first, even when
`root/gates.lock` merges without a textual conflict. Run it on the **final
merged tree** (a detached worktree holding `main` plus every PR you intend to
land) before merging:

```bash
python3 tools/live_pins.py --root . --json            # current tree
python3 tools/live_pins.py --root /tmp/merged --json  # simulated merge tree
python3 tools/live_pins.py --list-inputs --json        # which paths are pinned
```

It exits `1` on drift and prints the exact digests to write back; it never
writes and never authorizes a merge. See the "Pins are live bindings" rules in
[`docs/design/repository-layout.md`](../docs/design/repository-layout.md).

See:

- [`r1/README.md`](r1/README.md)
- [`gh_aw/README.md`](gh_aw/README.md)
- [`../docs/operations/r1-root-agent.md`](../docs/operations/r1-root-agent.md)
- [`../docs/design/gh-aw-integration.md`](../docs/design/gh-aw-integration.md)
