# Tools

`tools/` contains **read-only developer and evidence helpers**. It is not a
home for gate code, authority-bearing operator actions, or anything allowed to
authorize a merge. Write, sign, merge, release, ruleset, and activation tools
live under [`scripts/ops/`](../scripts/ops/) and are pinned in
`GATE_SCRIPT_FILES`; a change there moves `root/gates.lock` (C0).

| Directory | Meaning |
|---|---|
| `gh_aw/` | Phase 0 read-only guard for the gh-aw reviewer integration; the attestation signer moved to `scripts/ops/gh_aw/attest.py`. gh-aw is an execution substrate, not an admission authority. |

These helpers deliberately live outside `scripts/ops/` so that adding one does
not require a `GATE_SCRIPT_FILES` update and a root-owned `root/gates.lock`
regeneration. Do not copy authority-bearing tools into `tools/` or read-only
helpers into `scripts/ops/` without the pin ceremony.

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
[`docs/design/architecture/repository-layout.md`](../docs/design/architecture/repository-layout.md).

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

`oss_landscape.py` is a **read-only** design tool over the curated candidate
registry in `tools/oss_candidates.json`. It fetches star/licence/archived/last
push metadata through the `gh` CLI (or reads an offline snapshot), validates the
registry and the licence policy, and renders Markdown or JSON. The registry is
design input only: `upstream/pins.yaml` remains the authoritative pin registry,
and nothing here authorises a merge or promotes a pin.

```bash
python3 tools/oss_landscape.py --candidates tools/oss_candidates.json
python3 tools/oss_landscape.py --write-metadata /tmp/oss-meta.json
python3 tools/oss_landscape.py --metadata /tmp/oss-meta.json --json
```

`verify_sigstore_bundle.py` verifies a cosign/Sigstore blob bundle in an explicit
mode: `offline` accepts the documented no-inclusion mode, `online` requires the
bundle's transparency-log inclusion proof. It never silently downgrades.

```bash
python3 tools/verify_sigstore_bundle.py --input /tmp/blob --key pub.pem --bundle blob.sig --mode offline
python3 tools/verify_sigstore_bundle.py --input /tmp/blob --key pub.pem --bundle blob.sig --mode online
```

`evidence_statement.py` emits the in-toto Statement v1 envelope for an EvidenceBundle
using the in-tree wrapper. It is read-only and does not sign or authorize a merge.

```bash
python3 tools/evidence_statement.py --bundle examples/offline-receipt/evidence.bundle.json
python3 tools/evidence_statement.py --bundle ... --digest
```

`ctrf_report.py` validates CTRF JSON test reports and converts JUnit XML to CTRF.
It is a format helper only; JUnit remains the gate's test-evidence baseline.

```bash
python3 tools/ctrf_report.py validate --report /tmp/report.json
python3 tools/ctrf_report.py from-junit --junit /tmp/junit.xml --out /tmp/report.json
```

`supply_chain_audit.py` runs pinned Syft and OSV-Scanner binaries, writes a
CycloneDX SBOM plus the raw OSV report, and fails on high/critical findings
(threshold configurable). It also checks package (`purl`) licences against the
policy in `tools/oss_candidates.json`; blocked licences fail, review licences
are reported. It is evidence only; it never decides admission.

```bash
python3 tools/supply_chain_audit.py --root . --out-dir /tmp/ch-audit
python3 tools/supply_chain_audit.py --root . --fail-on critical --json
```

`opa_shadow.py` runs the shadow Rego policy in `policies/parity/policy.rego`
against `policies/parity/cases.json` and compares the result with the Python
classifier's expected decisions. It never becomes the authority; the Python
classifier stays the gate until a signed/pinned OPA bundle is deliberately
switched.

```bash
python3 tools/opa_shadow.py --opa /path/to/opa
python3 tools/opa_shadow.py --opa /path/to/opa --json
```

`upstream_watch.py` is a **read-only** preflight for `upstream/pins.yaml`. It reports
expired/expiring pins, stale verification, newer upstream releases, published
security advisories since the last verification, and archived upstreams. It
never bumps a pin or opens a PR; use its output as the next review task list.

```bash
python3 tools/upstream_watch.py --root .
python3 tools/upstream_watch.py --root . --json
python3 tools/upstream_watch.py --root . --fail-on-issues
```

`v02_release_acceptance.py` is a **read-only, offline** matrix for the v0.2
single-repository release gates that can be tested without live GitHub, App,
OAuth, or root credentials. It runs the policy R2/no-effective-R3 fixture,
reviewer quorum and C0 grant positives/negatives, the publisher/merger
fake-host fail-closed path, the control-plane upgrade drill local mode,
docs/pins/trust checks, and an optional artifact manifest. Live checks are
reported as `blocked`; missing local materials are `skipped` with a reason.
It is not a release authorization and never edits a pin or artifact.

```bash
python3 tools/v02_release_acceptance.py --json --require-pass
```

`integration_readiness.py` is a **read-only** gap report for the OSS integration backlog. It scans
workflow action references for mutable refs, and checks whether every P0
candidate in `tools/oss_candidates.json` has a pin, an `integrations/*.json`
manifest, and a `spec/integrations/<name>/` path. It never edits a workflow, a
pin, or a manifest, and never authorises a merge.

```bash
python3 tools/integration_readiness.py --root .
python3 tools/integration_readiness.py --root . --json
python3 tools/integration_readiness.py --root . --fail-on-p0
```

See:

- [`gh_aw/README.md`](gh_aw/README.md)
- [`../scripts/ops/README.md`](../scripts/ops/README.md)
- [`../docs/operations/r1/r1-root-agent.md`](../docs/operations/r1/r1-root-agent.md)
- [`../docs/design/hosts/gh-aw-integration.md`](../docs/design/hosts/gh-aw-integration.md)
