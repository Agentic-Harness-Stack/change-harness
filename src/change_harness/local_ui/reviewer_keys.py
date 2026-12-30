"""Local reviewer key generation backed by the local SecretStore.

The local console can generate one ECDSA P-256 key pair per reviewer seat for
reviewers whose runner is local or self-hosted (adaptive/provider-agnostic; any
adapter/agent framework may use it). The private half is written only to the
injected SecretStore; the public half is returned to the browser so the existing
reviewer preview/write flow can register it. Private key material never enters
repository responses, logs, or metadata records.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timezone
from pathlib import Path
from typing import Any

from ..custody import registry as seat_registry
from ..hosts.identity import SecretReference
from ..review import reviewer_onboarding

STATE_SCHEMA = "change-harness/reviewer-local-keys/v0.1"
STATE_FILENAME = "reviewer-keys.json"
OPENSSL_TIMEOUT_SECONDS = 15


def default_reviewer_key_reference(repo_id: str, seat: str) -> SecretReference:
    return SecretReference(
        backend="local",
        name=f"reviewer/{repo_id}/{seat}/private-key",
    )


class ReviewerKeyError(ValueError):
    """A safe, browser-facing local reviewer key generation failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ReviewerKeyPair:
    """One generated key pair; only the public half may be serialized."""

    public_key: str
    private_key: str = field(repr=False)


def _validate_key_pair(public_key: Any, private_key: Any) -> tuple[bytes, str]:
    if not isinstance(public_key, str) or not public_key.strip():
        raise ReviewerKeyError(
            "ui.reviewer.keygen_failed",
            "无法生成本机 reviewer 密钥：生成器返回的公钥为空；未保存或返回任何私钥。",
        )
    if not isinstance(private_key, str) or not private_key.strip():
        raise ReviewerKeyError(
            "ui.reviewer.keygen_failed",
            "无法生成本机 reviewer 密钥：生成器返回的私钥为空；未保存任何密钥。",
        )
    try:
        public_bytes = public_key.encode("utf-8")
        private_bytes = private_key.encode("utf-8")
    except UnicodeEncodeError:
        raise ReviewerKeyError(
            "ui.reviewer.keygen_failed",
            "无法生成本机 reviewer 密钥：生成器返回的内容不是有效 UTF-8 文本；未保存任何密钥。",
        ) from None
    if len(public_bytes) > reviewer_onboarding.MAX_KEY_BYTES:
        raise ReviewerKeyError(
            "ui.reviewer.keygen_failed",
            "无法生成本机 reviewer 密钥：生成器返回的公钥过大；未保存任何密钥。",
        )
    if len(private_bytes) > reviewer_onboarding.MAX_KEY_BYTES * 2:
        raise ReviewerKeyError(
            "ui.reviewer.keygen_failed",
            "无法生成本机 reviewer 密钥：生成器返回的私钥过大；未保存任何密钥。",
        )
    upper_public = public_key.upper()
    if "PRIVATE" in upper_public or "-----BEGIN PRIVATE" in upper_public:
        raise ReviewerKeyError(
            "ui.reviewer.keygen_failed",
            "无法生成本机 reviewer 密钥：生成器返回的公钥包含私钥标记；已失败关闭。",
        )
    stripped = public_key.strip()
    if (
        not stripped.startswith("-----BEGIN PUBLIC KEY-----")
        or not stripped.endswith("-----END PUBLIC KEY-----")
        or stripped.count("-----BEGIN") != 1
        or stripped.count("-----END") != 1
    ):
        raise ReviewerKeyError(
            "ui.reviewer.keygen_failed",
            "无法生成本机 reviewer 密钥：生成器返回的公钥不是单个 PUBLIC KEY PEM 块；已失败关闭。",
        )
    try:
        reviewer_onboarding._der_from_text(public_key, "generated reviewer public key")
    except reviewer_onboarding.ReviewerOnboardingError:
        raise ReviewerKeyError(
            "ui.reviewer.keygen_failed",
            "无法生成本机 reviewer 密钥：生成器返回的公钥不是有效 DER 公钥；已失败关闭。",
        ) from None
    if "PRIVATE KEY" not in private_key.upper():
        raise ReviewerKeyError(
            "ui.reviewer.keygen_failed",
            "无法生成本机 reviewer 密钥：生成器返回的私钥无效；未保存任何密钥。",
        )
    if private_key.strip() == public_key.strip():
        raise ReviewerKeyError(
            "ui.reviewer.keygen_failed",
            "无法生成本机 reviewer 密钥：生成器返回的公钥与私钥相同；已失败关闭。",
        )
    return public_bytes, reviewer_onboarding.key_id(public_bytes)


