# Bounded mutation audit: workspace and C0 approval

Status: reproducible bounded audit. This is **not** a whole-project mutation
score and it does not gate CI.

- Date: 2026-12-14
- Tool: mutmut 3.10.0, Python 3.12
- Modules:
  - `src/change_harness/local_ui/workspace.py`
  - `src/change_harness/root/c0_approval.py`
- Selected tests: `tests/unit/test_mutation_import_provenance.py`,
  `tests/unit/test_local_ui_workspace.py`,
  `tests/unit/test_local_ui_workspace_behavior.py`,
  `tests/unit/root/test_c0_approval.py`
- Production source, workflows and pins are unchanged. The C0 approval test
  file was extended for the rejection paths described below.

## Why this audit exists

The previous mutmut workspace run reported all survivors even though the
selected tests passed against the checkout. That is the classic mutation-audit
trust failure: the tests exercised the repository (or an installed wheel), not
the generated `mutants/` tree, so every mutant looked alive.

This proof closes that gap before any survivor is read:

1. mutmut copies the package and `tests/` into `mutants/` and runs pytest with
   its working directory there.
2. `tests/unit/test_mutation_import_provenance.py` asserts that both selected
   modules are imported from the source beside the copied test file, and that
   they are inside `CHANGE_HARNESS_MUTATION_ROOT` when that variable is set. A
   checkout or installed-package import fails the guard.
3. A known-behavior mutant is killed before the survivor list is considered.

Mutation stays optional: `pyproject.toml` declares a `mutation` extra and the
focused `[tool.mutmut]` configuration. It is not part of the `test` extra and
normal tests neither import nor require mutmut.

## Commands

Use a virtual environment that has **only** mutmut; do not `pip install -e .` and
do not set `PYTHONPATH=src`, so a stray checkout import cannot masquerade as the
mutant tree.

```bash
python3.12 -m venv .mutation-venv
.mutation-venv/bin/python -m pip install "mutmut>=3.10,<4"

rm -rf mutants .mutmut-cache
CHANGE_HARNESS_MUTATION_ROOT="$PWD/mutants" \
  .mutation-venv/bin/mutmut run --max-children 8

.mutation-venv/bin/mutmut results
.mutation-venv/bin/mutmut show 'change_harness.local_ui.workspace.x__now__mutmut_9'
```

The selected tests and the mutated sources are pinned in `pyproject.toml`:

```toml
[tool.mutmut]
source_paths = ["src/change_harness"]
only_mutate = [
  "src/change_harness/local_ui/workspace.py",
  "src/change_harness/root/c0_approval.py",
]
pytest_add_cli_args_test_selection = [
  "tests/unit/test_mutation_import_provenance.py",
  "tests/unit/test_local_ui_workspace.py",
  "tests/unit/test_local_ui_workspace_behavior.py",
  "tests/unit/root/test_c0_approval.py",
]
```

## Proof mutant

`change_harness.local_ui.workspace.x__now__mutmut_9` changes:

```diff
-    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
+    return datetime.now(UTC).isoformat(timespec="seconds").replace("XX+00:00XX", "Z")
```

Targeted result: **killed** by `test_added_at_is_utc`. This is the same
behavior the earlier manual audit named, so the automated run is killing real
mutants before any survivor is reported.

## Results

Combined bounded run:

| Status | Count |
|---|---:|
| Generated mutants | 767 |
| Killed | **715** |
| Survived | **52** |
| No tests | 0 |
| Timeouts | 0 |
| Suspicious | 0 |

Per-module results:

| Module | Generated | Killed | Survived | Kill ratio |
|---|---:|---:|---:|---:|
| `local_ui/workspace.py` | 594 | 546 | 48 | 91.9% |
| `root/c0_approval.py` | 173 | 169 | 4 | 97.7% |
| **Combined** | **767** | **715** | **52** | **93.2%** |

The workspace first run killed 252 / 594 with 311 survivors and 31 no-test
mutants; adding the behavior tests moved it to 546 / 594 with no no-test
mutants. The C0 extension moved from 108 / 173 killed with 65 survivors to
169 / 173 killed. Both improvements are measured after the provenance guard
passed, so they are test-strength changes, not import-path artifacts.

## Survivor triage

### `local_ui/workspace.py` (48)

The 48 survivors were reviewed from the generated mutant bodies. They fall into
four categories, all equivalent or unreachable on the covered paths:

- **29 default/fallback mutants** where the original and mutant are falsy in the
  same way (`None` vs `False`/`[]`/`""`) or read a key that `_load()` always
  normalizes (`repos`, `path`, `repo_id`, `workspace_id`, `preferences`).
