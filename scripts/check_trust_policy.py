from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


# Gate-critical files pinned by `root/gates.lock`. Keep this list explicit and
# in one place: adding a new gate script, workflow, or gate-critical module must
# be a deliberate update here plus a regenerated lock value.
#
# Ordinary product modules under `src/change_harness/` are NOT pinned here; they
# live in `GATE_R2_ALLOWLIST` so routine R2 work does not force a root/pin
# regeneration. See `docs/adr/0004-c0-minimization.md`.
GATE_SCRIPT_FILES = (
    # Policy material is pinned because the classifier reads it. A policy file
    # is R2 in the change policy, but an edit also moves this digest in
    # `root/gates.lock`, and that lock is C0; the change is therefore C0 by
    # composition rather than by a growing C0 path list.
    "policies/change-harness.policy.json",
    "policies/universal.policy.json",
    "policies/default.policy.json",
    "policies/parity/cases.json",
    "policies/parity/policy.rego",
    "policies/parity/conftest.rego",
    "policies/parity/policy_test.rego",
    # Build inputs that can execute code or change checkout bytes. They are R2
    # in the policy; the pin is the control, so a change moves root/gates.lock.
    ".gitattributes",
    "Makefile",
    "pyproject.toml",
    # Trusted CLI/evidence import closure. The admission jobs import these
    # modules; R2 classification plus this pin means a change moves the lock
    # (C0) instead of silently altering the judge.
    "src/change_harness/__init__.py",
    "src/change_harness/admission_cli.py",
    "src/change_harness/report.py",
    "src/change_harness/verification/verification_report.py",
    # ADR 0028: decides whether a root may be installed without a root's
    # signature. It carries admission authority, so it is pinned rather than
    # allowlisted; the policy floors it at C0 and gate-r2-allowlist-safe
    # would reject it in the other list.
    # ADR 0033: the establishment records and their audited set decide whether
    # a root may be installed from an external record. Same authority as
    # root_establishment.py, so it is pinned for the same reason.
    "src/change_harness/root/establishment_records.py",
    # ADR 0034: the pin-line records and their audited set decide whether a
    # pin move was reviewed; the same audited-set authority as the record
    # sets above, so it is pinned for the same reason.
    "src/change_harness/root/pin_lines.py",
    # ADR 0034: `ch pin apply` performs the one principal action a rootless
    # deployment has. It refuses any move the reviewed pin line does not name,
    # so it carries admission authority and belongs in the pinned set.
    "src/change_harness/root/pin.py",
    "src/change_harness/root/root_establishment.py",
    "src/change_harness/root/root_sign.py",
    "src/change_harness/root/grant_authority.py",
    # The root package initializer is the import surface the verifier uses for
    # every root primitive; pin it with the modules it re-exports.
    "src/change_harness/root/__init__.py",
    # Standing grants are the second legitimate C0 path; pin the canonical
    # module so editing the grant evaluator moves the lock (C0 by composition).
    "src/change_harness/root/grants.py",
    "scripts/agent_attest.py",
    # ADR 0013 §5: builds the C0 root-approval document. It reads git and the
    # trust anchors, so it is gate-adjacent and belongs in the pinned set.
    "scripts/build_root_approval.py",
    "scripts/check_plan.py",
    "scripts/ceremony_dryrun.py",
    "scripts/check_admission_inputs.py",
    "scripts/check_workflow_boundaries.py",
    "scripts/check_trust_policy.py",
    "scripts/check_lightweight_trust.py",
    "scripts/ci_evidence.py",
    # The one place that answers "where did --target put the executables". Both
    # the evidence and verdict runs build the child PATH from it; edited on one
    # side only, the same test skips in one and runs in the other.
    "scripts/deps_scripts.py",
    "scripts/run_admission_tests.py",
    "scripts/inspect_artifact.py",
    "scripts/permit_issue.py",
    "scripts/policy_report.py",
    "scripts/run_profile.py",
    "scripts/trusted_evidence.py",
    "scripts/verification_report.py",
    "scripts/trusted_tests.py",
    "scripts/merge_group_check.py",
    "scripts/merge_tree_check.py",
    # Authority-bearing operator tools. They merge, apply repository
    # protection, sign authority artifacts, or stage/activate a release. The
    # corresponding read-only audit/evidence helpers stay in `tools/` and in
    # `GATE_UNPINNED_DEV`; moving one of these back to `tools/` would blur the
    # authority boundary.
    "scripts/ops/build_action_bundle.py",
    "scripts/ops/github_ruleset_adapter.py",
    "scripts/ops/merge_pr.py",
    "scripts/ops/opa_bundle.py",
    "scripts/ops/pptforge_activate.py",
    "scripts/ops/pptforge_kit.py",
    "scripts/ops/public_action.py",
    "scripts/ops/public_release.py",
    "scripts/ops/ruleset_apply.py",
    "scripts/ops/gh_aw/attest.py",
    "scripts/ops/r1/agent_keygen.py",
    "scripts/ops/r1/node_keys.py",
    "scripts/ops/r1/r1_e2e.py",
    "scripts/ops/r1/sign_registry.py",
    "scripts/root_registry.py",
    "scripts/subject_evidence.py",
    "gate/github/check_run.mjs",
    "gate/github/merge_pr.mjs",
    "gate/github/package.json",
    # Pinned with its sibling tests: the gate runs this file, and leaving it out
    # meant its content was executed but never digested. It was only invisible
    # while `r3` still covered `gate/**`; an empty `r3` sends it to
    # `default_risk`, which is this repository's C0. Both are wrong answers to
    # the same question - a file the gate executes is either pinned or not.
    "gate/github/tests/check_run_direction.test.mjs",
    "gate/github/tests/merge_pr.test.mjs",
    "gate/github/tests/verify_oidc.test.mjs",
    "gate/github/verify_oidc.mjs",
    "gate/admission-tests/test_invariants.py",
    "gate/admission-tests/test_r1_guards.py",
    "src/change_harness/verification/admission.py",
    "src/change_harness/canonical.py",
    "src/change_harness/evidence/artifact.py",
    "src/change_harness/evidence/canonical.py",
    "src/change_harness/verification/attestation.py",
    "src/change_harness/evidence/dsse.py",
    "src/change_harness/verification/keyless.py",
    "src/change_harness/verification/ledger.py",
    "src/change_harness/review/merge_queue.py",
    "src/change_harness/verification/permit.py",
    "src/change_harness/policy/__init__.py",
    "src/change_harness/policy/policy.py",
    "src/change_harness/resources.py",
    "services/control-plane/src/control_plane/api/__init__.py",
    "services/control-plane/src/control_plane/api/app.py",
    "services/control-plane/api/openapi.yaml",
    "services/control-plane/src/control_plane/app.py",
    "services/control-plane/src/control_plane/audit/__init__.py",
    "services/control-plane/src/control_plane/auth/__init__.py",
    "services/control-plane/src/control_plane/credentials.py",
    "services/control-plane/src/control_plane/persistence/__init__.py",
    "services/control-plane/src/control_plane/persistence/store.py",
    "services/control-plane/src/control_plane/store.py",
    "services/control-plane/src/control_plane/tenancy/__init__.py",
    "services/control-plane/src/control_plane/tenants.py",
    "services/control-plane/src/control_plane/remote_ui/__init__.py",
    "services/control-plane/src/control_plane/remote_ui/assets.py",
    "services/control-plane/src/control_plane/remote_ui/publication.py",
    "services/control-plane/src/control_plane/remote_ui/web.py",
    "services/control-plane/src/control_plane/web.py",
    "services/control-plane/src/control_plane/web_assets.py",
    "services/control-plane/src/control_plane/webhooks/__init__.py",
    "services/control-plane/src/control_plane/signer_client/__init__.py",
    "services/control-plane/src/control_plane/signer_client/client.py",
    "services/control-plane/src/control_plane/signer_client/credentials.py",
    "services/control-plane/src/control_plane/publication_requests/__init__.py",
    "services/control-plane/src/control_plane/publication_requests/coordinator.py",
    "services/control-plane/src/control_plane/service.py",
    "services/control-plane/src/control_plane/oauth.py",
    "services/control-plane/src/control_plane/settings.py",
    "services/control-plane/src/control_plane/readiness.py",
    "services/control-plane/src/control_plane/clients.py",
    "services/control-plane/pyproject.toml",
    "services/control-plane/README.md",
    "templates/hosts/github/README.md",
    "services/control-plane/src/control_plane/hosts/webhook.py",
    "services/control-plane/src/control_plane/hosts/gitlab.py",
    "services/control-plane/src/control_plane/hosts/github.py",
    "services/control-plane/src/control_plane/hosts/gerrit.py",
    "services/control-plane/src/control_plane/hosts/__init__.py",
    "services/control-plane/src/control_plane/__init__.py",
    "services/control-plane/src/control_plane/__main__.py",
    "services/control-plane/src/control_plane/migration.py",
    # Service tests moved out of the root R1 tree only after the hosted
    # service CI job installed core + service[server]. They are pinned like
    # the service source so a moved/deleted service test moves the lock.
    "services/control-plane/tests/__init__.py",
    "services/control-plane/tests/discovery-manifest.json",
    "services/control-plane/tests/service_support.py",
    "services/control-plane/tests/test_control_plane_api_surface.py",
    "services/control-plane/tests/test_control_plane_app.py",
    "services/control-plane/tests/test_control_plane_error_paths.py",
    "services/control-plane/tests/test_control_plane_audit.py",
    "services/control-plane/tests/test_control_plane_auth.py",
    "services/control-plane/tests/test_control_plane_clients.py",
    "services/control-plane/tests/test_control_plane_credentials.py",
    "services/control-plane/tests/test_control_plane_helm.py",
    "services/control-plane/tests/test_control_plane_oauth.py",
    "services/control-plane/tests/test_control_plane_publication_wire.py",
    "services/control-plane/tests/test_control_plane_service.py",
    "services/control-plane/tests/test_control_plane_store.py",
    "services/control-plane/tests/test_control_plane_tenant.py",
    "services/control-plane/tests/test_control_plane_upgrade_drill.py",
    "services/control-plane/tests/test_control_plane_web.py",
    "services/control-plane/tests/test_discovery.py",
    "services/signer/pyproject.toml",
    "services/signer/README.md",
    "services/signer/src/signer/__init__.py",
    "services/signer/src/signer/__main__.py",
    "services/publisher/pyproject.toml",
    "services/publisher/README.md",
    "services/publisher/src/publisher/__init__.py",
    "services/publisher/src/publisher/__main__.py",
    "services/merger/pyproject.toml",
    "services/merger/README.md",
    "services/merger/src/merger/__init__.py",
    "services/merger/src/merger/__main__.py",
    "templates/hosts/github/pptforge-caller.yml",
    "templates/hosts/github/base-ref.yml",
    "templates/hosts/gitlab/gitlab-ci.yml",
    "templates/hosts/gitlab/README.md",
    "src/change_harness/root/root_custody.py",
    "src/change_harness/publisher.py",
    "src/change_harness/trust_policy.py",
    # The canonical publisher/trust-policy verifiers live in the verification
    # domain. The flat modules above remain pinned as well because they are
    # C0 by the default policy and must not become unlisted gate surface.
    "src/change_harness/verification/publisher.py",
    "src/change_harness/verification/trust_policy.py",
    # Read-only workflow-invoked tools under tools/ are pinned. The change
    # policy files the tools path at R2, so a helper that runs inside a
    # workflow (or produces an artifact the gate consumes) is gate-relevant
    # until the policy says otherwise. The tools and scripts/ops patterns in
    # GATE_SCRIPT_PATTERNS are broad enough to catch non-Python scripts and
    # extensionless executables, so a new tracked tool fails closed until it is
    # either listed here or in GATE_UNPINNED_DEV.
    "tools/artifact_freeze.py",
    "tools/build_native.py",
    "tools/check_docs_integrity.py",
    "tools/check_encoding.py",
    "tools/integration_readiness.py",
    "tools/live_pins.py",
    "tools/opa_shadow.py",
    "tools/retry_cmd.py",
    "tools/supply_chain_audit.py",
    "tools/upstream_watch.py",
    "upstream/upstream_check.py",
    "src/change_harness/policy/roles.py",
    "src/change_harness/verification/runtime.py",
    "src/change_harness/verification/signature.py",
    "src/change_harness/custody/registry.py",
    # ADR 0013 §5: the C0 approval evaluator, called from verify.py's C0 branch.
    "src/change_harness/verification/root_approval.py",
    # The upload half of the C0 approval path (#382). It mints the artifact
    # the verifier reads, so it is gate-critical for the same reason
    # root_approval.py is: changing it changes what an approval can carry.
    "src/change_harness/custody/root_approval_upload.py",
    # The receipt verifier decides whether a landed change's receipt matches the
    # schema, the pins and the recorded tree, so it is gate-critical for the same
    # reason verify.py is: changing it changes what a receipt is allowed to prove.
    "src/change_harness/verification/receipt.py",
    "src/change_harness/evidence/test_manifest.py",
    "src/change_harness/verification/__init__.py",
    "src/change_harness/verification/verification.py",
    "src/change_harness/verification/verify.py",
    "src/change_harness/custody/__init__.py",
    "profiles/change-harness.json",
    "scripts/reconcile_ledger.py",
    "scripts/check_ledger.py",
    "scripts/ci/prepare_test_deps.sh",
    "tools/check_trust_policy.py",
    "tools/gate_digest.py",
    # The reviewer onboarding wizard lives in the review domain. The flat
    # shim stays pinned too because its path is C0 under the default policy.
    "src/change_harness/reviewer_onboarding.py",
    "src/change_harness/review/reviewer_onboarding.py",
    "src/change_harness/review/reviewer_testing.py",
    "templates/hosts/reviewers/gitlab-reviewer.yml",
    "templates/hosts/reviewers/github-reviewer.yml",
    # The WorkBuddy Managed Agents bridge is a reviewer-owned runner template.
    # It is pinned because a tracked file under templates/ is gate-relevant and
    # must not change without moving root/gates.lock.
    "src/change_harness/evidence/__init__.py",
    "src/change_harness/review/__init__.py",
    "src/change_harness/review/review_policy.py",
    "src/change_harness/review_policy.py",
)

