"""Behaviour of ``ch root policy`` (src/change_harness/root_policy.py).

The command's promise is narrow enough to state as assertions: it never writes
unless asked, what it writes loads, what it writes validates against the
spec schema, an existing file is not replaced without --force, and a draft that
fails either check is refused instead of written. Every test below fails if its
subject changes shape, which is the point - a green suite that stays green when
the implementation is broken proves nothing.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = repo_root()
SRC = REPO_ROOT / "src"
for _path in (SRC, REPO_ROOT / "scripts"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from change_harness import cli  # noqa: E402
from change_harness.custody import root_policy  # noqa: E402
from change_harness.policy import classify, load_policy  # noqa: E402

SCHEMA_PATH = REPO_ROOT / "spec" / "admission" / "schemas" / "policy-profile.schema.json"


def make_repo(tmp: Path) -> Path:
    """A small but realistic adopter tree, one directory per tier."""
    for relative in (
        "src/app",
        "tests",
        "docs",
        "deploy/k8s",
        "config",
    ):
        (tmp / relative).mkdir(parents=True, exist_ok=True)
    (tmp / "src" / "app" / "main.py").write_text("print(1)\n", encoding="utf-8")
    (tmp / "README.md").write_text("# demo\n", encoding="utf-8")
    return tmp


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Call cli.main the way the entry point does, capturing both streams."""
    import contextlib
    import io

    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(["root", "policy", *argv])
    return code, out.getvalue(), err.getvalue()


