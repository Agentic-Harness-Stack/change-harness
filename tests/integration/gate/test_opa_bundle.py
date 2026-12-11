from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import io
import json
import stat
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "scripts" / "ops" / "opa_bundle.py"
REGO = REPO_ROOT / "policies" / "parity" / "policy.rego"


def load_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("opa_bundle_under_test", SCRIPT)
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


def fake_tools(root: Path) -> tuple[Path, Path]:
    opa = root / "opa"
    opa.write_text(
        "#!/bin/sh\n"
        "out=''\n"
        "while [ $# -gt 0 ]; do\n"
        "  if [ \"$1\" = -o ]; then out=\"$2\"; shift 2; else shift; fi\n"
        "done\n"
        "printf 'fake-bundle' > \"$out\"\n",
        encoding="utf-8",
    )
    cosign = root / "cosign"
    cosign.write_text(
        "#!/bin/sh\n"
        "case \"$1\" in\n"
        "  signing-config) out=''; while [ $# -gt 0 ]; do if [ \"$1\" = --out ]; then out=\"$2\"; shift 2; else shift; fi; done; printf '{}' > \"$out\" ;;\n"
        "  sign-blob) out=''; while [ $# -gt 0 ]; do if [ \"$1\" = --bundle ]; then out=\"$2\"; shift 2; else shift; fi; done; printf 'sig' > \"$out\" ;;\n"
        "  verify-blob) exit 0 ;;\n"
        "  *) exit 1 ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    for path in (opa, cosign):
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return opa, cosign


class BundleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_build_hashes_the_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            opa, _ = fake_tools(root)
            info = self.module.build_bundle(
                str(opa), REGO, root / "bundle.tar.gz", "rev-1"
            )
            self.assertEqual(info.revision, "rev-1")
            self.assertEqual(info.sha256, self.module.hashlib.sha256(b"fake-bundle").hexdigest())
            self.assertTrue(info.path.is_file())

    def test_sign_and_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, cosign = fake_tools(root)
            bundle = root / "bundle.tar.gz"
            bundle.write_bytes(b"bundle")
            key = root / "key"
            key.write_text("key", encoding="utf-8")
            signature = root / "bundle.sig"
            info = self.module.sign_bundle(str(cosign), bundle, key, signature)
            self.assertTrue(info.path.is_file())
            self.module.verify_bundle(str(cosign), bundle, key, signature)

    def test_missing_binary(self) -> None:
        with self.assertRaises(self.module.BundleError):
            self.module.build_bundle("/definitely-not-opa", REGO, Path("/tmp/x"))


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_build_cli_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            opa, _ = fake_tools(root)
            out = root / "bundle.tar.gz"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = self.module.main(
                    [
                        "build",
                        "--opa",
                        str(opa),
                        "--rego",
                        str(REGO),
                        "--out",
                        str(out),
                        "--revision",
                        "rev-1",
                        "--json",
                    ]
                )
            report = json.loads(stdout.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(report["revision"], "rev-1")
        self.assertEqual(len(report["sha256"]), 64)

    def test_missing_rego_returns_2(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.module.main(
                ["build", "--opa", "opa", "--rego", "/missing.rego", "--out", "/tmp/x"]
            )
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
