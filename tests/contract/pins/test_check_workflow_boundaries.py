from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPT = repo_root() / 'scripts' / 'check_workflow_boundaries.py'

VALID = '''\
name: valid
on:
  pull_request:
permissions:
  contents: read
jobs:
  privileged:
    runs-on: ubuntu-latest
    environment: admission
    steps:
      - uses: actions/checkout@v4
        with:
          ref: main
      - name: materialize
        env:
          APP_KEY: ${{ secrets.CHANGE_HARNESS_APP_PRIVATE_KEY }}
        run: echo materialize
'''

NEGATED_EXPRESSION = '''\
name: negated
on:
  workflow_run:
    workflows: [evidence]
    types: [completed]
permissions:
  contents: read
jobs:
  ordinary:
    if: !inputs.root_approval_upload
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          ref: main
  privileged:
    if: !inputs.root_approval_upload
    runs-on: ubuntu-latest
    steps:
      - name: materialize
        env:
          APP_KEY: ${{ secrets.CHANGE_HARNESS_APP_PRIVATE_KEY }}
        run: echo materialize
'''

ANCHORED = '''\
name: anchored
on:
  pull_request:
permissions:
  contents: read
jobs:
  build:
    runs-on: ubuntu-latest
    defaults: &base
      shell: bash
    steps:
      - uses: actions/checkout@v4
'''

MISSING_ENVIRONMENT = '''\
name: missing
on:
  pull_request:
jobs:
  privileged:
    runs-on: ubuntu-latest
    steps:
      - name: materialize
        env:
          APP_KEY: ${{ secrets.CHANGE_HARNESS_APP_PRIVATE_KEY }}
        run: echo materialize
'''

REUSABLE_CALL = '''\
name: reusable-call
on:
  workflow_run:
    workflows: [change-harness-pr]
    types: [completed]
jobs:
  enforce:
    uses: Agentic-Harness-Stack/change-harness/.github/workflows/change-harness-enforce.yml@0123456789abcdef0123456789abcdef01234567
    with:
      mode: enforce
    secrets:
      mechanism_token: ${{ secrets.MECHANISM_TOKEN }}
      CHANGE_HARNESS_APP_ID: ${{ secrets.CHANGE_HARNESS_APP_ID }}
      CHANGE_HARNESS_EVIDENCE_KEY: ${{ secrets.CHANGE_HARNESS_EVIDENCE_KEY }}
'''

REUSABLE_CALL_UNPINNED = '''\
name: reusable-unpinned
on:
  workflow_run:
    workflows: [change-harness-pr]
    types: [completed]
jobs:
  enforce:
    uses: Agentic-Harness-Stack/change-harness/.github/workflows/change-harness-enforce.yml@main
    secrets:
      CHANGE_HARNESS_APP_ID: ${{ secrets.CHANGE_HARNESS_APP_ID }}
'''

REUSABLE_CALL_DYNAMIC_SECRET = '''\
name: reusable-dynamic
on:
  workflow_run:
    workflows: [change-harness-pr]
    types: [completed]
jobs:
  enforce:
    uses: Agentic-Harness-Stack/change-harness/.github/workflows/change-harness-enforce.yml@0123456789abcdef0123456789abcdef01234567
    secrets:
      CHANGE_HARNESS_APP_ID: ${{ secrets[format('CHANGE_HARNESS_{0}', 'APP_ID')] }}
'''

# Same file name, same 40-hex pin shape, but a different owner/repo: without
# the owner/repo check the forwarding allowance hands the admission
# environment's secrets to a workflow the attacker controls.
REUSABLE_CALL_FOREIGN_REPO = '''\
name: reusable-foreign-repo
on:
  workflow_run:
    workflows: [change-harness-pr]
    types: [completed]
jobs:
  enforce:
    uses: attacker/evil/.github/workflows/change-harness-enforce.yml@0123456789abcdef0123456789abcdef01234567
    secrets:
      mechanism_token: ${{ secrets.MECHANISM_TOKEN }}
      CHANGE_HARNESS_APP_ID: ${{ secrets.CHANGE_HARNESS_APP_ID }}
      CHANGE_HARNESS_APP_PRIVATE_KEY: ${{ secrets.CHANGE_HARNESS_APP_PRIVATE_KEY }}
      CHANGE_HARNESS_EVIDENCE_KEY: ${{ secrets.CHANGE_HARNESS_EVIDENCE_KEY }}
      CHANGE_HARNESS_PERMIT_KEY: ${{ secrets.CHANGE_HARNESS_PERMIT_KEY }}
      CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY: ${{ secrets.CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY }}
'''