def generate_ecdsa_p256_keypair(
    openssl: str = "openssl",
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    timeout: float = OPENSSL_TIMEOUT_SECONDS,
) -> ReviewerKeyPair:
    """Generate an ECDSA P-256 key pair through OpenSSL without cosign."""

    executable = shutil.which(openssl)
    if executable is None and openssl and Path(openssl).is_file():
        executable = openssl
    if executable is None:
        if runner is None:
            raise ReviewerKeyError(
                "ui.reviewer.keygen_unavailable",
                "无法生成本机 reviewer 密钥：未找到 OpenSSL 可执行文件（需要 OpenSSL 生成 ECDSA P-256 密钥）。",
            )
        executable = openssl or "openssl"
    run = runner if runner is not None else subprocess.run
    try:
        private_result = run(
            [
                executable,
                "genpkey",
                "-algorithm",
                "EC",
                "-pkeyopt",
                "ec_paramgen_curve:prime256v1",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        raise ReviewerKeyError(
            "ui.reviewer.keygen_unavailable",
            "无法生成本机 reviewer 密钥：OpenSSL 无法执行（需要 OpenSSL 生成 ECDSA P-256 密钥）。",
        ) from None
    if private_result.returncode != 0:
        raise ReviewerKeyError(
            "ui.reviewer.keygen_unavailable",
            "无法生成本机 reviewer 密钥：OpenSSL 生成 ECDSA P-256 密钥失败。",
        )
    private_key = str(private_result.stdout or "")
    if not private_key.strip() or "PRIVATE KEY" not in private_key.upper():
        raise ReviewerKeyError(
            "ui.reviewer.keygen_unavailable",
            "无法生成本机 reviewer 密钥：OpenSSL 未返回有效的私钥。",
        )
    try:
        public_result = run(
            [executable, "pkey", "-pubout"],
            input=private_key,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        raise ReviewerKeyError(
            "ui.reviewer.keygen_unavailable",
            "无法生成本机 reviewer 密钥：OpenSSL 无法导出公钥。",
        ) from None
    if public_result.returncode != 0:
        raise ReviewerKeyError(
            "ui.reviewer.keygen_unavailable",
            "无法生成本机 reviewer 密钥：OpenSSL 无法导出公钥。",
        )
    public_key = str(public_result.stdout or "")
    _validate_key_pair(public_key, private_key)
    return ReviewerKeyPair(public_key=public_key, private_key=private_key)


def _repo_existing_keys(
    root: Path,
) -> tuple[tuple[str, ...], dict[str, str], set[str]]:
    allowed: list[str] = []
    seat_keys: dict[str, str] = {}
    all_ids: set[str] = set()
    try:
        status = reviewer_onboarding.reviewer_status(root)
    except reviewer_onboarding.ReviewerOnboardingError:
        status = {}
    raw_rows = status.get("seats") if isinstance(status, Mapping) else None
    if isinstance(raw_rows, Sequence):
        for row in raw_rows:
            if not isinstance(row, Mapping):
                continue
            seat = row.get("seat")
            if isinstance(seat, str) and seat and seat not in allowed:
                allowed.append(seat)
            identifier = row.get("key_id")
            if isinstance(seat, str) and seat and isinstance(identifier, str) and identifier:
                seat_keys[seat] = identifier
                all_ids.add(identifier)
    try:
        roster = reviewer_onboarding._load_roster(
            root / reviewer_onboarding.ROSTER_RELATIVE
        )
    except reviewer_onboarding.ReviewerOnboardingError as exc:
        raise ReviewerKeyError(
            "ui.reviewer.key_state_invalid",
            "无法读取现有 reviewer roster；已失败关闭，未生成或覆盖任何密钥。",
        ) from exc
    keys_dir = reviewer_onboarding._keys_dir(root, None)
    try:
        key_files, _errors = reviewer_onboarding._scan_public_keys(
            keys_dir, strict=True
        )
    except reviewer_onboarding.ReviewerOnboardingError as exc:
        raise ReviewerKeyError(
            "ui.reviewer.key_state_invalid",
            "现有 reviewer 公钥目录无效；已失败关闭，未生成或覆盖任何密钥。",
        ) from exc
    for info in key_files.values():
        all_ids.add(info.key_id)
    for agent, fields in roster.items():
        seat = fields.get("seat")
        if not seat:
            continue
        if seat not in allowed:
            allowed.append(seat)
        roster_key = key_files.get(agent)
        if roster_key is not None:
            seat_keys[seat] = roster_key.key_id
            all_ids.add(roster_key.key_id)
    if not allowed:
        allowed = list(reviewer_onboarding.SEATS)
    return tuple(allowed), seat_keys, all_ids


class ReviewerKeyService:
    """Generate per-seat reviewer keys and persist them outside the repository."""

    def __init__(
        self,
        *,
        state_dir: Path | str,
        secret_store: Any,
        keygen: Callable[[], ReviewerKeyPair] | None = None,
        openssl: str = "openssl",
    ) -> None:
        self.state_dir = Path(state_dir).expanduser()
        self.secret_store = secret_store
        self._keygen = (
            keygen
            if keygen is not None
            else (lambda: generate_ecdsa_p256_keypair(openssl))
        )
        self._lock = threading.RLock()

    @property
    def state_path(self) -> Path:
        return self.state_dir / STATE_FILENAME

    def reference_for(self, repo_id: str, seat: str) -> SecretReference:
        try:
            return default_reviewer_key_reference(repo_id, seat)
        except ValueError:
            raise ReviewerKeyError(
                "ui.reviewer.invalid",
                "评审席或仓库标识无效；未生成任何密钥。",
            ) from None

    def _load_state(self) -> dict[str, Any]:
        path = self.state_path
        if not path.exists():
            return {"schema": STATE_SCHEMA, "repos": {}}
        if path.is_symlink() or not path.is_file():
            raise ReviewerKeyError(
                "ui.reviewer.key_state_invalid",
                "本机 reviewer 密钥状态文件不是普通文件；已失败关闭。",
            )
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ReviewerKeyError(
                "ui.reviewer.key_state_invalid",
                "本机 reviewer 密钥状态文件无法读取；已失败关闭。",
            ) from None
        if (
            not isinstance(document, dict)
            or document.get("schema") != STATE_SCHEMA
            or not isinstance(document.get("repos"), dict)
        ):
            raise ReviewerKeyError(
                "ui.reviewer.key_state_invalid",
                "本机 reviewer 密钥状态文件格式无效；已失败关闭。",
            )
        for repo_id, seats in document["repos"].items():
            if not isinstance(repo_id, str) or not isinstance(seats, dict):
                raise ReviewerKeyError(
                    "ui.reviewer.key_state_invalid",
                    "本机 reviewer 密钥状态文件格式无效；已失败关闭。",
                )
            for seat, record in seats.items():
                if not isinstance(seat, str) or not isinstance(record, dict):
                    raise ReviewerKeyError(
                        "ui.reviewer.key_state_invalid",
                        "本机 reviewer 密钥状态文件格式无效；已失败关闭。",
                    )
                identifier = record.get("key_id")
                reference = record.get("reference")
                if (
                    not isinstance(identifier, str)
                    or not identifier
                    or not isinstance(reference, Mapping)
                    or not isinstance(reference.get("backend"), str)
                    or not isinstance(reference.get("name"), str)
                ):
                    raise ReviewerKeyError(
                        "ui.reviewer.key_state_invalid",
                        "本机 reviewer 密钥状态文件记录无效；已失败关闭。",
                    )
        return document

    def _write_state(self, document: Mapping[str, Any]) -> None:
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            if hasattr(os, "chmod"):
                os.chmod(self.state_dir, 0o700)
        except OSError:
            raise ReviewerKeyError(
                "ui.reviewer.key_state_invalid",
                "无法创建本机 reviewer 密钥状态目录；已失败关闭。",
            ) from None
        payload = (
            json.dumps(document, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
        ).encode("utf-8")
        descriptor, temporary = tempfile.mkstemp(
            prefix=f".{STATE_FILENAME}.",
            suffix=".tmp",
            dir=self.state_dir,
        )
        temporary_path = Path(temporary)
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, self.state_path)
            if hasattr(os, "chmod"):
                os.chmod(self.state_path, 0o600)
        except OSError:
            if descriptor >= 0:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            try:
                temporary_path.unlink()
            except OSError:
                pass
            raise ReviewerKeyError(
                "ui.reviewer.key_state_invalid",
                "无法写入本机 reviewer 密钥状态记录；已失败关闭。",
            ) from None

    def _secret_material(self, reference: SecretReference) -> str | None:
        reader = getattr(self.secret_store, "read", None)
        if not callable(reader):
            return None
        try:
            value = reader(reference)
        except Exception:  # noqa: BLE001 - a broken store must fail closed
            raise ReviewerKeyError(
                "ui.reviewer.key_store_failed",
                "本机 SecretStore 读取失败；已失败关闭，未生成或覆盖任何密钥。",
            ) from None
        return value if isinstance(value, str) and value else None

    def _call_keygen(self) -> ReviewerKeyPair:
        try:
            pair = self._keygen()
        except ReviewerKeyError:
            raise
        except Exception:  # noqa: BLE001 - never surface dependency details or key bytes
            raise ReviewerKeyError(
                "ui.reviewer.keygen_unavailable",
                "无法生成本机 reviewer 密钥：本机密钥生成器不可用（需要 OpenSSL 生成 ECDSA P-256 密钥）。",
            ) from None
        if not isinstance(pair, ReviewerKeyPair):
            raise ReviewerKeyError(
                "ui.reviewer.keygen_failed",
                "无法生成本机 reviewer 密钥：密钥生成器返回类型无效；未保存任何密钥。",
            )
        return pair

    def generate(
        self,
        repo_id: str,
        root: Path,
        seat: str,
        *,
        replace: bool = False,
    ) -> dict[str, Any]:
        if not isinstance(repo_id, str) or not repo_id:
            raise ReviewerKeyError(
                "ui.reviewer.invalid", "缺少仓库标识；未生成任何密钥。"
            )
        if not isinstance(replace, bool):
            raise ReviewerKeyError(
                "ui.reviewer.invalid_replace", "replace 必须是 JSON 布尔值。"
            )
        try:
            seat_name = reviewer_onboarding._seat_name(seat)
        except reviewer_onboarding.ReviewerOnboardingError:
            raise ReviewerKeyError(
                "ui.reviewer.invalid", "评审席名称无效；未生成任何密钥。"
            ) from None
        with self._lock:
            allowed, seat_keys, all_repo_ids = _repo_existing_keys(root)
            if seat_name not in allowed:
                raise ReviewerKeyError(
                    "ui.reviewer.invalid",
                    f"评审席 {seat_name} 不在当前 reviewer 计划配置中；未生成任何密钥。",
                )
            document = self._load_state()
            repos = document["repos"]
            raw_records = repos.get(repo_id, {})
            repo_records = raw_records if isinstance(raw_records, dict) else {}
            local_record = repo_records.get(seat_name)
            reference = self.reference_for(repo_id, seat_name)
            existing_secret = self._secret_material(reference)
            existing_local = local_record is not None or existing_secret is not None
            existing_published = seat_name in seat_keys
            existing = existing_local or existing_published
            if existing and not replace:
                raise ReviewerKeyError(
                    "ui.reviewer.key_exists",
                    f"评审席 {seat_name} 已有公钥或本机 reviewer 密钥；必须显式确认替换/轮换（replace）后才能重新生成，未覆盖任何内容。",
                )
            pair = self._call_keygen()
            _public_bytes, identifier = _validate_key_pair(
                pair.public_key, pair.private_key
            )
            known_ids = set(all_repo_ids)
            for repo_map in repos.values():
                if not isinstance(repo_map, Mapping):
                    continue
                for record in repo_map.values():
                    if not isinstance(record, Mapping):
                        continue
                    existing_id = record.get("key_id")
                    if isinstance(existing_id, str) and existing_id:
                        known_ids.add(existing_id)
            if identifier in known_ids:
                raise ReviewerKeyError(
                    "ui.reviewer.key_duplicate",
                    "生成的 reviewer 密钥与该评审席或其他评审席已有公钥重复；已拒绝覆盖，未保存任何私钥。",
                )
            store = getattr(self.secret_store, "store", None)
            if not callable(store):
                raise ReviewerKeyError(
                    "ui.reviewer.key_store_failed",
                    "本机 SecretStore 不可用，无法保存 reviewer 私钥；未生成或返回任何私钥。",
                )
            try:
                store(reference, pair.private_key)
            except Exception:  # noqa: BLE001 - never include key material in errors
                raise ReviewerKeyError(
                    "ui.reviewer.key_store_failed",
                    "无法把 reviewer 私钥写入本机 SecretStore；未返回或写入仓库任何私钥。",
                ) from None
            updated_records = dict(repo_records)
            updated_records[seat_name] = {
                "key_id": identifier,
                "reference": reference.to_dict(),
                "updated_at": datetime.now(UTC).isoformat(timespec="seconds").replace(
                    "+00:00", "Z"
                ),
            }
            updated_repos = dict(repos)
            updated_repos[repo_id] = updated_records
            updated_document = {"schema": STATE_SCHEMA, "repos": updated_repos}
            try:
                self._write_state(updated_document)
            except ReviewerKeyError:
                if existing_secret is not None:
                    try:
                        store(reference, existing_secret)
                    except Exception:  # noqa: BLE001 - best-effort rollback
                        pass
                else:
                    deleter = getattr(self.secret_store, "delete", None)
                    if callable(deleter):
                        try:
                            deleter(reference)
                        except Exception:  # noqa: BLE001 - best-effort rollback
                            pass
                raise
            status = "replaced" if existing else "generated"
            return {
                "public_key": pair.public_key,
                "key_id": identifier,
                "status": status,
            }


__all__ = [
    "OPENSSL_TIMEOUT_SECONDS",
    "ReviewerKeyError",
    "ReviewerKeyPair",
    "ReviewerKeyService",
    "STATE_FILENAME",
    "STATE_SCHEMA",
    "generate_ecdsa_p256_keypair",
]


class RootKeyError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _normalise_fingerprint(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    raw = value.strip().strip('"').strip("'").lower()
    if raw.startswith("sha256:"):
        raw = raw[len("sha256:") :]
    digits = raw.replace(":", "")
    if len(digits) != 64 or any(ch not in "0123456789abcdef" for ch in digits):
        return None
    return ":".join(digits[index : index + 2] for index in range(0, 64, 2))


def _pem_fingerprint(text: str) -> str | None:
    try:
        encoded = "".join(
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.startswith("-----")
        )
        der = base64.b64decode(encoded, validate=True)
    except (OSError, ValueError):
        return None
    digest = hashlib.sha256(der).hexdigest()
    return ":".join(digest[index : index + 2] for index in range(0, len(digest), 2))


def _read_anchor(root: Path) -> dict[str, Any] | None:
    trustees = root / "root" / "trustees.yaml"
    if not trustees.is_file():
        return None
    try:
        text = trustees.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    key_id = ""
    fingerprint = ""
    public_key_file = "root/trustees.public.pem"
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("key_id:") and not key_id:
            key_id = stripped.split(":", 1)[1].strip().strip('"').strip("'")
        elif stripped.startswith("fingerprint:") and not fingerprint:
            fingerprint = stripped.split(":", 1)[1].strip().strip('"').strip("'")
        elif stripped.startswith("public_key_file:") and not public_key_file:
            public_key_file = stripped.split(":", 1)[1].strip().strip('"').strip("'")
    public_path = (root / public_key_file).resolve()
    try:
        public_path.relative_to(root.resolve())
    except ValueError:
        public_path = root / "root" / "trustees.public.pem"
    pem_fingerprint = None
    if public_path.is_file():
        try:
            pem_fingerprint = _pem_fingerprint(public_path.read_text(encoding="utf-8"))
        except OSError:
            pem_fingerprint = None
    declared = _normalise_fingerprint(fingerprint)
    return {
        "key_id": key_id or "root",
        "fingerprint": declared or pem_fingerprint,
        "public_key_file": public_key_file,
        "public_key_present": public_path.is_file(),
        "fingerprint_matches_public_key": bool(
            declared and pem_fingerprint and declared == pem_fingerprint
        ),
        "public_key_path": str(public_path),
    }


def _cosign_path(cosign: str = "cosign") -> str:
    resolved = shutil.which(cosign)
    return resolved or cosign


def _public_pem_for_key(key_path: Path, passphrase: str, cosign: str) -> str:
    if not passphrase:
        raise RootKeyError("root_key.passphrase_required", "需要输入 Root 密钥口令")
    env = dict(os.environ)
    env["COSIGN_PASSWORD"] = passphrase
    try:
        completed = subprocess.run(
            [_cosign_path(cosign), "public-key", "--key", str(key_path)],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RootKeyError("root_key.cosign_failed", "无法调用 cosign 读取 Root 密钥") from None
    pem = (completed.stdout or "").strip()
    if completed.returncode != 0 or "BEGIN PUBLIC KEY" not in pem:
        raise RootKeyError("root_key.invalid_key", "Root 密钥无效或口令错误")
    return pem + "\n"


def _paths(root: Path, state_dir: Path) -> tuple[Path, Path]:
    base = (Path(state_dir).expanduser() / "root-key").resolve()
    try:
        base.relative_to(root.resolve())
    except ValueError:
        pass
    else:
        raise RootKeyError(
            "root_key.unsafe_state_dir",
            "Root 密钥不能存放在仓库目录内",
        )
    return base, base / "root.key"


def _metadata_path(state_dir: Path) -> Path:
    return (Path(state_dir).expanduser() / "root-key" / "root-key.json").resolve()


def _read_metadata(state_dir: Path) -> dict[str, Any] | None:
    path = _metadata_path(state_dir)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_metadata(state_dir: Path, metadata: Mapping[str, Any]) -> None:
    base = _metadata_path(state_dir).parent
    base.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(base, 0o700)
    except OSError:
        pass
    target = _metadata_path(state_dir)
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(dict(metadata), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    try:
        os.chmod(temp, 0o600)
    except OSError:
        pass
    os.replace(temp, target)


def _store_key(root: Path, state_dir: Path, key_bytes: bytes, metadata: Mapping[str, Any]) -> None:
    base, key_path = _paths(root, state_dir)
    base.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(base, 0o700)
    except OSError:
        pass
    temp = key_path.with_suffix(".tmp")
    temp.write_bytes(key_bytes)
    try:
        os.chmod(temp, 0o600)
    except OSError:
        pass
    os.replace(temp, key_path)
    record = dict(metadata)
    record["path"] = str(key_path)
    _write_metadata(state_dir, record)


def status(root: Path, state_dir: Path) -> dict[str, Any]:
    anchor = _read_anchor(root)
    metadata = _read_metadata(state_dir)
    _, key_path = _paths(root, state_dir)
    local_present = bool(metadata) and key_path.is_file()
    local_fingerprint = metadata.get("fingerprint") if metadata else None
    matches_anchor = bool(
        anchor
        and local_present
        and local_fingerprint
        and anchor.get("fingerprint")
        and _normalise_fingerprint(local_fingerprint) == _normalise_fingerprint(anchor.get("fingerprint"))
    )
    registry_path = root / "root" / "seat-registry.json"
    registry_present = registry_path.is_file()
    registry_signed = False
    registry_digest = None
    if registry_present:
        try:
            loaded = seat_registry.load_seat_registry(registry_path)
            registry_signed = loaded.signature_key_id is not None
            if loaded.signature_key_id is not None:
                registry_digest = seat_registry.registry_digest(
                    json.loads(registry_path.read_text(encoding="utf-8-sig"))
                )
        except (OSError, ValueError, seat_registry.SeatRegistryError):
            registry_signed = False
    bundle_path = root / "root" / "seat-registry.json.bundle"
    policy_path = root / "root" / "quorum-policy.json"
    keys_dir = root / "keys"
    key_files = sorted(path.name for path in keys_dir.glob("*.pub")) if keys_dir.is_dir() else []
    return {
        "schema": "change-harness/local-root-key/v0.1",
        "anchor": anchor,
        "local_key": {
            "present": local_present,
            "fingerprint": local_fingerprint if local_present else None,
            "key_id": (metadata or {}).get("key_id") if local_present else None,
            "matches_anchor": matches_anchor,
            "source": (metadata or {}).get("source") if local_present else None,
            "path": str(key_path) if local_present else None,
        },
        "artifacts": {
            "seat_registry_present": registry_present,
            "seat_registry_signed": registry_signed,
            "seat_registry_digest": registry_digest,
            "bundle_present": bundle_path.is_file(),
            "quorum_policy_present": policy_path.is_file(),
            "keys_dir_present": keys_dir.is_dir(),
            "keys": key_files,
        },
        "can_sign": bool(
            anchor
            and anchor.get("public_key_present")
            and anchor.get("fingerprint")
            and matches_anchor
            and registry_present
        ),
        "needs_import": bool(anchor and anchor.get("fingerprint") and not matches_anchor),
    }


def _replace_yaml_value(text: str, field: str, value: str, *, quoted: bool = False) -> str:
    rendered = f'"{value}"' if quoted else value
    pattern = re.compile(rf"(?m)^(\s*{re.escape(field)}:\s*).*$")
    if pattern.search(text):
        return pattern.sub(lambda match: f"{match.group(1)}{rendered}", text, count=1)
    return text


def _sign_bundle_with_key(
    key_path: Path,
    payload_path: Path,
    bundle_path: Path,
    passphrase: str,
    cosign: str,
) -> None:
    env = dict(os.environ)
    env["COSIGN_PASSWORD"] = passphrase
    with tempfile.TemporaryDirectory(prefix="ch-root-bundle-") as raw_tmp:
        temp_bundle = Path(raw_tmp) / "bundle.json"
        try:
            completed = subprocess.run(
                [
                    _cosign_path(cosign),
                    "sign-blob",
                    "--key",
                    str(key_path),
                    "--yes",
                    "--bundle",
                    str(temp_bundle),
                    str(payload_path),
                ],
                capture_output=True,
                text=True,
                env=env,
                timeout=60,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise RootKeyError("root_key.anchor_sign_failed", "无法为 Root 信任策略生成签名包") from None
        if completed.returncode != 0 or not temp_bundle.is_file():
            raise RootKeyError("root_key.anchor_sign_failed", "Root 信任策略签名失败")
        bundle_path.write_bytes(temp_bundle.read_bytes())


def _activate_new_anchor(
    root: Path,
    key_path: Path,
    passphrase: str,
    public_pem: str,
    new_key_id: str,
    fingerprint: str,
    cosign: str,
) -> None:
    root_dir = root / "root"
    root_dir.mkdir(parents=True, exist_ok=True)
    public_path = root_dir / "trustees.public.pem"
    _write_if_changed(public_path, public_pem)
    trustees_path = root_dir / "trustees.yaml"
    if not trustees_path.is_file():
        raise RootKeyError("root_key.anchor_missing", "仓库缺少 root/trustees.yaml，无法重建 Root 锚点")
    trustees = trustees_path.read_text(encoding="utf-8")
    trustees = _replace_yaml_value(trustees, "key_id", new_key_id)
    trustees = _replace_yaml_value(trustees, "fingerprint", fingerprint, quoted=True)
    trustees = _replace_yaml_value(trustees, "key_custody", "local-ui-encrypted-file")
    trustees = _replace_yaml_value(trustees, "backup", "local-state")
    _write_if_changed(trustees_path, trustees)
    digest = "sha256:" + hashlib.sha256(public_pem.encode("utf-8")).hexdigest()
    gates_path = root_dir / "gates.lock"
    if gates_path.is_file():
        gates = gates_path.read_text(encoding="utf-8")
        gates = _replace_yaml_value(gates, "fingerprint", fingerprint, quoted=True)
        gates = re.sub(
            r"(?m)^(\s*public_key_digest:\s*)sha256:[0-9a-f]+",
            lambda match: f"{match.group(1)}{digest}",
            gates,
            count=1,
        )
        gates = re.sub(
            r"(?m)^(\s*public-key:\s*)sha256:[0-9a-f]+",
            lambda match: f"{match.group(1)}{digest}",
            gates,
            count=1,
        )
        _write_if_changed(gates_path, gates)
    policy_path = root_dir / "trust-policy.json"
    if policy_path.is_file():
        try:
            policy = json.loads(policy_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            raise RootKeyError("root_key.trust_policy_invalid", "root/trust-policy.json 无法解析") from None
        if not isinstance(policy, dict):
            raise RootKeyError("root_key.trust_policy_invalid", "root/trust-policy.json 必须是 JSON 对象")
        policy["root_fingerprint"] = fingerprint
        _write_if_changed(policy_path, json.dumps(policy, indent=2, ensure_ascii=False) + "\n")
        _sign_bundle_with_key(
            key_path,
            policy_path,
            root_dir / "trust-policy.bundle",
            passphrase,
            cosign,
        )
    lightweight_path = root_dir / "lightweight-policy.json"
    if lightweight_path.is_file():
        try:
            lightweight = json.loads(lightweight_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            raise RootKeyError("root_key.lightweight_policy_invalid", "root/lightweight-policy.json 无法解析") from None
        if isinstance(lightweight, dict):
            lightweight["root_fingerprint"] = fingerprint
            _write_if_changed(
                lightweight_path,
                json.dumps(lightweight, indent=2, ensure_ascii=False) + "\n",
            )
            _sign_bundle_with_key(
                key_path,
                lightweight_path,
                root_dir / "lightweight-policy.bundle",
                passphrase,
                cosign,
            )


def generate_key(
    root: Path,
    state_dir: Path,
    *,
    passphrase: object,
    replace: bool = False,
    replace_anchor: bool = False,
    sign_registry_after: bool = False,
    cosign: str = "cosign",
) -> dict[str, Any]:
    if not isinstance(passphrase, str) or len(passphrase) < 16:
        raise RootKeyError("root_key.weak_passphrase", "Root 密钥口令至少 16 个字符")
    base, key_path = _paths(root, state_dir)
    if key_path.exists() and not replace:
        raise RootKeyError(
            "root_key.local_key_exists",
            "本机已有 Root 密钥；如需替换请勾选“覆盖本机 Root 密钥”",
        )
    anchor = _read_anchor(root)
    if replace_anchor and not anchor:
        raise RootKeyError(
            "root_key.anchor_missing",
            "当前仓库没有 root/trustees.yaml 锚点，无法重建 Root",
        )
    with tempfile.TemporaryDirectory(prefix="ch-root-keygen-") as raw_tmp:
        prefix = Path(raw_tmp) / "root"
        env = dict(os.environ)
        env["COSIGN_PASSWORD"] = passphrase
        try:
            completed = subprocess.run(
                [
                    _cosign_path(cosign),
                    "generate-key-pair",
                    "--output-key-prefix",
                    str(prefix),
                ],
                capture_output=True,
                text=True,
                env=env,
                timeout=60,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise RootKeyError("root_key.cosign_failed", "无法调用 cosign 生成 Root 密钥") from None
        if completed.returncode != 0 or not (Path(raw_tmp) / "root.key").is_file():
            raise RootKeyError("root_key.generate_failed", "生成 Root 密钥失败")
        key_bytes = (Path(raw_tmp) / "root.key").read_bytes()
        public_pem = _public_pem_for_key(Path(raw_tmp) / "root.key", passphrase, cosign)
    fingerprint = _pem_fingerprint(public_pem)
    matches_anchor = bool(
        anchor
        and anchor.get("fingerprint")
        and fingerprint
        and _normalise_fingerprint(anchor.get("fingerprint")) == _normalise_fingerprint(fingerprint)
    )
    if replace_anchor:
        new_key_id = f"root-local-{datetime.now(timezone.utc).strftime('%Y%m%d')}"
    elif matches_anchor and anchor and anchor.get("key_id"):
        new_key_id = str(anchor.get("key_id"))
    else:
        new_key_id = f"root-{str(fingerprint or '').replace(':', '')[:16]}"
    metadata = {
        "schema": "change-harness/local-root-key/v0.1",
        "fingerprint": fingerprint,
        "key_id": new_key_id,
        "public_key_pem": public_pem,
        "source": "generated",
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "matches_anchor_at_creation": matches_anchor or replace_anchor,
    }
    _store_key(root, state_dir, key_bytes, metadata)
    if replace_anchor:
        _activate_new_anchor(
            root,
            key_path,
            passphrase,
            public_pem,
            new_key_id,
            str(fingerprint),
            cosign,
        )
        if sign_registry_after:
            signed_document = sign_registry(
                root,
                state_dir,
                passphrase=passphrase,
                cosign=cosign,
            )
            signed_document["rotated_anchor"] = True
            signed_document["notice"] = (
                "已生成新 Root 密钥、更新当前仓库 Root 锚点，并完成 Seat Registry / Bundle / Quorum Policy / keys 签名。"
            )
            return signed_document
    document = status(root, state_dir)
    document["ok"] = True
    document["action"] = "generate"
    document["rotated_anchor"] = bool(replace_anchor)
    document["warning"] = (
        None
        if matches_anchor or replace_anchor
        else (
            "新生成的 Root 密钥与当前仓库 root/trustees.public.pem 不匹配；"
            "它不会替换现有 Root 锚点，也不能直接为当前仓库签名。"
        )
    )
    if replace_anchor:
        document["notice"] = (
            "已生成新 Root 密钥并更新当前仓库的 Root 锚点；"
            "下一步请点击“用本机 Root 签名并生成 Quorum 产物”。"
        )
    return document


def import_key(
    root: Path,
    state_dir: Path,
    *,
    key_text: object,
    passphrase: object,
    replace: bool = False,
    sign_registry_after: bool = False,
    cosign: str = "cosign",
) -> dict[str, Any]:
    if not isinstance(key_text, str) or not key_text.strip():
        raise RootKeyError("root_key.key_required", "请选择要导入的 Root 密钥文件")
    if len(key_text) > 65536:
        raise RootKeyError("root_key.key_too_large", "Root 密钥文件过大")
    if not isinstance(passphrase, str) or not passphrase:
        raise RootKeyError("root_key.passphrase_required", "需要输入 Root 密钥口令")
    base, key_path = _paths(root, state_dir)
    if key_path.exists() and not replace:
        raise RootKeyError(
            "root_key.local_key_exists",
            "本机已有 Root 密钥；如需替换请勾选“覆盖本机 Root 密钥”",
        )
    with tempfile.TemporaryDirectory(prefix="ch-root-import-") as raw_tmp:
        temp_key = Path(raw_tmp) / "root.key"
        temp_key.write_text(key_text.strip() + "\n", encoding="utf-8")
        try:
            os.chmod(temp_key, 0o600)
        except OSError:
            pass
        public_pem = _public_pem_for_key(temp_key, passphrase, cosign)
        key_bytes = temp_key.read_bytes()
    fingerprint = _pem_fingerprint(public_pem)
    anchor = _read_anchor(root)
    if anchor and anchor.get("fingerprint"):
        if not fingerprint or _normalise_fingerprint(anchor.get("fingerprint")) != _normalise_fingerprint(fingerprint):
            raise RootKeyError(
                "root_key.anchor_mismatch",
                "导入的 Root 密钥指纹与当前仓库 root/trustees.public.pem 不一致",
            )
    metadata = {
        "schema": "change-harness/local-root-key/v0.1",
        "fingerprint": fingerprint,
        "key_id": (anchor or {}).get("key_id") or f"root-{str(fingerprint or '').replace(':', '')[:16]}",
        "public_key_pem": public_pem,
        "source": "imported",
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "matches_anchor_at_creation": True,
    }
    _store_key(root, state_dir, key_bytes, metadata)
    if sign_registry_after and (root / "root" / "seat-registry.json").is_file():
        signed_document = sign_registry(
            root,
            state_dir,
            passphrase=passphrase,
            cosign=cosign,
        )
        signed_document["action"] = "import"
        signed_document["signed_automatically"] = True
        return signed_document
    document = status(root, state_dir)
    document["ok"] = True
    document["action"] = "import"
    return document


def _cosign_sign_payload(key_path: Path, payload: bytes, passphrase: str, cosign: str) -> str:
    with tempfile.TemporaryDirectory(prefix="ch-root-sign-") as raw_tmp:
        payload_path = Path(raw_tmp) / "payload"
        bundle_path = Path(raw_tmp) / "payload.bundle"
        payload_path.write_bytes(payload)
        env = dict(os.environ)
        env["COSIGN_PASSWORD"] = passphrase
        try:
            completed = subprocess.run(
                [
                    _cosign_path(cosign),
                    "sign-blob",
                    "--key",
                    str(key_path),
                    "--yes",
                    "--bundle",
                    str(bundle_path),
                    str(payload_path),
                ],
                capture_output=True,
                text=True,
                env=env,
                timeout=60,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise RootKeyError("root_key.sign_failed", "无法调用 cosign 签名") from None
        if completed.returncode != 0 or not bundle_path.is_file():
            raise RootKeyError("root_key.sign_failed", "Root 密钥签名失败或口令错误")
        try:
            bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
            signature = bundle["messageSignature"]["signature"]
        except (OSError, ValueError, KeyError, TypeError):
            raise RootKeyError("root_key.sign_failed", "cosign 返回的签名包无效") from None
        if not isinstance(signature, str) or not signature:
            raise RootKeyError("root_key.sign_failed", "cosign 没有返回签名")
        return signature


def _write_if_changed(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


def verify_key_passphrase(
    root: Path,
    state_dir: Path,
    *,
    passphrase: object,
    cosign: str = "cosign",
) -> dict[str, Any]:
    if not isinstance(passphrase, str) or not passphrase:
        raise RootKeyError("root_key.passphrase_required", "需要输入 Root 密钥口令")
    document = status(root, state_dir)
    if not document["local_key"]["present"]:
        raise RootKeyError("root_key.missing", "本机还没有 Root 密钥；请先在 Root 密钥卡片生成或导入")
    anchor = document.get("anchor") or {}
    if not anchor.get("fingerprint"):
        raise RootKeyError("root_key.anchor_missing", "仓库缺少 Root 指纹，无法验证本机 Root 密钥")
    if not document["local_key"]["matches_anchor"]:
        raise RootKeyError("root_key.anchor_mismatch", "本机 Root 密钥与仓库锚点不匹配，不能执行 Root 操作")
    _, key_path = _paths(root, state_dir)
    pem = _public_pem_for_key(key_path, passphrase, cosign)
    if _normalise_fingerprint(_pem_fingerprint(pem)) != _normalise_fingerprint(anchor.get("fingerprint")):
        raise RootKeyError("root_key.passphrase_invalid", "Root 密钥口令错误")
    return document


def sign_registry(
    root: Path,
    state_dir: Path,
    *,
    passphrase: object,
    cosign: str = "cosign",
    required_seats: int = 2,
) -> dict[str, Any]:
    if not isinstance(passphrase, str) or not passphrase:
        raise RootKeyError("root_key.passphrase_required", "需要输入 Root 密钥口令")
    document = status(root, state_dir)
    if not document["local_key"]["present"]:
        raise RootKeyError("root_key.missing", "本机还没有 Root 密钥；请先生成或导入")
    anchor = document.get("anchor") or {}
    if not anchor.get("public_key_present") or not anchor.get("fingerprint"):
        raise RootKeyError("root_key.anchor_missing", "仓库缺少 root/trustees.public.pem 或 Root 指纹")
    if not document["local_key"]["matches_anchor"]:
        raise RootKeyError(
            "root_key.anchor_mismatch",
            "本机 Root 密钥与仓库 root/trustees.public.pem 不匹配，不能签名",
        )
    registry_path = root / "root" / "seat-registry.json"
    if not registry_path.is_file():
        raise RootKeyError("root_key.registry_missing", "缺少 root/seat-registry.json 候选，请先生成候选")
    _, key_path = _paths(root, state_dir)
    public_pem = _public_pem_for_key(key_path, passphrase, cosign)
    if _normalise_fingerprint(_pem_fingerprint(public_pem)) != _normalise_fingerprint(anchor.get("fingerprint")):
        raise RootKeyError("root_key.anchor_mismatch", "Root 密钥口令错误或密钥与仓库锚点不匹配")
    try:
        candidate = json.loads(registry_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise RootKeyError("root_key.registry_invalid", "root/seat-registry.json 无法解析") from None
    if not isinstance(candidate, dict):
        raise RootKeyError("root_key.registry_invalid", "root/seat-registry.json 必须是 JSON 对象")
    try:
        signed = seat_registry.sign_registry(
            candidate,
            key_id=str(anchor.get("key_id") or "root"),
            signer=lambda payload: _cosign_sign_payload(key_path, payload, passphrase, cosign),
        )
    except (OSError, ValueError, seat_registry.SeatRegistryError):
        raise RootKeyError("root_key.registry_sign_failed", "Seat Registry 签名失败") from None
    _write_if_changed(registry_path, json.dumps(signed, indent=2, ensure_ascii=False) + "\n")
    bundle_path = root / "root" / "seat-registry.json.bundle"
    env = dict(os.environ)
    env["COSIGN_PASSWORD"] = passphrase
    with tempfile.TemporaryDirectory(prefix="ch-root-bundle-") as raw_tmp:
        temp_bundle = Path(raw_tmp) / "seat-registry.json.bundle"
        try:
            completed = subprocess.run(
                [
                    _cosign_path(cosign),
                    "sign-blob",
                    "--key",
                    str(key_path),
                    "--yes",
                    "--bundle",
                    str(temp_bundle),
                    str(registry_path),
                ],
                capture_output=True,
                text=True,
                env=env,
                timeout=60,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise RootKeyError("root_key.bundle_failed", "无法生成 Root signature bundle") from None
        if completed.returncode != 0 or not temp_bundle.is_file():
            raise RootKeyError("root_key.bundle_failed", "Root signature bundle 生成失败")
        bundle_path.write_bytes(temp_bundle.read_bytes())
    policy_path = root / "root" / "quorum-policy.json"
    policy = {
        "required_seats": int(required_seats),
        "require_distinct_vendor": True,
        "require_distinct_model_family": True,
        "require_distinct_framework": True,
        "require_distinct_context": True,
    }
    if not isinstance(policy["required_seats"], int) or not 1 <= policy["required_seats"] <= 3:
        raise RootKeyError("root_key.invalid_required_seats", "required_seats 必须在 1 到 3 之间")
    _write_if_changed(policy_path, json.dumps(policy, indent=2, sort_keys=True) + "\n")
    keys_dir = root / "keys"
    keys_dir.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    roster_path = root / "root" / "seat-roster.json"
    if roster_path.is_file():
        try:
            roster = json.loads(roster_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            roster = {}
        if isinstance(roster, dict):
            for agent in sorted(roster):
                if not isinstance(agent, str) or "/" in agent or "\\" in agent or agent in (".", ".."):
                    continue
                pub_path = root / "root" / "reviewer-pubkeys" / f"{agent}.pub"
                if not pub_path.is_file():
                    continue
                data = pub_path.read_bytes()
                key_id = hashlib.sha256(data).hexdigest()
                target = keys_dir / f"{key_id}.pub"
                if not target.exists() or target.read_bytes() != data:
                    target.write_bytes(data)
                copied.append(target.name)
    from ..verification.signature import CosignVerifier, public_key_digest

    public_path = Path(str(anchor.get("public_key_path") or (root / "root" / "trustees.public.pem")))
    verifier = CosignVerifier(public_path, _cosign_path(cosign), public_key_digest(public_path))
    verification = verifier.verify(registry_path, bundle_path)
    if not verification.ok:
        raise RootKeyError("root_key.verify_failed", f"Root 签名验证失败：{verification.detail}")
    result = status(root, state_dir)
    result["ok"] = True
    result["action"] = "sign"
    result["signed"] = {
        "fingerprint": anchor.get("fingerprint"),
        "registry_digest": seat_registry.registry_digest(signed),
        "bundle": "root/seat-registry.json.bundle",
        "quorum_policy": "root/quorum-policy.json",
        "keys": copied,
        "verified": True,
    }
    return result
