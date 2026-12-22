"""Draft PRs must not run or fail the change-harness enforce pipeline."""

from __future__ import annotations

import argparse
import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _job_block(text: str, name: str) -> str:
    marker = f"\n  {name}:\n"
    start = text.index(marker) + 1
    end = len(text)
    for index in range(start + len(marker), len(text)):
        if text[index : index + 3] == "\n  ":
            tail = text[index + 3 :]
            if tail and not tail.startswith((" ", "\n")):
                if tail.split(":", 1)[0].replace("_", "").replace("-", "").isalnum():
                    end = index + 1
                    break
    return text[start:end]


class DraftGuardWorkflowTests(unittest.TestCase):
    def test_pr_and_verify_reusable_jobs_skip_drafts(self) -> None:
        guard = "if: github.event_name != 'pull_request' || github.event.pull_request.draft == false"
        pr = _job_block((WORKFLOWS / "change-harness-pr.yml").read_text(encoding="utf-8"), "preflight")
        verify = _job_block((WORKFLOWS / "change-harness-verify.yml").read_text(encoding="utf-8"), "verify")
        self.assertIn(guard, pr)
        self.assertIn(guard, verify)

    def test_enforce_resolves_draft_before_work_and_skips_all_gated_jobs(self) -> None:
        text = (WORKFLOWS / "change-harness-enforce.yml").read_text(encoding="utf-8")
        draft = _job_block(text, "draft")
        self.assertIn("outputs:", draft)
        self.assertIn("is_draft: ${{ steps.resolve.outputs.is_draft }}", draft)
        self.assertIn("actions/runs/$RUN_ID", draft)
        self.assertIn("/pulls/$pr", draft)
        self.assertIn("skipping enforce and verdict", draft)
        for job in ("inspect", "classify", "test", "verify", "merge"):
            block = _job_block(text, job)
            self.assertIn("is_draft != 'true'", block, job)
            self.assertIn("needs:", block, job)
            self.assertIn("draft", block, job)
        upload = _job_block(text, "root-approval-upload")
        self.assertNotIn("needs: draft", upload)
        self.assertNotIn("is_draft", upload)

    def test_consumer_init_generates_draft_guard_and_ready_for_review_trigger(self) -> None:
        consumer_init = _load("consumer_init_draft_guard_test", REPO / "scripts" / "consumer_init.py")
        args = argparse.Namespace(
            repo="owner/consumer",
            mode="enforce",
            autonomy="R1",
            runner='["ubuntu-latest"]',
            external_tests="",
            risk_policy="",
            mechanism="token",
            ref="0" * 40,
            distribution_repo="Agentic-Harness-Stack/change-harness",
            distribution_ref="0" * 40,
            onboard_secret=None,
            mechanism_token_secret=None,
        )
        detection = argparse.Namespace(python_extras=(), source_paths=("src",))
        # Use _distribution_* readers from generated defaults if the namespace
        # fields above are not the ones this revision reads.
        try:
            rendered = consumer_init.render_pr_workflow(args, "profiles/change-harness.json", detection)
        except AttributeError as exc:
            self.fail(f"render_pr_workflow namespace mismatch: {exc}")
        self.assertIn(
            "types: [opened, synchronize, reopened, ready_for_review]",
            rendered,
        )
        self.assertGreaterEqual(rendered.count("if: github.event.pull_request.draft == false"), 2)
        self.assertIn("  change-harness-pr:\n    if: github.event.pull_request.draft == false", rendered)
        self.assertIn("  change-harness-verify:\n    if: github.event.pull_request.draft == false", rendered)


if __name__ == "__main__":
    unittest.main()
