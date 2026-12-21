"""Local reviewer key generation backed by the local SecretStore.

The local console can generate one ECDSA P-256 key pair per reviewer seat for
reviewers whose runner is local or self-hosted (adaptive/provider-agnostic; any
adapter/agent framework may use it). The private half is written only to the
injected SecretStore; the public half is returned to the browser so the existing
reviewer preview/write flow can register it. Private key material never enters
repository responses, logs, or metadata records.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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


def _generate_ecdsa_p256_keypair_with_cryptography() -> ReviewerKeyPair | None:
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
    except ImportError:
        return None
    try:
        key = ec.generate_private_key(ec.SECP256R1())
        private_key = key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("ascii")
        public_key = key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("ascii")
        _validate_key_pair(public_key, private_key)
    except Exception:  # noqa: BLE001 - fall back to the existing OpenSSL error
        return None
    return ReviewerKeyPair(public_key=public_key, private_key=private_key)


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
            fallback = _generate_ecdsa_p256_keypair_with_cryptography()
            if fallback is not None:
                return fallback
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
