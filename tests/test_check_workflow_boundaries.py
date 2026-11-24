from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'check_workflow_boundaries.py'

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

    def test_pull_request_target_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'target.yml', PULL_REQUEST_TARGET)
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('FAIL .github/workflows/target.yml:3:', result.stdout)
            self.assertIn('pull_request_target', result.stdout)

    def test_environment_job_pr_head_checkout_fails(self) -> None:
        cases = (
            ('github.event.pull_request.head.sha', 'github.event.pull_request.head'),
            ('head.sha', 'head.sha'),
            ('refs/pull/42/merge', 'refs/pull'),
        )
        for ref, expected_pattern in cases:
            with self.subTest(ref=ref):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    write_workflow(root, 'pr-head.yml', PR_HEAD_CHECKOUT % ref)
                    result = run_checker(root)
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn('FAIL .github/workflows/pr-head.yml:11:', result.stdout)
                    self.assertIn('checks out PR head/ref', result.stdout)
                    self.assertIn(expected_pattern, result.stdout)

    def test_malformed_yaml_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_workflow(root, 'broken.yml', MALFORMED)
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn('FAIL .github/workflows/broken.yml:5:', result.stdout)
            self.assertIn('cannot parse workflow safely', result.stdout)
            self.assertIn('PyYAML', result.stdout)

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