# Ordinary product modules under `src/change_harness/` that are tracked source
# but not gate-critical: `policies/change-harness.policy.json` classifies them as
# R2. They are accepted as discovered files without joining
# `gate_scripts_digest`, so editing them does not need a root/pin update. The
# `gate-r2-allowlist-safe` check rejects an entry here if the policy later
# promotes it to C0.
GATE_R2_ALLOWLIST = (
    "src/change_harness/__main__.py",
    "src/change_harness/admission.py",
    "src/change_harness/adoption.py",
    "src/change_harness/artifact.py",
    "src/change_harness/attestation.py",
    "src/change_harness/consumer_config.py",
    "src/change_harness/demo.py",
    "src/change_harness/dsse.py",
    "src/change_harness/establishment_records.py",
    "src/change_harness/evidence/intoto.py",
    "src/change_harness/evidence/junit.py",
    "src/change_harness/forge.py",
    "src/change_harness/gh_aw.py",
    "src/change_harness/github_forge.py",
    "src/change_harness/gitlab_forge.py",
    "src/change_harness/onboard.py",
    "src/change_harness/host_contract.py",
    "src/change_harness/hosts/__init__.py",
    "src/change_harness/hosts/consumer_config.py",
    "src/change_harness/hosts/forge.py",
    "src/change_harness/hosts/gerrit.py",
    "src/change_harness/hosts/gh_aw.py",
    "src/change_harness/hosts/github.py",
    "src/change_harness/hosts/github_forge.py",
    "src/change_harness/hosts/github_settings.py",
    "src/change_harness/hosts/gitlab.py",
    "src/change_harness/hosts/gitlab_forge.py",
    "src/change_harness/hosts/host_contract.py",
    "src/change_harness/hosts/protection.py",
    "src/change_harness/hosts/webhook.py",
    "src/change_harness/merge_queue.py",
    "src/change_harness/review/r3.py",
    "src/change_harness/review/r3_provision.py",
    "src/change_harness/review/r3_seats.py",
    "src/change_harness/review/reviewer_config.py",
    "src/change_harness/review/reviewers.py",
    "src/change_harness/review/self_review.py",
    "src/change_harness/r3.py",
    "src/change_harness/reviewer_config.py",
    "src/change_harness/reviewers.py",
    "src/change_harness/custody/root_policy.py",
    "src/change_harness/root_policy.py",
    "src/change_harness/verification/hidden_evidence.py",
    "src/change_harness/hidden_evidence.py",
    "src/change_harness/verification/hidden_tests.py",
    "src/change_harness/hidden_tests.py",
    "src/change_harness/grants.py",
    "src/change_harness/identity.py",
    "src/change_harness/intoto.py",
    "src/change_harness/junit.py",
    "src/change_harness/keyless.py",
    "src/change_harness/ledger.py",
    "src/change_harness/permit.py",
    "src/change_harness/pin.py",
    "src/change_harness/pin_lines.py",
    "src/change_harness/receipt.py",
    "src/change_harness/registry.py",
    "src/change_harness/root_approval.py",
    "src/change_harness/root_approval_upload.py",
    "src/change_harness/root_custody.py",
    "src/change_harness/runtime.py",
    "src/change_harness/policy/identity.py",
    "src/change_harness/policy/calibration.py",
    "src/change_harness/protection.py",
    "src/change_harness/r3_provision.py",
    "src/change_harness/roles.py",
    "src/change_harness/root_establishment.py",
    "src/change_harness/root_sign.py",
    "src/change_harness/signature.py",
    "src/change_harness/audit.py",
    "src/change_harness/cli/__init__.py",
    "src/change_harness/cli/__main__.py",
    "src/change_harness/cli/adoption.py",
    "src/change_harness/cli/audit.py",
    "src/change_harness/cli/main.py",
    "src/change_harness/cli/onboard.py",
    "src/change_harness/cli/protection.py",
    "src/change_harness/cli/repo_root.py",
    "src/change_harness/repo_root.py",
    "src/change_harness/self_review.py",
    "src/change_harness/github_settings.py",
    "src/change_harness/r3_seats.py",
    "src/change_harness/test_manifest.py",
    "src/change_harness/verification_report.py",
    "src/change_harness/verify.py",

    "src/change_harness/verification/verify_profile.py",
    "src/change_harness/verify_profile.py",
    "src/change_harness/local_ui/__init__.py",
    "src/change_harness/local_ui/api.py",
    "src/change_harness/local_ui/server.py",
    "src/change_harness/local_ui/workspace.py",
)

