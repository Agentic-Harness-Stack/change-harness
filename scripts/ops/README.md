# Operator tools

`scripts/ops/` contains the **authority-bearing operator tools**. They can
merge a pull request, apply repository protection, sign a registry/attestation
or OPA bundle, or stage and activate a release/root candidate. Being here is a
statement about authority, not convenience: every executable in this tree is
pinned in `GATE_SCRIPT_FILES`, so a change moves `root/gates.lock` (C0) and
needs the root/pin regeneration ceremony.

Read-only audit, planning, preview, sandbox, and evidence helpers deliberately
stay in `tools/` (and in `GATE_UNPINNED_DEV` when no admission entrypoint calls
them). Do not move a helper here to make it easier to edit.

| Path | Authority |
|---|---|
| `merge_pr.py` | Refuses to merge until every required check has finished green; performs the merge. |
| `ruleset_apply.py`, `github_ruleset_adapter.py` | Reviewed live GitHub ruleset update; the adapter is the only network writer. |
| `public_action.py`, `public_release.py`, `build_action_bundle.py` | Fail-closed public-release gate, sanitizer, and deterministic bundle stager. |
| `pptforge_kit.py`, `pptforge_activate.py` | Generate/activate unsigned consumer root, policy, and reviewer candidate documents for operator review. `pptforge_activate.py` takes an explicit R2 or R3 target (`plan.target_risk` or `config.autonomy`), writes the matching `profiles/r2.candidate.json` or `profiles/r3.candidate.json`, and requires the observed base-ref check, `change-harness/verdict`, and `change-harness/root-approval`; R2 never targets an R3 profile path. |
| `opa_bundle.py` | Build, sign, and verify the shadow OPA policy bundle. The gateway remains the Python classifier until a reviewed bundle is enabled. |
| `gh_aw/attest.py` | Main-controlled DSSE attestation signer for gh-aw reviewer claims. |
| `r1/` | R1 root-signed registry and per-agent key/signing tooling plus its ephemeral-key end-to-end proof. R1 is the tests-only automated-merge risk class, not "release 1". |

Read-only counterparts remain in `tools/`:

- `tools/ruleset_plan.py`, `tools/ruleset_diff.py`, `tools/required_check_audit.py`
- `tools/trust_policy_pin.py`, `tools/opa_shadow.py`
- `tools/base_ref_sandbox.py`, `tools/gitlab_sandbox.py`, `tools/final_sandbox.py`,
  `tools/final_state_e2e.py`, `tools/pptforge_pilot.py`
- `tools/gh_aw/check_workflow.py` and the other read-only checks in `tools/`

Run the R1 proof with `python scripts/ops/r1/r1_e2e.py`; it uses ephemeral keys
only and leaves no repository key material behind.
