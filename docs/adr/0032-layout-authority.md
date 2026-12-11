# ADR 0032 — The root layout is an explicit input, not a derived fact

- Status: Deferred by ADR 0040 (2026-12-09); consumer-root layout only, not a repo-layout decision. The consumer-root behavior is implemented (#638); the repository-layout authority remains deferred.
- Date: 2026-12-07
- Supersedes: none
- Related: ADR 0014 (consumer risk policy ownership), ADR 0023 (live-root placeholder scope), ADR 0007 (root is per deployment)
- Baseline: `Agentic-Harness-Stack/change-harness` `main` = `2320b0253243853cf0568f42770eb6373e878151`

> **Historical-path note:** this ADR was verified at `2320b02`, when the file was
> `docs/operations/consumer-root.md`. Citations below that use the later
> `docs/operations/start/consumer-root.md` refer to the moved path.

## Implementation status (2026-12-11)

The consumer-root layout behavior described here is implemented by #638:

- `ch bootstrap --layout full|lightweight` records `layout:` in
  `change-harness.yaml`; `--mode` remains the gate policy (`shadow`/`enforce`)
  and no longer selects the layout.
- `ch onboard` and the scaffold resolver read that key, and fail closed when the
  key is missing on an established tree or disagrees with the `root/` files.
- The old derivation from bootstrap's `--mode` is gone, and
  `docs/operations/start/consumer-root.md` documents the explicit split.

ADR 0040 still defers ADR 0032 as a **repository-layout authority** (Q3/Q5).
This implementation note does not promote that deferred scope: the flat tree
remains current, and this ADR does not authorize directory moves. The migration
note is in `docs/operations/start/consumer-root.md`; the changelog entry is in
`CHANGELOG.md`.

## Context

A consumer deployment signs one of two shapes of `root/`:

- **full** — `root/gates.lock` + `root/trust-policy.json`, signed by the root key;
- **lightweight** — `root/lightweight-policy.json`, a single signed policy document.

Which of the two a tree gets is decided **today in two different places that
name the same thing with two different values**:

1. `scripts/init_consumer_root.py:687-690` — the scaffold takes `--mode
   {full,lightweight}` and turns it into the file set through
   `templates_for(mode)` at `:288-289`, where the scaffold's own file set is
   chosen:

   ```python
   parser.add_argument(
       "--mode",
       choices=("full", "lightweight"),
       default="full",
       ...
   ```

2. `scripts/consumer_init.py:1953` — `ch bootstrap` derives the scaffold flag
   from its **own** `--mode`, which there means *gate policy*, not layout. The
   flag only builds the printed next-steps text; bootstrap itself writes no
   `root/` files:

   ```python
   1951: # The layout is therefore derived from bootstrap's own mode, never
   1952: # hard-coded here.
   1953: scaffold_mode_flag = " --mode lightweight" if getattr(args, "mode", None) == "shadow" else ""
   ```

   The same `args.mode` is written elsewhere as the **gate policy**:
   `render_config` puts it in `change-harness.yaml` (`:1156` `"mode":
   args.mode`) and into both reusable callers' `mode:` input (`:1397`, `:1534`).
   Its accepted values are `shadow`/`enforce` (`:2163-2166`), the values the
   workflows read (`change-harness-pr.yml:5,139,146`; `change-harness-enforce.yml:23`).

So one value, `--mode`, carries two meanings at once:

| Where | `--mode` means | Values |
| --- | --- | --- |
| `init_consumer_root.py` | **layout** — which files are written | `full` / `lightweight` |
| `consumer_init.py` `render_config` / workflows | **gate policy** — does the gate block | `shadow` / `enforce` |

That is exactly the defect the repository's own distinction rule forbids: a
value that can be read as two things, with no way for a reader of the tree to
tell which meaning was intended. A tree where a user typed `--mode shadow` to
mean "advisory gate" ends up with a lightweight layout; a user who wanted the
lightweight layout but a blocking gate cannot say so in one command without a
second, contradictory flag.

The consequences compound. Because `ch bootstrap` (`scripts/consumer_init.py`
`bootstrap()`, `:2002` onward) **never writes `root/` itself** — it only prints
next steps and leaves the actual scaffold to a separate command — the tree on
disk carries *no* record of which layout was intended. The only durable place a
layout could live, the generated `change-harness.yaml`, does not carry a
`layout:` key at all (grep for `"layout"` / `layout:` finds only runtime fields
in `root_activation_evidence.py`, never config). So after bootstrap the tree's
intended layout exists only in a human's memory of which `--mode` meant what.

When two authorities coexist, nothing downstream can tell them apart. A tree
that, through a re-run or an operator's misreading, ends up carrying **both**
`root/gates.lock` and `root/lightweight-policy.json` has two policy documents
that `ch onboard` (`src/change_harness/onboard.py:70-75`, `POLICY_DOCUMENTS`, whose
comment states the choice depends on the scaffold mode)
and `ch root sign` both consider valid authority. `ch doctor`'s live-root scan
(ADR 0023) will validate both placeholder-wise but cannot say which one the
deployment actually means. ADR 0014 fixes who *owns* the policy; ADR 0023 fixes
*which files* carry placeholders. Neither answers "how does a brand-new tree
decide which layout to be", and no other ADR does either (`docs/adr/README.md`
has no such entry). This is a rule gap, not an implementation bug — except for
line `:1953`, which becomes a bug the moment this rule exists.