# Explicitly unpinned development/operations utilities. They are tracked
# scripts/tools that no admission entrypoint imports or invokes. The set is
# explicit so a newly added script still fails `gate-scripts-extra` until a
# reviewer decides whether it is gate surface or a dev utility.
GATE_UNPINNED_DEV = (
    "scripts/admission_test_runner.py",
    "scripts/agent_key_check.py",
    "scripts/attach_oidc.py",
    "scripts/bootstrap.py",
    "scripts/ceremony/root_decrypt_key.mjs",
    "scripts/ceremony/root_keygen.mjs",
    "scripts/check_establishment_record.py",
    "scripts/consumer_init.py",
    "scripts/diff_paths.py",
    "scripts/doctor.py",
    "scripts/fake_reviewer.py",
    "scripts/init_consumer_root.py",
    "scripts/install_ecs_runner.py",
    "scripts/ledger_record.py",
    "scripts/permit_sign.py",
    "scripts/permit_verify.py",
    "scripts/pilot_preflight.py",
    "scripts/policy_parity.py",
    "scripts/policy_verify_report.py",
    "scripts/publish_check.py",
    "scripts/r1_doctor.py",
    "scripts/root_activation_evidence.py",
    "scripts/root_sign_registry.py",
    "scripts/shadow.py",
    "scripts/shadow_compare.py",
    "scripts/shadow_github.py",
    "tools/base_ref_sandbox.py",
    "tools/ctrf_report.py",
    "tools/evidence_statement.py",
    "tools/gh_aw/check_workflow.py",
    "tools/oss_landscape.py",
    "tools/pptforge_pilot.py",
    "tools/preflight.py",
    "tools/verify_sigstore_bundle.py",
    "tools/worktree_audit.py",
    "tools/gitlab_sandbox.py",
    "tools/required_check_audit.py",
    "tools/ruleset_plan.py",
    "tools/final_state_e2e.py",
    "tools/v02_release_acceptance.py",
    "tools/trust_policy_pin.py",
    "tools/ruleset_diff.py",
    "tools/final_sandbox.py",

)

