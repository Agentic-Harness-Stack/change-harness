from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = repo_root()


def load_consumer_init():
    path = ROOT / "scripts" / "consumer_init.py"
    spec = importlib.util.spec_from_file_location("consumer_init_for_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class ConsumerSetupExtrasTests(unittest.TestCase):
    def test_python_project_installs_declared_extras(self) -> None:
        module = load_consumer_init()
        detection = SimpleNamespace(
            package_managers=("pip",),
            python_extras=("dev",),
        )
        command = module.render_verify_setup(detection)
        self.assertIn("-e .[dev]", command)

    def test_python_project_without_extras_still_installs_editable(self) -> None:
        module = load_consumer_init()
        detection = SimpleNamespace(
            package_managers=("pip",),
            python_extras=(),
        )
        command = module.render_verify_setup(detection)
        self.assertIn("-e .", command)
        self.assertNotIn(".[", command)

    def test_public_action_callers_do_not_pass_mechanism_token(self) -> None:
        module = load_consumer_init()
        args = SimpleNamespace(
            mode="shadow",
            autonomy="R0",
            runner="github-hosted",
            external_tests="",
            risk_policy="",
            distribution_repo="public/change-harness",
            distribution_ref="a" * 40,
            public_action=True,
        )
        detection = SimpleNamespace(
            package_managers=("pip",),
            python_extras=(),
            source_paths=("src",),
        )
        pr = module.render_pr_workflow(args, "profiles/x.json", detection)
        verdict = module.render_verdict_workflow(args, "profiles/x.json", detection)
        for text in (pr, verdict):
            self.assertNotIn("MECHANISM_TOKEN", text)
            self.assertIn("public/change-harness/.github/workflows/", text)

        args.public_action = False
        self.assertIn(
            "mechanism_token: ${{ secrets.MECHANISM_TOKEN }}",
            module.render_pr_workflow(args, "profiles/x.json", detection),
        )

    def test_distribution_flags_are_available_on_the_cli(self) -> None:
        module = load_consumer_init()
        parsed = module.build_parser().parse_args(
            [
                "--distribution-repo",
                "public/change-harness",
                "--distribution-ref",
                "a" * 40,
                "--public-action",
            ]
        )
        self.assertEqual(parsed.distribution_repo, "public/change-harness")
        self.assertEqual(parsed.distribution_ref, "a" * 40)
        self.assertTrue(parsed.public_action)

    def test_trusted_runner_parser_and_ch_forwarding(self) -> None:
        module = load_consumer_init()
        parsed = module.build_parser().parse_args(
            ["--trusted-runner", "self-hosted:trusted"]
        )
        self.assertEqual(parsed.trusted_runner, "self-hosted:trusted")
        self.assertIsNone(module.build_parser().parse_args([]).trusted_runner)
        from change_harness import cli

        args = SimpleNamespace(
            repo="owner/repo",
            mode="shadow",
            layout=None,
            autonomy="R0",
            author=None,
            reviewers=None,
            profile=None,
            root_mode=None,
            app_mode=None,
            runner="self-hosted:gpu",
            trusted_runner="self-hosted:trusted",
            ref=None,
            distribution_repo=None,
            distribution_ref=None,
            public_action=False,
            dry_run=False,
            force=False,
        )
        argv = cli._bootstrap_argv(args)
        self.assertIn("--trusted-runner", argv)
        self.assertIn("self-hosted:trusted", argv)
        parser = cli.build_parser()
        parsed_cli = parser.parse_args(["bootstrap", *argv])
        self.assertEqual(parsed_cli.trusted_runner, "self-hosted:trusted")

    def test_ch_bootstrap_forwards_distribution_flags(self) -> None:
        from change_harness import cli

        args = SimpleNamespace(
            repo="owner/repo",
            mode="shadow",
            layout=None,
            autonomy="R0",
            author=None,
            reviewers=None,
            profile=None,
            root_mode=None,
            app_mode=None,
            runner="github-hosted",
            ref=None,
            distribution_repo="public/change-harness",
            distribution_ref="a" * 40,
            public_action=True,
            dry_run=False,
            force=False,
        )
        argv = cli._bootstrap_argv(args)
        self.assertIn("--distribution-repo", argv)
        self.assertIn("public/change-harness", argv)
        self.assertIn("--distribution-ref", argv)
        self.assertIn("a" * 40, argv)
        self.assertIn("--public-action", argv)


if __name__ == "__main__":
    unittest.main()
