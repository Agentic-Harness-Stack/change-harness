# Repository layout boundaries

Change Harness uses directory boundaries to make authority visible. This note records the
first layout slice; ADR 0001 remains the long-term target.

| Path | Role | Owner / risk |
|---|---|---|
| `src/change_harness/` | Installable package, CLI, verifier, and application code. | Product source; C0 modules are listed explicitly in policy. |
| `gate/hidden/` | Main-controlled hidden oracle executed by the verdict workflow against the PR head. | C0; never PR-editable `tests/`. |
| `gate/github/` | Production Node merge gate, its package manifest, and its tests. | C0; pinned by `root/gates.lock`. |
| `scripts/` | Pinned CI, gate, and root entrypoints. The flat layout is temporary until behavior extraction lands. | C0. |
| `tools/` | Developer and adopter utilities such as `r1` and `gh_aw`. Production gate code must not live here. | Non-gate workspace. |
| `tests/` | PR-editable unit, contract, integration, and workflow tests. | R1; never the hidden oracle. |
| `spec/` | Machine-readable contracts and conformance fixtures. | C0. |
| `root/` | Root-owned trust anchors, authority, policy, and gate pins. | C0. |

## Rules

- The hidden oracle is a gate control, not an ordinary test suite. It lives under `gate/hidden/`
  so `unittest discover -s tests` cannot include it.
- Gate files under `gate/**` are pinned. Do not add documentation or unpinned files there;
  put boundary notes in `docs/`.
- Moving gate files, editing the verdict workflow, and regenerating `root/gates.lock` must land
  in one change. A split change leaves the gate pin stale.
- `scripts/{ci,ops/root,dev}` and `tests/{unit,contract,integration,...}` are later destinations,
  not empty placeholders. Create each directory only when a real target moves there.
