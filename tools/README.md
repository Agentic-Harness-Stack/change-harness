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

`check_docs_integrity.py` is a **read-only** ratchet over three documentation
structure smells that link checking does not cover: loose files directly under
`docs/`, the same Markdown basename in two docs directories, and `evidence`
entries in `docs/plan.json` that name missing repository paths. It also reports
unreferenced Markdown as information only (many ADRs are legitimately
standalone). The declared baseline is technical debt to shrink, not an
allowlist to grow: a new loose file, a new duplicate name or a new dangling
plan reference exits `1`, and so does silently deleting a declared file (the
baseline must then be tightened in the tool itself).

`docs/plan.json`'s `evidence` arrays are deliberately mixed: a tag, a PR
number or a retired-snapshot note is descriptive text, while a repository path
must resolve to a file that exists at HEAD. The two 2026-11-22 review snapshots
were removed from HEAD by the authors and are now recorded as descriptive
notes that keep the exact filename and point at the catalogue in
[`docs/reports/README.md`](../docs/reports/README.md). Never turn a retired
snapshot back into a path. The plan-reference baseline is now **empty** (zero
tolerance), and the detector also normalises `./` prefixes and `#fragment`
suffixes, so no dangling evidence reference can be smuggled in.

```bash
python3 tools/check_docs_integrity.py --root .                # human report
python3 tools/check_docs_integrity.py --root . --json          # machine report
python3 tools/check_docs_integrity.py --list-baseline --json  # declared debt
```

`tests/test_docs_layout.py` owns relative Markdown link resolution; this tool
deliberately does not duplicate that check.

See:

- [`r1/README.md`](r1/README.md)
- [`gh_aw/README.md`](gh_aw/README.md)
- [`../docs/operations/r1-root-agent.md`](../docs/operations/r1-root-agent.md)
- [`../docs/design/gh-aw-integration.md`](../docs/design/gh-aw-integration.md)