- **12 equivalent argument/encoding mutants** (`"utf-8"` vs `"UTF-8"`, config
  inference arguments that cannot change the result once the config has a
  repository, `lstrip`/`rstrip` of path separators before an empty-part filter,
  and sanitization of `X`, which is already alphanumeric).
- **6 failure/cache-only mutants** in quarantine warning assignment when
  `Path.replace()` fails, temporary-file cleanup flags in a `finally` block that
  only runs while the file exists, and the post-update "unknown repo" branch
  that cannot be reached after a successful save.
- **1 timezone-semantics mutant** in the quarantine timestamp
  (`datetime.now(UTC)` to `datetime.now(None)`). It is the only survivor that can
  change visible output; the backup name format is unchanged and the difference
  is local-vs-UTC clock semantics on failure. It did not justify changing
  production source in this test-only change.

No survivor demonstrates a behavior defect on the exercised path. The report
does not claim that the remaining mutants are proven equivalent for all inputs,
only that the bounded audit found no actionable test gap.

### `root/c0_approval.py` (4)

The four survivors are all the same no-op normalization mutation in the
`expires_at` and `issued_at` parsing:

- `x_verify_c0_approval__mutmut_43`, `44` (`expires_at`);
- `x_verify_c0_approval__mutmut_55`, `56` (`issued_at`).

The mutants replace `"Z"` with a non-matching token. Python 3.12
`datetime.fromisoformat` already accepts a trailing `Z`, so the mutant and the
original parse the same bytes. `test_zulu_timestamps_are_accepted` covers the
original behavior; the mutants are equivalent on this interpreter. The module
is an unwired verifier primitive, so this audit does not claim live admission
coverage.

## Surviving mutant ids

Workspace ids use the prefix `change_harness.local_ui.workspace.` and the suffix
`__mutmut_<n>`:

```text
x__basename: 9
x__infer_full_name: 7, 8, 10, 11, 12, 16, 17, 25
x__repo_id: 5
xǁRepoEntryǁfrom_mapping: 29, 31, 64, 66
xǁWorkspaceǁ__init__: 8
xǁWorkspaceǁ_add_locked: 42, 44, 47, 82, 88, 89, 90, 91
xǁWorkspaceǁ_load: 4, 6, 46
xǁWorkspaceǁ_quarantine: 3, 11, 12
xǁWorkspaceǁ_save: 53, 54, 55
xǁWorkspaceǁ_set_active_locked: 28
xǁWorkspaceǁprune_missing: 13, 15, 18, 23, 25, 28
xǁWorkspaceǁsummary: 8, 9, 11, 12, 13, 14, 15, 24, 26
```

C0 approval ids use the prefix `change_harness.root.c0_approval.`:

```text
x_verify_c0_approval: 43, 44, 55, 56
```

## Tests added for real survivors

`tests/unit/test_local_ui_workspace_behavior.py` adds the ordinary suite tests
that the workspace audit needed; no production source was edited.

- Optional `RepoEntry` fields, aliases, path redaction and empty identities.
- `default_workspace_path()` fallback and no-argument environment behavior.
- `Workspace()` default path, config-repository inference and name sanitization.
- `change-harness.yaml` as a checkout marker, exact add/load/entry messages.
- Stable 12-hex `repo_id` and deterministic re-add behavior.
- Registry serialization: nested parents, sorted/indented JSON, one trailing
  newline, same-directory temporary file, UTF-8 + `\n` handle, no leftover temp.
- `get()`, `active()` fallback, `set_active()` timestamp/id update, remove/prune
  promotion of the next entry, non-object and no-repos quarantine.
- Update-path persistence of `repos` and `active_repo_id`, plus the existing
  entry's display name after re-add.

`tests/unit/root/test_c0_approval.py` adds the C0 rejection paths the audit
needed:

- exact compact, key-sorted canonical bytes;
- every missing payload field is named;
- invalid timestamps and expiry/issued boundary rules, including `Z` inputs;
- unknown proof roles and root/seat thresholds;
- duplicate root key ids/public keys, duplicate seat key ids/public keys/ids/
  principals, and a seat proof lacking seat/principal;
- a nonce store bound to the payload nonce, so two different approvals can both
  be consumed and a replay is still rejected.

`tests/unit/test_mutation_import_provenance.py` is the trust guard described
above and also stays in the normal suite, where it pins that both checkout
modules are imported.

## Tool blocker

None for this bounded run. The earlier all-survivor result was not reproduced
when the tests were forced to import `mutants/`; the provenance guard makes that
failure mode loud. mutmut remains optional tooling, not a normal test dependency.