GATE_WORKFLOW_FILES = (
    ".github/workflows/artifact-freeze.yml",
    ".github/workflows/base-ref.yml",
    ".github/workflows/change-harness-merge-group.yml",
    ".github/workflows/change-harness-pr.yml",
    ".github/workflows/change-harness-verify.yml",
    ".github/workflows/change-harness-verdict.yml",
    ".github/workflows/change-harness-enforce.yml",
    ".github/workflows/ci.yml",
    ".github/workflows/container-smoke.yml",
    ".github/workflows/evidence.yml",
    ".github/workflows/native-build.yml",
    ".github/workflows/platform-smoke.yml",
    ".github/workflows/policy-shadow.yml",
    ".github/workflows/release.yml",
    ".github/workflows/scorecard.yml",
    ".github/workflows/upstream-watch.yml",
    ".github/workflows/verdict.yml",
)

# A new tracked file matching these patterns is gate-relevant. It is accepted
# only when it is already in `GATE_SCRIPT_FILES` or `GATE_R2_ALLOWLIST`, or when
# `policies/change-harness.policy.json` classifies it as ordinary (non-C0)
# source. A new C0 path must be added to `GATE_SCRIPT_FILES` and the lock
# regenerated; otherwise the check fails closed. Untracked local files are
# ignored because they are not part of the committed tree that CI checks out.
# Patterns list both flat and recursive forms. git pathspec `*` already spans
# `/` but `**` then requires at least one nested directory, while
# `pathlib.Path.glob` `*` stops at `/` and `**` covers zero or more
# directories. Listing both keeps tracked-file discovery (CI) and the non-git
# fallback fail-closed as ADR 0001 introduces scripts/{ci,dev,ops}, layered
# src/change_harness packages, tools/ helpers, and gate/github.
# Tool extensions that carry executable behaviour under `tools/` or
# `scripts/ops/`. A tracked `tools/foo.sh` or `tools/foo` is gate-relevant just
# like `tools/foo.py`: it can run inside a workflow or produce an artifact the
# gate consumes. The same is true for `scripts/ops/`, which holds
# authority-bearing operator tools. Ordinary data and documentation
# (`tools/README.md`, `tools/*.json` fixtures, `scripts/ops/README.md`) must not
# join the gate set by accident, so `extra_gate_files` keeps only suffixless
# files or files with one of these extensions in those trees.
GATE_TOOL_SCRIPT_EXTENSIONS = (
    ".py",
    ".pyc",
    ".sh",
    ".bash",
    ".zsh",
    ".rb",
    ".lua",
    ".pl",
    ".php",
    ".wasm",
    ".mjs",
    ".cjs",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mts",
    ".cts",
    ".ps1",
    ".psm1",
    ".bat",
    ".cmd",
)
GATE_TOOL_SCRIPT_PATTERNS = tuple(
    f"tools/{directory}{extension}"
    for directory in ("*", "**/*")
    for extension in GATE_TOOL_SCRIPT_EXTENSIONS
) + (
    # Extensionless tool files (for example `tools/evil`) have no suffix for a
    # glob to select. Discover everything under tools/ and let
    # `_tool_script_candidate` drop ordinary data/docs by extension.
    "tools/*",
    "tools/**/*",
)

