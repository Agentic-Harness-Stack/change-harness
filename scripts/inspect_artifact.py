from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path

MAX_ENTRIES = 4
MAX_BYTES = 2 * 1024 * 1024


def fail(message: str) -> None:
    raise SystemExit(message)


def safe_name(name: str) -> bool:
    normalized = name.replace("\\", "/")
    return not normalized.startswith("/") and ".." not in normalized.split("/")


def inspect(zip_path: Path, oidc_verifier: Path | None = None, repo: str | None = None, head: str | None = None) -> dict:
    with zipfile.ZipFile(zip_path) as archive:
        infos = archive.infolist()
        if not infos or len(infos) > MAX_ENTRIES:
            fail("artifact entry count is invalid")
        total = 0
        expected = None
        for info in infos:
            if not safe_name(info.filename):
                fail(f"unsafe artifact path: {info.filename}")
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                fail(f"symlink artifact entry: {info.filename}")
            if info.is_dir():
                continue
            total += info.file_size
            if total > MAX_BYTES:
                fail("artifact exceeds size limit")
            if info.filename == "evidence-raw.json":
                if expected is not None:
                    fail("duplicate evidence-raw.json")
                expected = info
        if expected is None:
            fail("evidence-raw.json is missing")
        data = archive.read(expected)
        if len(data) > MAX_BYTES:
            fail("evidence exceeds size limit")
        evidence = json.loads(data.decode("utf-8-sig"))
        if evidence.get("schema") != "change-harness/evidence-bundle/v0.1":
            fail("unexpected evidence schema")
        token = evidence.get("ci_oidc", {}).get("token")
        if token:
            if not oidc_verifier or not repo or not head:
                fail("OIDC token present without verifier context")
            with tempfile.NamedTemporaryFile(delete=False, suffix=".jwt", mode="w", encoding="utf-8") as handle:
                handle.write(token)
                token_path = Path(handle.name)
            try:
                result = subprocess.run(
                    ["node", str(oidc_verifier), "--token", str(token_path), "--repo", repo, "--head", head],
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
            finally:
                token_path.unlink(missing_ok=True)
            if result.returncode != 0:
                fail(f"OIDC verification failed: {(result.stderr or result.stdout).strip()[:500]}")
            claims = json.loads(result.stdout)
            claims.pop("token", None)
            evidence["ci_oidc"] = {**claims, "verified": True}
        return evidence


def main() -> int:
    parser = argparse.ArgumentParser(prog="inspect-artifact")
    parser.add_argument("--zip", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--oidc-verifier", type=Path)
    parser.add_argument("--repo")
    parser.add_argument("--head")
    args = parser.parse_args()
    evidence = inspect(args.zip, args.oidc_verifier, args.repo, args.head)
    args.out.write_text(json.dumps(evidence, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(args.out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
