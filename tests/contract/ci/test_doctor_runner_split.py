from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "doctor.py"


def load_doctor():
    spec = importlib.util.spec_from_file_location("doctor_runner_split_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def job(name: str, inputs: dict[str, str]) -> str:
    lines = [f"  {name}:", "    uses: owner/harness/.github/workflows/x.yml@" + "a" * 40, "    with:"]
    for key, value in inputs.items():
        lines.append(f"      {key}: {value}")
    return "\n".join(lines) + "\n"


def caller(*jobs: str) -> str:
    return "name: change-harness-enforce\n\njobs:\n" + "".join(jobs)


class DoctorRunnerSplitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.doctor = load_doctor()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.workflows = self.root / ".github" / "workflows"
        self.workflows.mkdir(parents=True)

    def write(self, name: str, body: str) -> None:
        (self.workflows / name).write_text(body, encoding="utf-8")

    def check(self):
        return self.doctor.check_runner_split(self.root)

    def test_missing_callers_skip(self) -> None:
        status, _ = self.check()
        self.assertEqual(status, self.doctor.SKIP)

    def test_verdict_caller_without_trusted_runner_warns_for_self_hosted(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            caller(job("change-harness-enforce", {"runner": "'[\"self-hosted\", \"ecs\"]'"})),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN)
        self.assertIn("trusted_runner", reason)

    def test_hosted_default_without_trusted_runner_passes(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            caller(job("change-harness-enforce", {"runner": "'[\"ubuntu-latest\"]'"})),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.PASS)
        self.assertIn("trusted_runner", reason)

    def test_unknown_custom_runner_is_not_treated_as_hosted(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            caller(job("change-harness-enforce", {"runner": "'[\"ecs\"]'"})),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN)
        self.assertIn("trusted_runner", reason)

    def test_malformed_nonempty_trusted_runner_warns_even_for_hosted(self) -> None:
        for raw in ("github-hosted", "not-json", "'[\"self-hosted\"']'"[:-1]):
            with self.subTest(raw=raw):
                self.write(
                    "change-harness-verdict.yml",
                    caller(
                        job(
                            "change-harness-enforce",
                            {"runner": "'[\"ubuntu-latest\"]'", "trusted_runner": raw},
                        )
                    ),
                )
                status, reason = self.check()
                self.assertEqual(status, self.doctor.WARN)
                self.assertIn("malformed trusted_runner", reason)

    def test_double_quoted_escaped_json_scalar_is_decoded(self) -> None:
        # JSON-escaped inside a YAML double-quoted scalar:
        quoted = '"[' + chr(92) + '"ubuntu-latest' + chr(92) + '"]"'
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {
                        "runner": "'[\"ubuntu-latest\"]'",
                        "trusted_runner": quoted,
                    },
                )
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.PASS, reason)

    def test_identical_reordered_labels_warn(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {
                        "runner": "'[\"self-hosted\", \"ecs\"]'",
                        "trusted_runner": "'[\"ecs\", \"self-hosted\"]'",
                    },
                )
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN)
        self.assertIn("overlap by label containment", reason)

    def test_trusted_selector_subset_of_untrusted_warns(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {
                        "runner": "'[\"self-hosted\", \"ecs\"]'",
                        "trusted_runner": "'[\"self-hosted\"]'",
                    },
                )
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN)
        self.assertIn("overlap by label containment", reason)

    def test_empty_or_commented_trusted_runner_does_not_satisfy_separation(self) -> None:
        for value in ("''", "# disabled", ""):
            with self.subTest(value=value):
                self.write(
                    "change-harness-verdict.yml",
                    caller(
                        job(
                            "change-harness-enforce",
                            {
                                "runner": "'[\"self-hosted\", \"ecs\"]'",
                                "trusted_runner": value,
                            },
                        )
                    ),
                )
                status, reason = self.check()
                self.assertEqual(status, self.doctor.WARN)
                self.assertIn("trusted_runner", reason)

    def test_pr_only_tree_skips_instead_of_passing(self) -> None:
        self.write(
            "change-harness-pr.yml",
            caller(job("change-harness-pr", {"runner": "'[\"self-hosted\", \"ecs\"]'"})),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.SKIP)
        self.assertIn("verdict caller", reason)

    def test_self_hosting_marker_skips(self) -> None:
        (self.root / "root").mkdir()
        (self.root / "root" / "self-hosted.json").write_text("{}\n", encoding="utf-8")
        self.write(
            "change-harness-verdict.yml",
            "on:\n  workflow_call:\nname: change-harness-verdict\n",
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.SKIP)
        self.assertIn("self-hosting", reason)

    def test_separated_callers_pass(self) -> None:
        self.write(
            "change-harness-pr.yml",
            caller(job("change-harness-pr", {"runner": "'[\"self-hosted\", \"ecs\"]'"})),
        )
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {
                        "runner": "'[\"self-hosted\", \"ecs\"]'",
                        "trusted_runner": "'[\"self-hosted\", \"trusted\"]'",
                    },
                )
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN, reason)
        self.assertIn("unverified", reason)

    def test_pr_caller_matching_trusted_pool_warns(self) -> None:
        self.write(
            "change-harness-pr.yml",
            caller(job("change-harness-pr", {"runner": "'[\"self-hosted\", \"ecs\"]'"})),
        )
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {
                        "runner": "'[\"ubuntu-latest\"]'",
                        "trusted_runner": "'[\"self-hosted\", \"ecs\"]'",
                    },
                )
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN)
        self.assertIn("overlaps trusted pool", reason)

    def test_unsafe_upload_job_is_validated_separately(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {
                        "runner": "'[\"self-hosted\", \"ecs\"]'",
                        "trusted_runner": "'[\"self-hosted\", \"trusted\"]'",
                    },
                ),
                job("root-approval-upload", {"runner": "'[\"self-hosted\", \"ecs\"]'"}),
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN)
        self.assertIn("root-approval-upload", reason)

    def test_upload_job_trusted_separation_passes(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {
                        "runner": "'[\"self-hosted\", \"ecs\"]'",
                        "trusted_runner": "'[\"self-hosted\", \"trusted\"]'",
                    },
                ),
                job(
                    "root-approval-upload",
                    {
                        "runner": "'[\"self-hosted\", \"ecs\"]'",
                        "trusted_runner": "'[\"self-hosted\", \"trusted\"]'",
                    },
                ),
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN, reason)
        self.assertIn("unverified", reason)

    def test_upload_job_with_hosted_default_passes(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {"runner": "'[\"ubuntu-latest\"]'"},
                ),
                job("root-approval-upload", {"root_approval_upload": "true"}),
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.PASS, reason)

    def test_quoted_empty_trusted_runner_is_valid_fallback_for_hosted(self) -> None:
        for value in ("''", '""'):
            with self.subTest(value=value):
                self.write(
                    "change-harness-verdict.yml",
                    caller(
                        job(
                            "change-harness-enforce",
                            {"runner": "'[\"ubuntu-latest\"]'", "trusted_runner": value},
                        )
                    ),
                )
                status, reason = self.check()
                self.assertEqual(status, self.doctor.PASS, reason)

    def test_untrusted_selector_containing_trusted_pool_warns(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {
                        "runner": "'[\"self-hosted\"]'",
                        "trusted_runner": "'[\"self-hosted\", \"trusted\"]'",
                    },
                )
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN)
        self.assertIn("overlap", reason)

    def test_label_comparison_is_case_insensitive(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {
                        "runner": "'[\"self-hosted\", \"ecs\"]'",
                        "trusted_runner": "'[\"self-hosted\", \"ECS\"]'",
                    },
                )
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN)
        self.assertIn("overlap", reason)

    def test_pr_verify_job_selector_is_also_checked(self) -> None:
        self.write(
            "change-harness-pr.yml",
            caller(
                job("change-harness-pr", {"runner": "'[\"self-hosted\", \"ecs\"]'"}),
                job(
                    "change-harness-verify",
                    {"runner": "'[\"self-hosted\", \"trusted\"]'"},
                ),
            ),
        )
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {
                        "runner": "'[\"ubuntu-latest\"]'",
                        "trusted_runner": "'[\"self-hosted\", \"trusted\"]'",
                    },
                )
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN)
        self.assertIn("change-harness-verify", reason)

    def test_pr_selector_more_specific_than_trusted_pool_warns(self) -> None:
        self.write(
            "change-harness-pr.yml",
            caller(
                job(
                    "change-harness-pr",
                    {"runner": "'[\"self-hosted\", \"trusted\", \"linux\"]'"},
                )
            ),
        )
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {
                        "runner": "'[\"ubuntu-latest\"]'",
                        "trusted_runner": "'[\"self-hosted\", \"trusted\"]'",
                    },
                )
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN)
        self.assertIn("overlaps trusted pool", reason)

    def test_upload_selector_containing_untrusted_runner_warns(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {
                        "runner": "'[\"self-hosted\", \"ecs\"]'",
                        "trusted_runner": "'[\"self-hosted\", \"trusted\"]'",
                    },
                ),
                job(
                    "root-approval-upload",
                    {
                        "runner": "'[\"ubuntu-latest\"]'",
                        "trusted_runner": "'[\"self-hosted\", \"ecs\", \"upload\"]'",
                    },
                ),
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN)
        self.assertIn("root-approval-upload", reason)

    def test_explicit_empty_upload_runner_warns(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            caller(
                job(
                    "change-harness-enforce",
                    {
                        "runner": "'[\"ubuntu-latest\"]'",
                    },
                ),
                job("root-approval-upload", {"runner": "''", "root_approval_upload": "true"}),
            ),
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN)
        self.assertIn("invalid or empty runner", reason)

    def test_omitted_runner_defaults_to_hosted(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            "jobs:\n  change-harness-enforce:\n    uses: owner/harness/.github/workflows/x.yml@" + "a" * 40 + "\n    with:\n      source_paths: x\n",
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.PASS, reason)

    def test_comments_on_headers_and_selectors_are_ignored(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            "jobs: # admission jobs\n  change-harness-enforce: # admission\n    uses: x\n    with: # inputs\n      runner: '[\"ubuntu-latest\"]' # hosted\n",
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.PASS, reason)

    def test_commented_self_hosted_caller_is_recognized(self) -> None:
        self.write(
            "change-harness-verdict.yml",
            "jobs: # admission jobs\n  change-harness-enforce: # admission\n    uses: x\n    with: # inputs\n      runner: '[\"self-hosted\", \"ecs\"]' # pool\n",
        )
        status, reason = self.check()
        self.assertEqual(status, self.doctor.WARN)
        self.assertIn("trusted_runner", reason)


if __name__ == "__main__":
    unittest.main()
