from __future__ import annotations

import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
TOOL = REPO / "tests" / "contract" / "authority" / "root_trustees_validator.py"


def _load():
    spec = importlib.util.spec_from_file_location("_root_trustees_validator_test", TOOL)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {TOOL}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _keypair(directory: Path, name: str) -> tuple[Path, str]:
    private = directory / f"{name}.key"
    public = directory / f"{name}.pub"
    subprocess.run(
        ["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(private)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        ["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return public, _load()._fingerprint(public)


class RootTrusteesValidatorTests(unittest.TestCase):
    def test_valid_2of3_trustees(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            repo = Path(raw)
            (repo / "root").mkdir()
            entries = []
            for name in ("a", "b", "c"):
                public, fingerprint = _keypair(repo, name)
                entries.append(
                    {
                        "id": f"trustee-{name}",
                        "kind": "human",
                        "key_id": f"root-2026-{name}",
                        "public_key_file": f"root/trustees.{name}.pub",
                        "fingerprint": fingerprint,
                        "key_custody": "offline-hardware",
                        "backup": "encrypted-offline",
                        "roles": ["root", "c0-approver", "revoker", "freeze"],
                    }
                )
                public.rename(repo / "root" / f"trustees.{name}.pub")
            document = {
                "schema": "change-harness/root-trustees/v0.1",
                "mode": "threshold",
                "threshold": 2,
                "trustees": entries,
            }
            path = repo / "root" / "trustees.yaml"
            path.write_text(yaml.safe_dump(document, sort_keys=False))
            self.assertEqual(_load().validate(path, repo), [])

    def test_duplicate_key_file_and_placeholder_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            repo = Path(raw)
            (repo / "root").mkdir()
            public, fingerprint = _keypair(repo, "a")
            public.rename(repo / "root" / "trustees.pub")
            entries = [
                {
                    "id": f"trustee-{i}",
                    "key_id": f"root-{i}",
                    "public_key_file": "root/trustees.pub",
                    "fingerprint": fingerprint,
                    "roles": ["root", "c0-approver", "revoker", "freeze"],
                }
                for i in range(3)
            ]
            document = {
                "schema": "change-harness/root-trustees/v0.1",
                "mode": "threshold",
                "threshold": 1,
                "trustees": entries,
            }
            path = repo / "root" / "trustees.yaml"
            path.write_text(yaml.safe_dump(document, sort_keys=False))
            errors = _load().validate(path, repo)
            self.assertTrue(any("threshold" in error for error in errors))
            self.assertTrue(any("reused" in error for error in errors))
            self.assertTrue(any("duplicate" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
