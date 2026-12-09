#!/usr/bin/env python3
"""Build the native ``ch`` artifacts from one repository checkout.

This is developer CI tooling, not gate code. It wraps the PyInstaller one-folder
spec so every platform produces the same payload:

* ``freeze``         builds ``dist/native/change-harness/`` (``ch``/``ch.exe``);
* ``windows-zip``    stages the documented folder and writes the portable ZIP;
* ``linux-packages`` runs nfpm for the ``.deb`` and ``.rpm`` from that payload.

The version always comes from ``pyproject.toml`` so a native artifact cannot
claim a version the wheel does not. Server dependencies are collected by the
spec; this tool only orchestrates the build and the checksums.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "change-harness"


def _repo_root(value: Path | None) -> Path:
    root = ROOT if value is None else value.resolve()
    if not (root / "pyproject.toml").is_file():
        raise SystemExit(f"not a change-harness checkout: {root}")
    return root


def read_version(root: Path) -> str:
    document = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    version = document.get("project", {}).get("version")
    if not isinstance(version, str) or not version.strip():
        raise SystemExit("pyproject.toml has no project.version")
    if version != version.strip() or any(ch.isspace() for ch in version):
        raise SystemExit(f"project.version is not a package version: {version!r}")
    return version


def _binary(path: Path) -> Path:
    return path / ("ch.exe" if os.name == "nt" else "ch")


def freeze(root: Path, dist: Path, work: Path, python: str) -> Path:
    spec = root / "deploy" / "native" / "change-harness.spec"
    dist.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    command = [
        python,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        str(dist),
        "--workpath",
        str(work),
        str(spec),
    ]
    subprocess.run(command, cwd=root, check=True)
    payload = dist / NAME
    if not _binary(payload).is_file():
        raise SystemExit(f"PyInstaller did not produce {_binary(payload)}")
    return payload


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def checksums(output: Path, paths: list[Path], name: str = "SHA256SUMS") -> Path:
    target = output / name
    lines = [f"{_sha256(path)}  {path.name}" for path in sorted(paths)]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return target


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def stage_windows(root: Path, payload: Path, output: Path, version: str) -> Path:
    stage = output / f"{NAME}-{version}-windows-x64"
    if stage.exists():
        shutil.rmtree(stage)
    shutil.copytree(payload, stage)
    template = (root / "deploy" / "native" / "README.txt").read_text(encoding="utf-8")
    _write_text(stage / "README.txt", template.replace("@VERSION@", version))
    licenses = stage / "LICENSES"
    licenses.mkdir()
    shutil.copy2(root / "LICENSE", licenses / "LICENSE")
    return stage


def _zip_tree(source: Path, target: Path, prefix: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(source.rglob("*")):
            if path.is_dir():
                continue
            relative = f"{prefix}/{path.relative_to(source).as_posix()}"
            info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            executable = os.access(path, os.X_OK)
            info.external_attr = (0o755 if executable else 0o644) << 16
            archive.writestr(info, path.read_bytes())


def windows_zip(root: Path, payload: Path, output: Path, version: str) -> list[Path]:
    stage = stage_windows(root, payload, output, version)
    archive = output / f"{stage.name}.zip"
    _zip_tree(stage, archive, stage.name)
    checksums(output, [archive], name=f"{archive.name}.sha256")
    return [archive]


def linux_packages(
    root: Path, payload: Path, output: Path, version: str, nfpm: str
) -> list[Path]:
    output.mkdir(parents=True, exist_ok=True)
    values = {
        "CH_VERSION": version,
        "CH_PAYLOAD": str(payload),
        "CH_UNIT": str(root / "deploy" / "native" / "change-harness.service"),
        "CH_LICENSE": str(root / "LICENSE"),
        "CH_README": str(root / "deploy" / "native" / "README.md"),
        "CH_SCRIPTS": str(root / "deploy" / "native" / "scripts"),
    }
    template = (root / "deploy" / "native" / "nfpm.yaml").read_text(encoding="utf-8")
    for key, value in values.items():
        template = template.replace("${" + key + "}", value)
    if "${" in template:
        raise SystemExit("nfpm.yaml has an unresolved placeholder")
    artifacts = [
        output / f"{NAME}_{version}_amd64.deb",
        output / f"{NAME}-{version}-1.x86_64.rpm",
    ]
    with tempfile.TemporaryDirectory(prefix="change-harness-nfpm-") as tmp:
        config = Path(tmp) / "nfpm.yaml"
        config.write_text(template, encoding="utf-8", newline="\n")
        for packager, target in zip(("deb", "rpm"), artifacts):
            subprocess.run(
                [
                    nfpm,
                    "package",
                    "--config",
                    str(config),
                    "--packager",
                    packager,
                    "--target",
                    str(target),
                ],
                cwd=root,
                check=True,
            )
            if not target.is_file():
                raise SystemExit(f"nfpm did not produce {target}")
    checksums(output, artifacts)
    return artifacts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--dist", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--work", type=Path, default=None)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--nfpm", default=os.environ.get("NFPM", "nfpm"))
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("freeze", help="build the PyInstaller one-folder payload")
    commands.add_parser(
        "windows-zip", help="stage the portable folder and write the ZIP"
    )
    commands.add_parser(
        "linux-packages", help="write the deb and rpm from the frozen payload"
    )
    args = parser.parse_args(argv)

    root = _repo_root(args.root)
    version = read_version(root)
    dist = (args.dist or root / "dist" / "native").resolve()
    output = (args.out or root / "dist").resolve()
    work = (args.work or root / "build" / "native").resolve()

    if args.command == "freeze":
        payload = freeze(root, dist, work, args.python)
        print(payload)
        return 0
    payload = dist / NAME
    if not _binary(payload).is_file():
        raise SystemExit(f"no frozen payload at {payload}; run freeze first")
    if args.command == "windows-zip":
        for artifact in windows_zip(root, payload, output, version):
            print(artifact)
        return 0
    if args.command == "linux-packages":
        for artifact in linux_packages(root, payload, output, version, args.nfpm):
            print(artifact)
        return 0
    raise SystemExit(f"unknown command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
