from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import importlib.util
import io
import json
import stat
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "tools" / "verify_sigstore_bundle.py"


def load_module():
    spec = importlib.util.spec_from_file_location("verify_sigstore_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
        sys.modules.pop(spec.name, None)
    return module


def fake_cosign(root: Path, code: int = 0) -> tuple[Path, Path]:
    log = root / "args.txt"
    cosign = root / "cosign"
    cosign.write_text(
        "#!/bin/sh\n"
        "printf '%s\\n' \"$@\" > \"$FAKE_COSIGN_LOG\"\n"
        f"exit {code}\n",
        encoding="utf-8",
    )
    cosign.chmod(cosign.stat().st_mode | stat.S_IXUSR)
    return cosign, log


def inputs(root: Path) -> tuple[Path, Path, Path]:
    input_path = root / "input.json"
    key = root / "key.pub"
    bundle = root / "input.sig"
    input_path.write_text("{}\n", encoding="utf-8")
    key.write_text("key\n", encoding="utf-8")
    bundle.write_text("bundle\n", encoding="utf-8")
    return input_path, key, bundle


class VerifyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def _run(self, mode: str, code: int = 0) -> tuple[int, list[str]]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cosign, log = fake_cosign(root, code)
            input_path, key, bundle = inputs(root)
            import os

            os.environ["FAKE_COSIGN_LOG"] = str(log)
            try:
                result = self.module.main(
                    [
                        "--cosign",
                        str(cosign),
                        "--input",
                        str(input_path),
                        "--key",
                        str(key),
                        "--bundle",
                        str(bundle),
                        "--mode",
                        mode,
                    ]
                )
            finally:
                os.environ.pop("FAKE_COSIGN_LOG", None)
            args = log.read_text(encoding="utf-8").splitlines() if log.is_file() else []
        return result, args

    def test_offline_adds_ignore_tlog(self) -> None:
        code, args = self._run("offline")
        self.assertEqual(code, 0)
        self.assertIn("--insecure-ignore-tlog=true", args)

    def test_online_omits_ignore_tlog(self) -> None:
        code, args = self._run("online")
        self.assertEqual(code, 0)
        self.assertNotIn("--insecure-ignore-tlog=true", args)

    def test_failed_verification_returns_1(self) -> None:
        code, _ = self._run("offline", code=1)
        self.assertEqual(code, 1)

    def test_missing_binary_returns_2(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            code = self.module.main(
                [
                    "--cosign",
                    "/definitely-not-cosign",
                    "--input",
                    "/tmp/x",
                    "--key",
                    "/tmp/y",
                    "--bundle",
                    "/tmp/z",
                    "--mode",
                    "offline",
                ]
            )
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