`docs/operations/consumer-root.md:79-80` (now under `start/`) states the split as if it were a rule:

```
79: `ch bootstrap` defaults to `--mode shadow`, so follow the bootstrap `next_steps` and add
80: `--mode lightweight` here — only an `--mode enforce` (full) onboarding writes `root/gates.lock`.
```

This tells the reader that the layout is *derived from* the gate mode. It is the
written-down version of the `:1953` derivation and one of the two sources of the
split. It must be rewritten, not merely extended.

## Decision

1. **Layout and gate policy are orthogonal and each gets its own explicit
   input.** `--mode {shadow,enforce}` keeps meaning only the gate policy, as it
   already does everywhere except `:1953`. A new `--layout {lightweight,full}`
   names the layout, with no relationship to `--mode`. `ch bootstrap --layout
   full --mode shadow` (full layout, advisory gate) and `ch bootstrap --layout
   lightweight --mode enforce` are both valid and mean what they say.

2. **The layout authority is the `layout:` key in `change-harness.yaml`.**
   `ch bootstrap` records the chosen layout there (in `render_config`,
   alongside `mode:`), so the tree carries its own durable statement of intent
   even though bootstrap does not write `root/`. `ch onboard` and any later
   command that must know the layout **read that key**; they do not infer it
   from `--mode` and do not silently guess from what happens to be on disk.

3. **The tree is the fact source, and a conflict is a hard error.** When the
   requested layout and the files already present on disk disagree — a `layout:
   lightweight` request against an existing `root/gates.lock` /
   `root/trust-policy.json`, or a `layout: full` request against an existing
   `root/lightweight-policy.json` — the tool **fails** with a message that names
   both sides and tells the operator how to proceed (`--force` to overwrite, or
   correct the `layout:` key). Neither side wins silently. Agreement between the
   `layout:` key and the files on disk is the normal path; disagreement is the
   state that must never be papered over, because it is precisely the state in
   which `ch doctor` and `ch root sign` cannot tell which policy document is
   authoritative.

4. **A missing `layout:` key on a tree that predates this ADR is an error, not
   a guess.** If `change-harness.yaml` has no `layout:` key and the tree has no
   root files yet, the command stops and prints how to set it (`ch bootstrap
   --layout …`), rather than assuming `lightweight`. If root files already
   exist, the present files are the fact and the error tells the operator to add
   the matching `layout:` key. The tool never writes the key on the operator's
   behalf into a tree it does not own.

## Consequences

- **`scripts/consumer_init.py:1953` must be deleted** once this ADR is
  implemented. The line `scaffold_mode_flag = " --mode lightweight" if
  getattr(args, "mode", None) == "shadow" else ""` reads a gate-policy value as
  a layout value; it is the concrete "one value, two meanings" bug. It is
  replaced by reading `args.layout`. This is the one behaviour change that is
  mandatory and non-negotiable. The comments at `:1951-1952` and the
  `root_layout` strings at `:1956-1958` that explain the derivation go with it.
- **`docs/operations/consumer-root.md:79-80` (now under `start/`) must be rewritten.** The sentence
  "`ch bootstrap` defaults to `--mode shadow`, so … add `--mode lightweight`
  here — only an `--mode enforce` (full) onboarding writes `root/gates.lock`"
  encodes the derivation this ADR removes. It becomes a statement that the
  layout is chosen by `--layout` and that `shadow`/`enforce` only affect whether
  the gate blocks.
- **`docs/operations/consumer-root.md:192-196` (now under `start/`) must be rewritten too.** The
  "**Lightweight layout.**" paragraph there repeats the same rule — "The
  `lightweight` scaffold (`init_consumer_root.py --mode lightweight`) does not
  write `root/trust-policy.json`; it writes `root/lightweight-policy.json` …" —
  and so keeps propagating the derivation after `:79-80` is fixed. It must name
  `--layout` as the choice and leave `--mode` describing only the gate.