PULL_REQUEST_TARGET = '''\
name: target
on:
  pull_request_target:
    branches: [main]
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
'''

PR_HEAD_CHECKOUT = '''\
name: pr-head
on:
  pull_request:
jobs:
  privileged:
    runs-on: ubuntu-latest
    environment: admission
    steps:
      - uses: actions/checkout@v4
        with:
          ref: %s
      - name: materialize
        env:
          APP_KEY: ${{ secrets.CHANGE_HARNESS_APP_PRIVATE_KEY }}
        run: echo materialize
'''

PR_HEAD_IN_ENV = '''\
name: pr-head-env
on:
  pull_request:
jobs:
  privileged:
    runs-on: ubuntu-latest
    environment: admission
    steps:
      - name: fetch head
        env:
          HEAD: ${{ %s }}
        run: git fetch origin "$HEAD"
'''

PR_HEAD_IN_RUNS_ON = '''\
name: pr-head-runs-on
on:
  workflow_run:
    workflows: [evidence]
    types: [completed]
jobs:
  privileged:
    runs-on: ${{ github.event_name == 'pull_request' && github.event.pull_request.head.repo.fork && 'ubuntu-latest' || 'ubuntu-latest' }}
    environment: admission
    steps:
      - uses: actions/checkout@v4
        with:
          ref: main
'''

PR_HEAD_IN_RUN = '''\
name: pr-head-run
on:
  pull_request:
jobs:
  privileged:
    runs-on: ubuntu-latest
    environment: admission
    steps:
      - name: checkout head in shell
        run: git checkout ${{ %s }}
'''

PR_HEAD_IN_WITH = '''\
name: pr-head-with
on:
  pull_request:
jobs:
  privileged:
    runs-on: ubuntu-latest
    environment: admission
    steps:
      - uses: some/action@v1
        with:
          ref: ${{ %s }}
'''

PR_HEAD_KEYLESS = '''\
name: keyless
on:
  pull_request:
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - run: git checkout ${{ github.event.pull_request.head.sha }}
'''

DYNAMIC_SECRET_FORMAT = '''\
name: dynamic-secret-format
on:
  pull_request:
jobs:
  privileged:
    runs-on: ubuntu-latest
    steps:
      - run: echo ${{ secrets[format('CHANGE_HARNESS_{0}', 'APP_PRIVATE_KEY')] }}
'''

DYNAMIC_SECRET_INDEX = '''\
name: dynamic-secret-index
on:
  pull_request:
jobs:
  privileged:
    runs-on: ubuntu-latest
    steps:
      - run: echo ${{ secrets[env.SECRET_NAME] }}
'''

BRACKET_SECRET = '''\
name: bracket-secret
on:
  pull_request:
jobs:
  privileged:
    runs-on: ubuntu-latest
    steps:
      - run: echo ${{ secrets['CHANGE_HARNESS_APP_PRIVATE_KEY'] }}
'''

WILDCARD_SECRET = '''\
name: wildcard-secret
on:
  pull_request:
jobs:
  privileged:
    runs-on: ubuntu-latest
    steps:
      - run: echo ${{ secrets.foo_CHANGE_HARNESS_bar }}
'''

UNRELATED_SECRET = '''\
name: unrelated-secret
on:
  pull_request:
jobs:
  plain:
    runs-on: ubuntu-latest
    steps:
      - run: echo ${{ secrets.SOME_OTHER_TOKEN }}
'''

ADMISSION_DYNAMIC_SECRET = '''\
name: allowed-dynamic-secret
on:
  pull_request:
jobs:
  privileged:
    runs-on: ubuntu-latest
    environment: admission
    steps:
      - run: echo ${{ secrets[format('CHANGE_HARNESS_{0}', 'APP_PRIVATE_KEY')] }}
'''
MALFORMED = '''\
name: broken
on:
  pull_request:
jobs:
  build
    runs-on: ubuntu-latest
'''

MULTIPLE_JOBS = '''\
name: multi
on:
  pull_request:
jobs:
  allowed:
    runs-on: ubuntu-latest
    environment: admission
    steps:
      - run: echo ${{ secrets.CHANGE_HARNESS_ALLOWED }}
  denied:
    runs-on: ubuntu-latest
    steps:
      - run: echo ${{ secrets.CHANGE_HARNESS_DENIED }}
  plain:
    runs-on: ubuntu-latest
    steps:
      - run: echo hello
'''

