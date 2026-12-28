"""Local UI support for root key custody and seat registry signing.

The root private key is generated or imported on this machine and stored
outside the repository with mode 0600. The browser never receives private key
material; passphrases are used only for the duration of one local request.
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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from ..custody import registry as seat_registry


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