GATE_OPS_SCRIPT_PATTERNS = tuple(
    f"scripts/ops/{directory}{extension}"
    for directory in ("*", "**/*")
    for extension in GATE_TOOL_SCRIPT_EXTENSIONS
) + (
    # Extensionless operator executables are authority surface too. Discover
    # everything under scripts/ops/ and let the candidate filter drop ordinary
    # data/docs by extension.
    "scripts/ops/*",
    "scripts/ops/**/*",
)

GATE_SCRIPT_PATTERNS = (
    "scripts/*.py",
    "scripts/**/*.py",
    "scripts/*.mjs",
    "scripts/**/*.mjs",
    *GATE_OPS_SCRIPT_PATTERNS,
    "src/change_harness/*.py",
    "src/change_harness/**/*.py",
    *GATE_TOOL_SCRIPT_PATTERNS,
    "gate/*",
    "gate/**/*",
    "services/**/*",
    "templates/**/*",
    # Policy material is a pin set, not a broad R2 tier. A new policy file must
    # be pinned in GATE_SCRIPT_FILES or explicitly allowlisted; otherwise it
    # would change the classifier without moving root/gates.lock.
    "policies/*.json",
    "policies/**/*.json",
    "policies/**/*.rego",
)
GATE_WORKFLOW_PATTERNS = (
    ".github/workflows/*.yml",
    ".github/workflows/**/*.yml",
)


def file_digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def directory_digest(repo: Path, files: tuple[str, ...]) -> str:
    """Deterministic digest over sorted repo-relative paths and file contents.

    The path (POSIX form, never absolute) is hashed before a NUL separator and
    the CRLF-normalized content, so equal trees hash equally on every platform.
    """
    hasher = hashlib.sha256()
    for relative in sorted(files):
        hasher.update(relative.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update((repo / relative).read_bytes().replace(b"\r\n", b"\n"))
    return "sha256:" + hasher.hexdigest()


def missing_files(repo: Path, files: tuple[str, ...]) -> list[str]:
    return [relative for relative in sorted(files) if not (repo / relative).is_file()]


def _tracked_files(repo: Path, patterns: tuple[str, ...]) -> set[str] | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "-z", "--", *patterns],
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    return {item for item in result.stdout.decode("utf-8", "surrogateescape").split("\0") if item}


def _policy_under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix.rstrip("/") + "/")


def _policy_match(path: str, pattern: str) -> bool:
    """Mirror `change_harness.policy._match` for one repo-relative path.

    Kept local so this script still runs in CI without `PYTHONPATH=src`.
    """
    if pattern.startswith("/"):
        anchored = pattern[1:]
        if anchored.endswith("/**"):
            return _policy_under(path, anchored[:-3])
        return path == anchored or _policy_under(path, anchored)
    if pattern.endswith("/**"):
        return _policy_under(path, pattern[:-3])
    if pattern.startswith("**/"):
        rest = pattern[3:]
        if "/" not in rest:
            return fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], rest)
        return fnmatch.fnmatchcase(path, rest) or path.endswith("/" + rest)
    if "/" not in pattern:
        return fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pattern)
    return fnmatch.fnmatchcase(path, pattern)