- **`ch bootstrap` gains a `--layout` option and writes `layout:` into
  `change-harness.yaml`.** `init_consumer_root.py`'s existing `--mode
  {full,lightweight}` (its own flag) is unaffected in meaning; whether it is
  renamed to `--layout` for consistency is an implementation choice, but its
  values already are layouts and must not be confused with `shadow`/`enforce`.
- **Migration guidance is required.** Every consumer created under the old
  rule-with-a-mode has a `change-harness.yaml` with no `layout:` key. The
  upgrade path is: (a) read which policy document the tree's `root/` actually
  carries; (b) add the matching `layout:` key by hand; (c) if the tree carries
  both documents, decide which one is signed and meant, delete the other, and
  set `layout:` to match. Nothing is auto-migrated. This needs its own short
  runbook note and a CHANGELOG entry, because step (a) turning red on upgrade is
  the intended, not accidental, behaviour.
- **`ch onboard` stops inferring.** Any place that would infer the layout from
  the presence of `root/lightweight-policy.json` or from `--mode` now consults
  the `layout:` key first and treats the on-disk files as the *check* against
  it, not as the *source* of it. If two independent detectors exist, they must
  collapse to one function so they cannot drift again.
- The reusable workflows' `mode` input (`shadow`/`enforce`) is untouched: layout
  affects which files a tree carries, gate policy affects whether the gate
  blocks, and the two are independent by construction.

## Alternatives considered

- **Keep the status quo (layout derived from `--mode`).** Rejected. It is a one
  value — two meanings defect of exactly the kind the repository already forbids
  by rule: `--mode shadow` is read as "lightweight layout" in one file and
  "advisory gate" in another, and a tree carries no independent record of which
  it meant. When both policy documents end up on disk, `ch doctor` and `ch root
  sign` cannot distinguish them, and the derivation is documented as if it were
  a rule (`consumer-root.md:79-80`), so nothing signals to the author that they
  are quoting an implementation detail. Keeping it means keeping the ambiguity.

- **Derive the layout only from the tree (what files exist).** Rejected. On a
  fresh tree there is nothing to derive from — `ch bootstrap` does not write
  `root/`, so an empty or `root/`-less tree would silently resolve to whatever
  the default else-branch says (full), which is a decision made by accident, not
  by intent. It also cannot handle the legitimate case of an operator asking for
  one layout on a tree that is currently empty: there is no fact to read, only an
  intent to record. And it perpetuates the two-authority problem — a tree that
  happens to carry both documents has no fact that wins. Deriving from the tree
  is correct only as a *consistency check against* an explicit layout, which is
  how this ADR uses it, not as the *source* of the layout.

- **One combined flag** (`--mode lightweight-enforce`) that encodes both.
  Rejected: it multiplies the value space instead of separating the two axes,
  and every future gate-policy or layout value doubles it again.

## Verification

Every line cited above is checked on the baseline commit `2320b02`; the file
is `docs/operations/consumer-root.md` at that baseline. The current path
`docs/operations/start/consumer-root.md` is a later move and is not claimed to
exist at `2320b02`. `src/change_harness/onboard.py` is read as it stands on that
commit. A reviewer reproduces any anchor with `git show 2320b02:<file>` and the
line range given below. This ADR file itself is added by the PR branch; the
baseline commit does not contain it.

Anchors a reviewer can re-run (all on the baseline commit):

- `scripts/consumer_init.py:1953` — `scaffold_mode_flag = " --mode lightweight" if getattr(args, "mode", None) == "shadow" else ""` (builds the printed next-steps text; bootstrap writes no `root/` files)
- `scripts/consumer_init.py:1156` — `"mode": args.mode,` (inside `render_config`)
- `scripts/consumer_init.py:1397`, `:1534` — `mode: {_yaml_scalar(args.mode)}` (the two reusable callers)
- `scripts/consumer_init.py:2163-2166` — `--mode` `choices=("shadow", "enforce")`
- `scripts/init_consumer_root.py:687-690` — `--mode` `choices=("full", "lightweight")`, `default="full"`
- `scripts/init_consumer_root.py:288-289` — `templates_for(mode)` returns the scaffold's own file set: `LIGHTWEIGHT_TEMPLATES if mode == "lightweight" else FULL_TEMPLATES`
- `docs/operations/consumer-root.md:79-80` — the derivation sentence quoted above; this is the baseline path
- `src/change_harness/onboard.py:70-75` — the comment "A tree carries one of them depending on the scaffold mode", then `POLICY_DOCUMENTS = ("root/trust-policy.json", "root/lightweight-policy.json")`

At the baseline commit, a grep for a `layout:` key in `change-harness.yaml`
finds none in `scripts/consumer_init.py` or `src/change_harness/`; the only
`layout` strings are runtime fields in `root_activation_evidence.py`. That is
the baseline evidence, not a current-tree claim: #638 added the `layout:` key
and the `--layout` resolver, and the current tree records it as described in
the implementation status above.
