"""Deterministic artifact manifests for verification evidence."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

SCHEMA = "change-harness/artifact-manifest/v0.1"
_SHA = re.compile(r"[0-9a-fA-F]{40}")


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _sha(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Artifact:
    name: str
    kind: str
    path: str
    digest: str
    size: int

    def __post_init__(self) -> None:
        _text(self.name, "artifact name")
        _text(self.kind, "artifact kind")
        _text(self.path, "artifact path")
        if not self.digest.startswith("sha256:") or len(self.digest) != 71:
            raise ValueError("artifact digest must be sha256:<64 hex>")
        if self.size < 0:
            raise ValueError("artifact size must be non-negative")


@dataclass(frozen=True)
class ArtifactManifest:
    artifacts: tuple[Artifact, ...]
    head_sha: str | None = None
    base_sha: str | None = None

    def __post_init__(self) -> None:
        for name, value in (("head_sha", self.head_sha), ("base_sha", self.base_sha)):
            if value is not None and not _SHA.fullmatch(value):
                raise ValueError(f"{name} must be a 40-character hexadecimal SHA")
        if len({artifact.name for artifact in self.artifacts}) != len(self.artifacts):
            raise ValueError("artifact names must be unique")

    @property
    def digest(self) -> str:
        payload = {
            "schema": SCHEMA,
            "head_sha": self.head_sha,
            "base_sha": self.base_sha,
            "artifacts": [
                {
                    "name": artifact.name,
                    "kind": artifact.kind,
                    "path": artifact.path,
                    "digest": artifact.digest,
                    "size": artifact.size,
                }
                for artifact in sorted(self.artifacts, key=lambda item: item.name)
            ],
        }
        return _sha(json.dumps(payload, sort_keys=True, separators=(",", ":")))

    def to_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "head_sha": self.head_sha,
            "base_sha": self.base_sha,
            "artifacts": [
                {
                    "name": artifact.name,
                    "kind": artifact.kind,
                    "path": artifact.path,
                    "digest": artifact.digest,
                    "size": artifact.size,
                }
                for artifact in self.artifacts
            ],
            "manifest_digest": self.digest,
        }


def collect_artifacts(
    paths: Iterable[Path | str],
    *,
    kind: str = "artifact",
    head_sha: str | None = None,
    base_sha: str | None = None,
) -> ArtifactManifest:
    artifacts = []
    seen = set()
    for raw in paths:
        path = Path(raw)
        if not path.is_file():
            raise ValueError(f"artifact is missing: {path}")
        name = path.name
        if name in seen:
            raise ValueError(f"duplicate artifact name: {name}")
        seen.add(name)
        data = path.read_bytes()
        artifacts.append(
            Artifact(
                name=name,
                kind=kind,
                path=str(path),
                digest="sha256:" + hashlib.sha256(data).hexdigest(),
                size=len(data),
            )
        )
    return ArtifactManifest(tuple(artifacts), head_sha=head_sha, base_sha=base_sha)


def write_manifest(path: Path | str, manifest: ArtifactManifest) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest.to_dict(), indent=2, sort_keys=True), encoding="utf-8")