def _policy_glob_match(path: str, pattern: str) -> bool:
    """Mirror `change_harness.policy._glob_match` used by source/test paths."""
    if not pattern:
        return False
    if pattern.startswith("/"):
        pattern = pattern[1:]
    parts: list[str] = []
    index = 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            parts.append("(?:.*/)?")
            index += 3
        elif pattern.startswith("**", index):
            parts.append(".*")
            index += 2
        elif pattern[index] == "*":
            parts.append("[^/]*")
            index += 1
        elif pattern[index] == "?":
            parts.append("[^/]")
            index += 1
        else:
            parts.append(re.escape(pattern[index]))
            index += 1
    return re.match("^" + "".join(parts) + "$", path) is not None


def _policy_matches_any(path: str, patterns: list[str]) -> bool:
    return any(
        _policy_match(path, pattern) or _policy_glob_match(path, pattern)
        for pattern in patterns
    )


def _policy_risk_is_c0(risk: object) -> bool:
    """C0 only for a known risk label; an invalid label fails closed."""
    return risk == "C0" if risk in ("R0", "R1", "R2", "R3", "C0") else True


def _tool_script_candidate(path: str) -> bool:
    """Whether a path under `tools/` or `scripts/ops/` is executable material.

    Documentation and data fixtures in those trees are not gate surface; a
    Python/Node/shell script or an extensionless executable is.
    """
    suffix = Path(path.rsplit("/", 1)[-1]).suffix.lower()
    return not suffix or suffix in GATE_TOOL_SCRIPT_EXTENSIONS


def policy_is_c0(path: str, policy: dict[str, Any]) -> bool:
    """Return True when the change policy classifies `path` as C0.

    Mirrors `change_harness.policy._path_risk`: explicit C0 rules (including
    `protected_paths`/`truth_paths`, which `load_policy` folds into C0) win,
    then `source_paths`/`test_paths` are consulted before the tier lists. A
    policy that uses `risk_overrides` or `packages` is not mirrored here, so it
    fails closed instead of assuming the path is ordinary source.
    """
    c0_patterns: list[str] = []
    for key in ("c0", "protected_paths", "truth_paths"):
        value = policy.get(key) or []
        if isinstance(value, (list, tuple)):
            c0_patterns.extend(str(item) for item in value)
    if any(_policy_match(path, pattern) for pattern in c0_patterns):
        return True
    for key in ("risk_overrides", "packages"):
        if policy.get(key):
            return True
    source_paths = policy.get("source_paths") or []
    if isinstance(source_paths, (list, tuple)) and _policy_matches_any(
        path, [str(item) for item in source_paths]
    ):
        return _policy_risk_is_c0(policy.get("source_risk", "R2"))
    test_paths = policy.get("test_paths") or []
    if isinstance(test_paths, (list, tuple)) and _policy_matches_any(
        path, [str(item) for item in test_paths]
    ):
        return _policy_risk_is_c0(policy.get("test_risk", "R1"))
    for tier in ("r3", "r2", "r1", "r0"):
        if any(_policy_match(path, str(pattern)) for pattern in policy.get(tier) or ()):
            return False
    return policy.get("default_risk") == "C0"


def extra_gate_files(
    repo: Path,
    patterns: tuple[str, ...],
    allowlist: tuple[str, ...],
    policy: dict[str, Any] | None = None,
) -> list[str]:
    """Return tracked gate files that are neither allowed nor safely classified.

    Inside a git worktree only tracked files can be merged and executed by CI,
    so untracked scratch files from a shared checkout are not gate-relevant.
    Outside git (for example a copied test fixture) every matching file counts.

    Files in `allowlist` are accepted outright. Any other match is accepted only
    when `policy` classifies it as ordinary (non-C0) source. Without a policy the
    check fails closed on every unexpected file, which keeps new C0/gate-critical
    paths pinned.
    """
    allowed = set(allowlist)
    tracked = _tracked_files(repo, patterns)
    if tracked is None:
        tracked = {
            path.relative_to(repo).as_posix()
            for pattern in patterns
            for path in repo.glob(pattern)
            if path.is_file()
        }
    extras = tracked - allowed
    # The `tools/` and `scripts/ops/` globs are deliberately broad so
    # extensionless executables are discovered. Keep only executable-shaped
    # paths there: documentation and data (`tools/README.md`,
    # `tools/oss_candidates.json`, `scripts/ops/README.md`) stay out of the gate
    # set.
    extras = {
        path
        for path in extras
        if not path.startswith(("tools/", "scripts/ops/"))
        or _tool_script_candidate(path)
    }
    if policy is None:
        return sorted(extras)
    return sorted(path for path in extras if policy_is_c0(path, policy))


# Python (issuer) and Node (merger) must enforce the same permit lifetime.
# A mismatch would let the issuer sign a permit the merger accepts for longer
# than the trust policy allows, so this value is pinned here and asserted below.
MAX_PERMIT_TTL_SECONDS = 600


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def valid_max_permit_ttl(policy: dict[str, Any]) -> bool:
    constraints = policy.get("constraints")
    if not isinstance(constraints, dict):
        return False
    return constraints.get("max_permit_ttl_seconds") == MAX_PERMIT_TTL_SECONDS


