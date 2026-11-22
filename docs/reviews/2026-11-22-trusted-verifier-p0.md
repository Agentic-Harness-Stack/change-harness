# Trusted Verifier P0 Hardening — 2026-11-22

Second audit found four P0-class gaps after the split. This pass closes them.

## Fixed

1. **C0 rename bypass**
   - `trusted_evidence.py` now classifies `previous_filename` as well as `filename`.

2. **PR file pagination**
   - `verdict.yml` pages `/pulls/{n}/files?per_page=100&page=N` up to 30 pages and fails closed on missing/truncated data.

3. **Head/file-list desync**
   - The verifier fetches the PR and requires `pull.head.sha == workflow_run.head_sha`, `base.ref == main`, and `head.repo.full_name == repo`.
   - A moved head or fork PR aborts before signing.

4. **Root `unittest/` test forgery**
   - Evidence runs with `python3 -P -m unittest ...` so the repo root cannot shadow stdlib.
   - `unittest/**`, `sitecustomize*`, `usercustomize*`, `conftest.py`, `**/conftest.py`, `tox.ini`, `pytest.ini`, `setup.cfg`, `requirements*.txt`, `*.pth` are C0.
   - Any `tests/**` change is rejected.

5. **Unsigned merge report**
   - The verdict report is signed with the evidence key.
   - The merge job verifies `report.bundle` before invoking the merger.
   - `merge_pr.mjs` requires the report head/base, base ref `main`, non-fork head, and the App-owned verdict `external_id`.

## Evidence

- C0 rename drill: verdict `failure`, not merged.
- C0 workflow change: verdict `failure`, not merged.
- Docs PR #41: required verdict success + auto-merge.
- Docs PR #49: signed report + required verdict + auto-merge (`d481559`).

## Residual P1 (documented, not P0)

- Raw tests still run in the unprivileged PR job; there is no hidden-test oracle.
- Ledger is per-run (`$RUNNER_TEMP`), not a persistent protected CAS ref.
- No `merge_group` candidate-tree re-gating.
- No RootApproval automation; C0 is hard-failed and root can bypass.
- Report/check-run concurrency and transparency-log limits remain.

v0.1 is a **trusted-verifier preview**, not production-safe.