class DraftPolicyTests(unittest.TestCase):
    def test_default_run_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(Path(tmp))
            code, out, _err = run_cli("--root", str(repo))
            self.assertEqual(code, 0)
            self.assertFalse((repo / "root" / "policy.json").exists())
            # The printed text is the draft itself, so the adopter can read it.
            self.assertIn('"default_risk": "R1"', out)
            self.assertIn("schema", out)

    def test_apply_writes_and_load_policy_accepts_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(Path(tmp))
            code, _out, _err = run_cli("--root", str(repo), "--apply")
            self.assertEqual(code, 0)
            target = repo / "root" / "policy.json"
            self.assertTrue(target.is_file())

            policy = load_policy(target)
            self.assertEqual(policy["default_risk"], "R1")
            for key in ("c0", "r3", "r2", "r1", "r0"):
                self.assertIn(key, policy)

            # Not just loadable: it actually classifies the tree it scanned.
            self.assertEqual(classify(["src/app/main.py"], policy)["risk"], "R2")
            self.assertEqual(classify(["tests/a_test.py"], policy)["risk"], "R1")
            self.assertEqual(classify(["deploy/k8s/x.yaml"], policy)["risk"], "R3")
            self.assertEqual(classify(["docs/guide.md"], policy)["risk"], "R0")
            self.assertEqual(classify(["unlisted.xyz"], policy)["risk"], "R1")
            c0 = classify([".github/workflows/ci.yml"], policy)
            self.assertTrue(c0["c0"])

    def test_written_file_has_no_bom(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(Path(tmp))
            self.assertEqual(run_cli("--root", str(repo), "--apply")[0], 0)
            raw = (repo / "root" / "policy.json").read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            self.assertTrue(raw.endswith(b"\n"))
            raw.decode("utf-8")

    def test_existing_file_is_refused_without_force(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(Path(tmp))
            target = repo / "root" / "policy.json"
            target.parent.mkdir()
            target.write_text('{"schema": "hand-written"}\n', encoding="utf-8")

            code, _out, err = run_cli("--root", str(repo), "--apply")
            self.assertNotEqual(code, 0)
            self.assertIn("--force", err)
            # The refusal must not have touched the existing file.
            self.assertEqual(
                target.read_text(encoding="utf-8"), '{"schema": "hand-written"}\n'
            )

    def test_force_replaces_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(Path(tmp))
            target = repo / "root" / "policy.json"
            target.parent.mkdir()
            target.write_text('{"schema": "hand-written"}\n', encoding="utf-8")

            code, _out, _err = run_cli("--root", str(repo), "--apply", "--force")
            self.assertEqual(code, 0)
            policy = load_policy(target)
            self.assertEqual(policy["schema"], "change-harness/policy/v0.1")
            self.assertEqual(policy["default_risk"], "R1")

    def test_draft_validates_against_spec_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(Path(tmp))
            draft = root_policy.draft_policy(repo)
            root_policy.validate_draft(draft.document, schema_path=SCHEMA_PATH)

            # And the schema really is the one that constrains it: one unknown
            # field must be rejected, not ignored (additionalProperties: false).
            with self.assertRaises(root_policy.RootPolicyError) as caught:
                root_policy.validate_draft(
                    {**draft.document, "not_in_schema": True},
                    schema_path=SCHEMA_PATH,
                    load=False,
                )
            self.assertIn("unknown field", str(caught.exception))

    def test_write_policy_validates_before_touching_disk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(Path(tmp))
            draft = root_policy.draft_policy(repo)
            broken = root_policy.Draft(
                document={k: v for k, v in draft.document.items() if k != "default_risk"},
                output=draft.output,
                exists=False,
            )
            with self.assertRaises(root_policy.RootPolicyError) as caught:
                root_policy.write_policy(broken)
            self.assertEqual(caught.exception.field, "$.default_risk")
            self.assertFalse(draft.output.exists())

    def test_cli_refuses_a_draft_that_cannot_load(self) -> None:
        """A policy missing a required tier must not be written by the CLI."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(Path(tmp))
            original = root_policy.draft_policy

            def crippled(root, **kwargs):  # pragma: no cover - patched in
                draft = original(root, **kwargs)
                document = dict(draft.document)
                document.pop("r2")
                return root_policy.Draft(document, draft.output, draft.exists)

            root_policy.draft_policy = crippled
            try:
                code, _out, err = run_cli("--root", str(repo), "--apply")
            finally:
                root_policy.draft_policy = original

            self.assertNotEqual(code, 0)
            self.assertIn("r2", err)
            self.assertFalse((repo / "root" / "policy.json").exists())

    def test_unknown_default_risk_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(Path(tmp))
            with self.assertRaises(root_policy.RootPolicyError):
                root_policy.draft_policy(repo, default_risk="R9")

    def test_find_schema_prefers_checkout_and_refuses_a_missing_file(self) -> None:
        """Both layouts are tried, and neither existing must not be a silent pass.

        The installed layout is the one CI never exercises: ``parents[2]`` points
        at ``<prefix>/Lib`` there, while the schema ships to ``<prefix>/share``.
        Rather than fake a venv, this pins the two properties that make the
        lookup honest: a real file on disk wins, and nothing on disk is an error.
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            checkout = root / "spec" / "admission" / "schemas" / root_policy.POLICY_SCHEMA_FILE
            checkout.parent.mkdir(parents=True)
            checkout.write_text("{}\n", encoding="utf-8")
            original = root_policy.__file__
            root_policy.__file__ = str(
                root / "src" / "change_harness" / "custody" / "root_policy.py"
            )
            try:
                # Compare resolved paths: Windows reports a short (8.3) temp
                # name for one side and the long name for the other.
                self.assertEqual(Path(root_policy.find_schema()).resolve(), checkout.resolve())
                checkout.unlink()
                with self.assertRaises(root_policy.RootPolicyError) as raised:
                    root_policy.find_schema()
            finally:
                root_policy.__file__ = original
            message = str(raised.exception)
            self.assertIn("policy schema not found", message)
            self.assertIn("--schema", message)
            self.assertIn(root_policy.POLICY_SCHEMA_FILE, message)

    def test_unsupported_schema_keyword_is_refused_not_ignored(self) -> None:
        """A schema using a keyword this validator cannot honour must fail loudly.

        Dropping an unknown keyword silently accepts whatever it was meant to
        constrain, so ``--schema`` pointing at a stricter file would produce a
        draft the adopter believes is validated and is not.
        """
        with tempfile.TemporaryDirectory() as tmp:
            schema = json.loads(root_policy.find_schema().read_text(encoding="utf-8"))
            target = schema["properties"]["default_risk"]
            target["pattern"] = "^R[0-9]$"
            path = Path(tmp) / "schema.json"
            path.write_text(json.dumps(schema), encoding="utf-8")
            with tempfile.TemporaryDirectory() as tmp2:
                repo = make_repo(Path(tmp2))
                draft = root_policy.draft_policy(repo)
                with self.assertRaises(root_policy.RootPolicyError) as raised:
                    root_policy.validate_draft(draft.document, schema_path=path)
            self.assertIn("unsupported keyword", str(raised.exception))
            self.assertIn("pattern", str(raised.exception))

    def test_find_schema_falls_back_to_the_installed_share_dir(self) -> None:
        """The installed layout is ``<prefix>/share``, not ``<prefix>/Lib``.

        CI only ever runs from a checkout, where ``parents[2]`` happens to be
        right, so the ``share`` branch would rot unnoticed. Patching
        ``sysconfig.get_path("data")`` at a temp prefix drives the real branch
        without building a venv.
        """
        import sysconfig

        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp)
            installed = prefix / "share" / "change-harness" / "spec" / "admission" / "schemas" / root_policy.POLICY_SCHEMA_FILE
            installed.parent.mkdir(parents=True)
            installed.write_text("{}\n", encoding="utf-8")
            empty = prefix / "checkout" / "src" / "change_harness"
            empty.mkdir(parents=True)
            (empty / "root_policy.py").write_text("", encoding="utf-8")

            original_file = root_policy.__file__
            original_get_path = sysconfig.get_path
            root_policy.__file__ = str(empty / "root_policy.py")
            sysconfig.get_path = lambda name, *a, **k: str(prefix) if name == "data" else original_get_path(name, *a, **k)
            try:
                self.assertEqual(root_policy.find_schema(), installed)
            finally:
                sysconfig.get_path = original_get_path
                root_policy.__file__ = original_file


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