def self_hosted_marker(repo: Path) -> bool:
    return (repo / "root/self-hosted.json").is_file()


def declared_code_pins(gates_text: str) -> list[str]:
    """Code-shaped pins this lock actually declares a value for.

    Placeholder values (``REPLACE_WITH_...``) count as declared: a scaffold that
    was never filled in must not read as "no pins here".
    """
    declared = []
    for name in CODE_PIN_NAMES + tuple(SCHEMA_PIN_NAMES):
        match = re.search(rf"^\s*{re.escape(name)}:\s*(\S+)\s*$", gates_text, re.MULTILINE)
        if match is not None:
            declared.append(name)
    return declared


def code_pins_scope(repo: Path, gates_text: str) -> tuple[bool, list[str]]:
    """Whether the code-shaped pins must be checked, plus why when they are not.

    ``verifier-pin``, ``gate-scripts*``, ``gate-workflows*`` and the ``schema-*``
    pins all describe the tree the gate code runs from. On a self-hosted
    deployment that is ``--root-dir`` itself, so a mismatch means the pins are
    stale. On the lightweight path the gate code runs from the reusable
    workflow's checkout pinned by ``workflow_sha`` and audited by
    ``scripts/check_lightweight_trust.py`` against the signed
    ``root/lightweight-policy.json``; the consumer tree carries none of those
    files, and comparing the pins against it raises ``FileNotFoundError``
    instead of reporting a verdict.

    The marker alone cannot decide that, because the marker is an ordinary
    unsigned file: deleting it would switch the comparison off. So a tree that
    declares values for these pins while carrying no marker is treated as a
    deployment that dropped its marker, not as a lightweight one - the pins stay
    checked and cannot be satisfied by their own absence.
    """
    declared = declared_code_pins(gates_text)
    if self_hosted_marker(repo):
        return True, []
    if declared:
        return False, ["self-hosted-marker"]
    return False, []


def stale_code_pins(repo: Path, gates_text: str) -> list[str]:
    """Which declared code pins no longer match the files under ``--root-dir``.

    Reported alongside ``code_pins_checked: false`` so a tree that dropped its
    marker cannot hide a stale pin behind the scope decision: the numbers are
    still printed, they are just not allowed to decide the verdict.
    """
    stale = []
    verifier = repo / "src/change_harness/verification/verify.py"
    pairs = [
        ("verifier_digest", verifier),
        ("gate_scripts_digest", None),
        ("gate_workflows_digest", None),
    ]
    for name, path in pairs:
        if not re.search(rf"^\s*{re.escape(name)}:\s*(\S+)\s*$", gates_text, re.MULTILINE):
            continue
        if name == "gate_scripts_digest":
            if missing_files(repo, GATE_SCRIPT_FILES):
                stale.append(name)
                continue
            matches = gate_digest(gates_text, name) == directory_digest(repo, GATE_SCRIPT_FILES)
        elif name == "gate_workflows_digest":
            if missing_files(repo, GATE_WORKFLOW_FILES):
                stale.append(name)
                continue
            matches = gate_digest(gates_text, name) == directory_digest(repo, GATE_WORKFLOW_FILES)
        else:
            matches = (
                path is not None
                and path.is_file()
                and gate_digest(gates_text, name) == file_digest(path)
            )
        if not matches:
            stale.append(name)
    return stale


CODE_PIN_NAMES = (
    "verifier_digest",
    "gate_scripts_digest",
    "gate_workflows_digest",
)
SCHEMA_PIN_NAMES = (
    "change-contract",
    "evidence-bundle",
    "merge-permit",
    "policy-decision",
    "receipt",
    "root-approval",
)


def gate_digest(text: str, name: str) -> str:
    match = re.search(rf"^\s*{re.escape(name)}:\s*(\S+)\s*$", text, re.MULTILINE)
    if not match:
        raise SystemExit(f"missing {name} in gates.lock")
    return match.group(1)