CUSTOM_ENVIRONMENT = '''\
name: custom
on:
  pull_request:
jobs:
  privileged:
    runs-on: ubuntu-latest
    environment: production
    steps:
      - name: materialize
        env:
          APP_KEY: ${{ secrets.CHANGE_HARNESS_APP_PRIVATE_KEY }}
        run: echo materialize
'''

def run_checker(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), '--root', str(root), *args],
        check=False,
        capture_output=True,
        text=True,
        encoding='utf-8',
    )


def write_workflow(root: Path, filename: str, body: str) -> Path:
    path = root / '.github' / 'workflows' / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(body), encoding='utf-8')
    return path


def failure_lines(stdout: str) -> list[str]:
    return [line for line in stdout.splitlines() if line.startswith('FAIL .')]


class WorkflowBoundaryTests(unittest.TestCase):
    def test_valid_workflow_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'valid.yml', VALID)
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('PASS .github/workflows/valid.yml', result.stdout)
            self.assertNotIn('FAIL', result.stdout)

    def test_missing_environment_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'missing.yml', MISSING_ENVIRONMENT)
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('FAIL .github/workflows/missing.yml:5:', result.stdout)
            self.assertIn('no job-level environment', result.stdout)
            self.assertIn("expected 'admission'", result.stdout)

    def test_reusable_enforce_call_may_forward_environment_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'reusable.yml', REUSABLE_CALL)
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('PASS .github/workflows/reusable.yml', result.stdout)

    def test_reusable_call_requires_a_pinned_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'unpinned.yml', REUSABLE_CALL_UNPINNED)
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('no job-level environment', result.stdout)

    def test_reusable_call_rejects_dynamic_secret_forwarding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'dynamic.yml', REUSABLE_CALL_DYNAMIC_SECRET)
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('not a simple secrets expression', result.stdout)

    def test_reusable_call_rejects_a_foreign_target_repository(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'foreign.yml', REUSABLE_CALL_FOREIGN_REPO)
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            # The forwarding allowance must not apply: the job falls back to the
            # normal environment rule, which is what a secrets-forwarding job
            # without a job-level environment triggers.
            self.assertIn('no job-level environment', result.stdout)

    def test_pull_request_target_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'target.yml', PULL_REQUEST_TARGET)
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('FAIL .github/workflows/target.yml:3:', result.stdout)
            self.assertIn('pull_request_target', result.stdout)

    def test_environment_job_pr_head_reference_fails(self) -> None:
        cases = (
            ('github.event.pull_request.head.sha', 'github.event.pull_request.head'),
            ('github.event.workflow_run.head_sha', 'workflow_run.head_sha'),
            ('github.event.workflow_run.pull_requests[0].head.sha', 'head.sha'),
            ('head.sha', 'head.sha'),
            ('refs/pull/42/merge', 'refs/pull'),
            ('pull/42/head', 'pull/<n>/head|merge'),
            ('pull/42/merge', 'pull/<n>/head|merge'),
        )
        for ref, expected_pattern in cases:
            with self.subTest(ref=ref):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    write_workflow(root, 'pr-head.yml', PR_HEAD_CHECKOUT % ref)
                    result = run_checker(root)
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn('FAIL .github/workflows/pr-head.yml:11:', result.stdout)
                    self.assertIn('checks out or references PR head/ref', result.stdout)
                    self.assertIn(expected_pattern, result.stdout)

    def test_environment_job_pr_head_in_runner_selector_is_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'pr-head-runs-on.yml', PR_HEAD_IN_RUNS_ON)
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('PASS .github/workflows/pr-head-runs-on.yml', result.stdout)

    def test_environment_job_pr_head_reference_outside_checkout_fails(self) -> None:
        cases = (
            ('env', PR_HEAD_IN_ENV, 'github.event.workflow_run.head_sha', 'workflow_run.head_sha'),
            ('run', PR_HEAD_IN_RUN, 'github.event.pull_request.head.sha', 'github.event.pull_request.head'),
            ('with', PR_HEAD_IN_WITH, 'github.event.workflow_run.head_sha', 'workflow_run.head_sha'),
            ('run-refs', PR_HEAD_IN_RUN, 'refs/pull/42/merge', 'refs/pull'),
            ('run-pull', PR_HEAD_IN_RUN, 'pull/42/head', 'pull/<n>/head|merge'),
        )
        for name, template, ref, expected_pattern in cases:
            with self.subTest(case=name):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    write_workflow(root, 'pr-head.yml', template % ref)
                    result = run_checker(root)
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn('FAIL .github/workflows/pr-head.yml:', result.stdout)
                    self.assertIn('checks out or references PR head/ref', result.stdout)
                    self.assertIn(expected_pattern, result.stdout)

    def test_keyless_job_pr_head_reference_is_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'keyless.yml', PR_HEAD_KEYLESS)
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('PASS .github/workflows/keyless.yml', result.stdout)

    def test_dynamic_secret_access_requires_environment(self) -> None:
        cases = (
            ('format', DYNAMIC_SECRET_FORMAT, 'dynamic secrets[...]'),
            ('index', DYNAMIC_SECRET_INDEX, 'dynamic secrets[...]'),
            ('bracket', BRACKET_SECRET, 'dynamic secrets[...]'),
            ('wildcard', WILDCARD_SECRET, 'secrets.CHANGE_HARNESS_*'),
        )
        for name, body, expected_label in cases:
            with self.subTest(case=name):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    write_workflow(root, 'dynamic.yml', body)
                    result = run_checker(root)
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn('FAIL .github/workflows/dynamic.yml:5:', result.stdout)
                    self.assertIn('no job-level environment', result.stdout)
                    self.assertIn(expected_label, result.stdout)

    def test_unrelated_secret_is_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'unrelated.yml', UNRELATED_SECRET)
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('PASS .github/workflows/unrelated.yml', result.stdout)

    def test_dynamic_secret_access_is_allowed_in_admission(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'allowed-dynamic.yml', ADMISSION_DYNAMIC_SECRET)
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('PASS .github/workflows/allowed-dynamic.yml', result.stdout)

    def test_malformed_yaml_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'broken.yml', MALFORMED)
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('FAIL .github/workflows/broken.yml:5:', result.stdout)
            self.assertIn('cannot parse workflow safely', result.stdout)
            self.assertIn('PyYAML', result.stdout)


    def test_negated_expression_is_not_read_as_a_yaml_tag(self) -> None:
        """`if: !inputs.x` is a GitHub expression, not an alias or tag.

        A guard that fails closed on `!` rejects the whole file, so a real
        negated condition in a tracked workflow would block every PR that
        touches it. The step still has to be judged on its own merits, so
        the expected result here is the unrelated missing-environment
        finding, not a parse failure.
        """

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'negated.yml', NEGATED_EXPRESSION)
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('FAIL .github/workflows/negated.yml:16:', result.stdout)
            self.assertIn("expected 'admission'", result.stdout)
            self.assertNotIn('cannot parse workflow safely', result.stdout)

    def test_yaml_anchor_still_fails_closed(self) -> None:
        """Dropping `!` from the reserved set must not open the anchor door."""

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'anchored.yml', ANCHORED)
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('FAIL .github/workflows/anchored.yml:9:', result.stdout)
            self.assertIn('anchors and aliases are unsupported', result.stdout)
    def test_multiple_jobs_are_checked_independently(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'multi.yml', MULTIPLE_JOBS)
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            fails = failure_lines(result.stdout)
            self.assertEqual(len(fails), 1, result.stdout)
            self.assertIn('FAIL .github/workflows/multi.yml:10:', fails[0])
            self.assertIn('denied', fails[0])
            self.assertNotIn('allowed', fails[0])

    def test_environment_name_is_configurable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'custom.yml', CUSTOM_ENVIRONMENT)
            default = run_checker(root)
            self.assertEqual(default.returncode, 1, default.stdout + default.stderr)
            self.assertIn("expected 'admission'", default.stdout)
            allowed = run_checker(root, '--environment', 'production')
            self.assertEqual(allowed.returncode, 0, allowed.stdout + allowed.stderr)
            self.assertIn('PASS .github/workflows/custom.yml', allowed.stdout)

    def test_every_workflow_file_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'valid.yml', VALID)
            write_workflow(root, 'target.yml', PULL_REQUEST_TARGET)
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('PASS .github/workflows/valid.yml', result.stdout)
            self.assertIn('FAIL .github/workflows/target.yml', result.stdout)

    def test_missing_workflow_directory_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('FAIL .github/workflows:1:', result.stdout)
            self.assertIn('workflow directory not found', result.stdout)


if __name__ == '__main__':
    unittest.main()
