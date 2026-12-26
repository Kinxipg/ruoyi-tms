"""加密对象存储（Roadmap P4 / 照片对象存储：AES-GCM 加密、7 天 TTL 自动删除）。

与 `ocr_service` 的"识别副本 30 分钟 TTL"区分用途：
- `ocr_service._store_if_enabled` 处理的是推理过程临时副本（默认不落盘，开启后 30 分钟删）；
- 本模块面向需要归档留痕的照片对象（例如审核留档）：落盘即 AES-GCM 密文，文件名与元数据不含
  任何原始图片内容、EXIF 或识别文本；元数据只记录 objectId/formKey/字节数/SHA-256/到期时间。
- 读取必须显式 `get_object` 并做 AES-GCM 认证解密（密文被篡改直接拒绝）。
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import time
from typing import Any, Dict, Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

logger = logging.getLogger("assistant.object_store")

MAGIC = b"TMSOBJ1:"


class ObjectExpired(KeyError):
    """对象不存在或已过 TTL 被物理清除。"""


def _master_key(secret: Optional[str] = None) -> bytes:
    raw = secret or os.getenv("ASSISTANT_OBJECT_KEY") or (os.getenv("ASSISTANT_SESSION_KEY") or "tms-dev-object-key")
    return hashlib.sha256(("tms-object-store|" + raw).encode("utf-8")).digest()


def _dir(root: Optional[str] = None) -> str:
    base = root or os.getenv("ASSISTANT_OBJECT_STORE_DIR") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "..", "_state", "object_store"
    )
    os.makedirs(base, exist_ok=True)
    return os.path.abspath(base)


def _paths(base: str, object_id: str) -> tuple:
    # object_id 只允许我们生成的 hex id，防目录穿越
    if not object_id or not all(c in "0123456789abcdef" for c in object_id) or len(object_id) != 32:
        raise ValueError("非法 object_id")
    return os.path.join(base, object_id + ".bin"), os.path.join(base, object_id + ".json")


def put_object(
    data: bytes,
    form_key: str = "",
    ttl_seconds: int = 7 * 86400,
    root: Optional[str] = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """加密写入一个对象，默认 7 天过期。返回不含正文的元数据 dict。"""
    import secrets

    if not data:
        raise ValueError("空对象不能入对象存储")
    base = _dir(root)
    object_id = secrets.token_hex(16)
    ts = float(now if now is not None else time.time())
    nonce = os.urandom(12)
    # AAD 绑定 object_id 与创建时间，防止把密文改名替换到别的对象上
    aad = ("%s|%s" % (object_id, int(ts))).encode("ascii")
    cipher = AESGCM(_master_key()).encrypt(nonce, data, aad)
    blob_path, meta_path = _paths(base, object_id)
    with open(blob_path, "wb") as fh:
        fh.write(MAGIC + nonce + cipher)
    meta = {
        "objectId": object_id,
        "formKey": form_key or "-",
        "sizeBytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "createdAt": ts,
        "expiresAt": ts + int(ttl_seconds),
        "ttlSeconds": int(ttl_seconds),
        "encrypted": True,
    }
    with open(meta_path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False)
    logger.info(
        "object_store put object=%s form=%s bytes=%d ttl=%ds",
        object_id[:8], form_key or "-", len(data), ttl_seconds,
    )
    return meta


def get_object(object_id: str, root: Optional[str] = None, now: Optional[float] = None) -> bytes:
    """读取并解密对象；不存在或过期直接物理删除后抛 ``ObjectExpired``。"""
    base = _dir(root)
    blob_path, meta_path = _paths(base, object_id)
    if not os.path.isfile(blob_path) or not os.path.isfile(meta_path):
        raise ObjectExpired(object_id)
    with open(meta_path, encoding="utf-8") as fh:
        meta = json.load(fh)
    ts_now = float(now if now is not None else time.time())
    if float(meta.get("expiresAt") or 0) <= ts_now:
        delete_object(object_id, root=base)
        raise ObjectExpired(object_id)
    with open(blob_path, "rb") as fh:
        raw = fh.read()
    if not raw.startswith(MAGIC):
        raise ValueError("对象存储文件头非法")
    nonce = raw[len(MAGIC):len(MAGIC) + 12]
    cipher = raw[len(MAGIC) + 12:]
    aad = ("%s|%s" % (object_id, int(float(meta["createdAt"])))).encode("ascii")
    return AESGCM(_master_key()).decrypt(nonce, cipher, aad)


def delete_object(object_id: str, root: Optional[str] = None) -> bool:
    try:
        blob_path, meta_path = _paths(root or _dir(), object_id)
    except ValueError:
        return False
    removed = False
    for p in (blob_path, meta_path):
        if os.path.isfile(p):
            try:
                os.remove(p)
                removed = True
            except OSError:
                pass
    return removed


def purge_expired(root: Optional[str] = None, now: Optional[float] = None) -> int:
    """物理删除所有超过 TTL（默认 7 天）的加密对象，返回清除个数。"""
    base = _dir(root)
    ts_now = float(now if now is not None else time.time())
    removed = 0
    for entry in os.scandir(base):
        if not (entry.is_file() and entry.name.endswith(".json")):
            continue
        try:
            with open(entry.path, encoding="utf-8") as fh:
                meta = json.load(fh)
            if float(meta.get("expiresAt") or 0) <= ts_now:
                if delete_object(str(meta.get("objectId") or ""), root=base):
                    removed += 1
        except Exception:  # noqa: BLE001 - 单个坏文件不阻塞整轮清理
            logger.warning("对象存储元数据损坏，直接清理该损坏项")
            object_id = entry.name[:-5]
            if delete_object(object_id, root=base):
                removed += 1
    if removed:
        logger.info("object_store 已物理清除 %d 个过期对象", removed)
    return removed