def main() -> int:
    parser = argparse.ArgumentParser(prog="check-trust-policy")
    parser.add_argument("--root-dir", required=True, type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--gates", required=True, type=Path)
    parser.add_argument("--evidence-pub", required=True, type=Path)
    parser.add_argument("--permit-pub", required=True, type=Path)
    parser.add_argument("--trustees", required=True, type=Path)
    parser.add_argument("--now")
    args = parser.parse_args()
    repo = args.root_dir.resolve()
    if not repo.is_dir():
        raise SystemExit(f"root-dir is not a directory: {repo}")
    gates_path = args.gates.resolve()
    try:
        gates_path.relative_to(repo)
    except ValueError:
        raise SystemExit(f"gates lock is outside root-dir: {gates_path}") from None
    policy = json.loads(args.policy.read_text(encoding="utf-8"))
    gates = args.gates.read_text(encoding="utf-8")
    change_policy_path = repo / "policies/change-harness.policy.json"
    change_policy = (
        json.loads(change_policy_path.read_text(encoding="utf-8-sig"))
        if change_policy_path.is_file()
        else None
    )
    now = datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else datetime.now(UTC)
    valid_from = parse_time(str(policy["valid_from"]))
    valid_until = parse_time(str(policy["valid_until"]))
    if now < valid_from:
        raise SystemExit("trust policy is not yet valid")
    if valid_until <= now:
        raise SystemExit("trust policy is expired")
    evidence_digest = file_digest(args.evidence_pub)
    permit_digest = file_digest(args.permit_pub)
    if evidence_digest == permit_digest:
        raise SystemExit("evidence and permit keys must differ")
    # The root public-key digest (sha256 of the root signing key) is pinned at
    # ``root.public_key_digest``. Verify it against the actual key file so the
    # pin is a live binding, not a dangling scalar: a stale or mistyped value
    # would otherwise silently disable C0 root-approval verification.
    root_public_key_digest = gate_digest(gates, "public_key_digest")
    root_public_key_rel = re.search(
        r"^root:\n(?:[ \t]+\S+:.*\n)*?[ \t]+public_key:\s*(\S+)\s*$", gates, re.MULTILINE
    )
    if root_public_key_rel is None:
        raise SystemExit("missing root.public_key in gates.lock")
    root_public_key_path = repo / root_public_key_rel.group(1)
    if not root_public_key_path.is_file():
        raise SystemExit(f"root public key is missing: {root_public_key_path}")
    root_public_key_actual = file_digest(root_public_key_path)
    trustees = args.trustees.read_text(encoding="utf-8")
    root_fingerprint = re.search(r"fingerprint:\s*\"?([0-9a-f:]+)\"?", trustees)

    code_pins, marker_gaps = code_pins_scope(repo, gates)
    if code_pins:
        scripts_missing = missing_files(repo, GATE_SCRIPT_FILES)
        workflows_missing = missing_files(repo, GATE_WORKFLOW_FILES)
        # No change policy here: a broad `scripts/**` R2 match must not accept a
        # new script. New entries are pinned in GATE_SCRIPT_FILES or listed in
        # GATE_R2_ALLOWLIST; anything else fails closed.
        scripts_extra = extra_gate_files(
            repo,
            GATE_SCRIPT_PATTERNS,
            GATE_SCRIPT_FILES + GATE_R2_ALLOWLIST + GATE_UNPINNED_DEV,
        )
        workflows_extra = extra_gate_files(repo, GATE_WORKFLOW_PATTERNS, GATE_WORKFLOW_FILES)
    else:
        scripts_missing = []
        workflows_missing = []
        scripts_extra = []
        workflows_extra = []
    r2_allowlist_c0 = (
        sorted(
            path
            for path in GATE_R2_ALLOWLIST + GATE_UNPINNED_DEV
            if policy_is_c0(path, change_policy)
        )
        if change_policy is not None
        else []
    )

    schema_pins = {
        "change-contract": repo / "spec/admission/schemas/change-contract.schema.json",
        "evidence-bundle": repo / "spec/admission/schemas/evidence-bundle.schema.json",
        "merge-permit": repo / "spec/admission/schemas/merge-permit.schema.json",
        "policy-decision": repo / "spec/admission/schemas/policy-decision.schema.json",
        "receipt": repo / "spec/admission/schemas/receipt.schema.json",
        "root-approval": repo / "spec/admission/schemas/root-approval.schema.json",
    }
    checks = {
        "evidence-policy": evidence_digest == policy["evidence"]["digest"],
        "permit-policy": permit_digest == policy["permit"]["digest"],
        "evidence-gates": gate_digest(gates, "evidence_public_key_digest") == evidence_digest,
        "permit-gates": gate_digest(gates, "permit_public_key_digest") == permit_digest,
        "root-fingerprint": bool(root_fingerprint)
        and root_fingerprint.group(1) == policy["root_fingerprint"],
        "root-public-key-digest": root_public_key_digest == root_public_key_actual,
        "gate-r2-allowlist-safe": not r2_allowlist_c0,
        "max-permit-ttl": valid_max_permit_ttl(policy),
        "self-hosted-marker": not marker_gaps,
    }
    if code_pins:
        verifier_path = repo / "src/change_harness/verification/verify.py"
        checks["verifier-pin"] = verifier_path.is_file() and gate_digest(
            gates, "verifier_digest"
        ) == file_digest(verifier_path)
        checks["gate-scripts-present"] = not scripts_missing
        checks["gate-workflows-present"] = not workflows_missing
        checks["gate-scripts-extra"] = not scripts_extra
        checks["gate-workflows-extra"] = not workflows_extra
        checks["gate-scripts"] = not scripts_missing and gate_digest(
            gates, "gate_scripts_digest"
        ) == directory_digest(repo, GATE_SCRIPT_FILES)
        checks["gate-workflows"] = not workflows_missing and gate_digest(
            gates, "gate_workflows_digest"
        ) == directory_digest(repo, GATE_WORKFLOW_FILES)
        for name, path in schema_pins.items():
            checks[f"schema-{name}"] = gate_digest(gates, name) == file_digest(path)
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        print(
            json.dumps(
                {
                    "ok": False,
                    "code_pins_checked": code_pins,
                    "failed": failed,
                    "stale_code_pins": stale_code_pins(repo, gates),
                    "missing": scripts_missing + workflows_missing,
                    "extra": scripts_extra + workflows_extra,
                    "r2_allowlist_c0": r2_allowlist_c0,
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "code_pins_checked": code_pins,
                "evidence": evidence_digest,
                "permit": permit_digest,
                "gate_scripts": directory_digest(repo, GATE_SCRIPT_FILES) if code_pins else None,
                "gate_workflows": directory_digest(repo, GATE_WORKFLOW_FILES)
                if code_pins
                else None,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
