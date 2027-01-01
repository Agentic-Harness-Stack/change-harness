"""The generated enforce caller must serialize per head instead of cancelling.

Issue #1358: one PR push fires both ``change-harness-pr`` and
``reviewer-evidence`` workflow_run events. The generated caller put both into
one ``change-harness-verdict-<pr>`` concurrency group with
``cancel-in-progress: true``, so the two runs cancelled each other and the
latest head ended with no ``change-harness/verdict`` status at all.

These guards pin the fix in the rendered template: the group includes the
head SHA, cancelling is off, and the dispatch upload fallback still gets a
group unique to its own run id.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location(
        "consumer_init_enforce_concurrency_test", REPO / "scripts" / "consumer_init.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


MODULE = _load()


def _verdict_text() -> str:
    args = SimpleNamespace(
        repo="owner/consumer",
        mode="enforce",
        autonomy="R1",
        runner="github-hosted",
        python_extras="",
        external_tests="",
        risk_policy="",
        public_action=True,
        distribution_repo="public/change-harness",
        distribution_ref="a" * 40,
    )
    detection = SimpleNamespace(package_managers=("pip",), python_extras=(), source_paths=("src",))
    return MODULE.render_verdict_workflow(args, "profiles/x.json", detection)


def _concurrency_block(text: str) -> str:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "concurrency:")
    block: list[str] = []
    for line in lines[start + 1 :]:
        if line and not line.startswith(" "):
            break
        block.append(line)
    return "\n".join(block)


class EnforceCallerConcurrencyTests(unittest.TestCase):
    def test_group_keyed_by_pull_request_and_head_without_cancelling(self):
        block = _concurrency_block(_verdict_text())
        self.assertIn("github.event.workflow_run.pull_requests[0].number", block)
        self.assertIn("github.event.workflow_run.head_sha", block)
        self.assertIn("cancel-in-progress: false", block)
        self.assertNotIn("cancel-in-progress: true", block)

    def test_dispatch_upload_group_stays_unique_per_run(self):
        block = _concurrency_block(_verdict_text())
        self.assertIn("format('upload-{0}', github.run_id)", block)
        # head_sha is absent on workflow_dispatch, so the second key falls back
        # to the run id and the upload never shares a group with evidence runs.
        self.assertIn("github.event.workflow_run.head_sha || github.run_id", block)

    def test_template_version_matches_detection(self):
        from change_harness.local_ui import detection

        self.assertEqual(
            detection.CURRENT_WORKFLOW_TEMPLATE_VERSION, MODULE.WORKFLOW_TEMPLATE_VERSION
        )


if __name__ == "__main__":
    unittest.main()
