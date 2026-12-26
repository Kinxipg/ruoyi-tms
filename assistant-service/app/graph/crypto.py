"""会话存储里的敏感值加密（AES-GCM）。

为什么需要它：checkpointer 会把 state 原样落盘（SQLite 文件或 Postgres 表），
而 state 里必然带身份证号、手机号、用户原话。**磁盘上躺着明文身份证号**在等保
和答辩现场都是硬伤，所以 `sensitive:true` 的字段在写之前全部加密。

设计取舍（刻意做小）：
- 不加密整个 state，只加密「敏感字段的值 + 用户原话」。加密整块会让 checkpointer
  的按 key 增量合并失效，也看不出会话结构。
- 密文带 `enc:v1:` 前缀：一眼能看出这格是密文；误把明文当密文解会立刻报错，
  而不是悄悄返回垃圾。
- key 从 `ASSISTANT_SESSION_KEY` 派生（SHA-256 → 32 字节）。换 key 等于丢历史会话，
  这正是想要的语义：旧会话解不开就该作废，而不是被读成乱码。
- 明文不进日志：本模块只做编解码，调用方负责别把明文写日志。
"""

import base64
import hashlib
import logging
import os
from typing import Any, Dict, Optional, Set

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..settings import get_settings

logger = logging.getLogger("assistant.crypto")

PREFIX = "enc:v1:"
NONCE_LEN = 12

# 这两个 key 装的是用户原话与原始文本：用户可能把身份证写在一句话里，
# 所以整段原话一律当敏感处理，不做逐字识别。
_ALWAYS_SEAL_KEYS = ("text", "original_text", "extra_text", "revision_text")
# 这些子 map 的 key 就是字段 prop，按字段定义决定要不要加密
# answers / current_values 整块都是用户输入，不看字段定义、一律加密
_ALWAYS_SEAL_MAPS = ("answers", "current_values")
_FIELD_MAP_KEYS = ("raw", "filled")


def _derive_key(secret: Optional[str] = None) -> bytes:
    raw = (secret if secret is not None else get_settings().session_key) or ""
    if not raw:
        raise RuntimeError("ASSISTANT_SESSION_KEY 为空，拒绝以无密钥方式落盘敏感值")
    return hashlib.sha256(("tms-assistant|" + raw).encode("utf-8")).digest()


def is_sealed(value: Any) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def seal_text(value: Any, secret: Optional[str] = None) -> Any:
    if not isinstance(value, str) or not value:
        return value
    if is_sealed(value):  # 幂等：重复加密同一格会解不开
        return value
    nonce = os.urandom(NONCE_LEN)
    blob = AESGCM(_derive_key(secret)).encrypt(nonce, value.encode("utf-8"), None)
    return PREFIX + base64.urlsafe_b64encode(nonce + blob).decode("ascii")


def open_text(value: Any, secret: Optional[str] = None) -> Any:
    if not is_sealed(value):
        return value
    try:
        payload = base64.urlsafe_b64decode(value[len(PREFIX):].encode("ascii"))
        nonce, blob = payload[:NONCE_LEN], payload[NONCE_LEN:]
        return AESGCM(_derive_key(secret)).decrypt(nonce, blob, None).decode("utf-8")
    except Exception as exc:  # key 换了 / 数据损坏
        logger.warning("会话密文解不开（key 变更或数据损坏）：%s", type(exc).__name__)
        return ""


def _sensitive_props(state: Dict[str, Any]) -> Set[str]:
    props: Set[str] = set()
    for item in state.get("schema_fields") or []:
        if isinstance(item, dict) and item.get("sensitive"):
            props.add(str(item.get("prop") or ""))
    props.discard("")
    return props


def _walk_open(value: Any) -> Any:
    """递归解开任意嵌套结构里的密文（list/dict/标量都过一遍）。"""
    if isinstance(value, str):
        return open_text(value)
    if isinstance(value, dict):
        return {k: _walk_open(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_walk_open(v) for v in value]
    return value


def open_state(state: Dict[str, Any]) -> Dict[str, Any]:
    """节点入口用：把 state 里的密文解成明文工作副本（不改入参）。"""
    if not isinstance(state, dict):
        return state
    plain = dict(state)
    for key in _ALWAYS_SEAL_KEYS:
        plain[key] = _walk_open(plain.get(key))
    for key in _ALWAYS_SEAL_MAPS:
        block = plain.get(key)
        if isinstance(block, dict):
            plain[key] = {prop: _walk_open(item) for prop, item in block.items()}
    for key in _FIELD_MAP_KEYS:
        block = plain.get(key)
        if isinstance(block, dict):
            plain[key] = {prop: _walk_open(item) for prop, item in block.items()}
    result = plain.get("result")
    if isinstance(result, dict):
        opened = dict(result)
        if isinstance(opened.get("fields"), dict):
            opened["fields"] = {prop: _walk_open(v) for prop, v in opened["fields"].items()}
        for key in ("skipped", "rejected"):
            if isinstance(opened.get(key), list):
                opened[key] = _walk_open(opened[key])
        plain["result"] = opened
    return plain


def _seal_deep(value: Any) -> Any:
    """递归加密一个字段值里的**所有字符串**（含 candidates 这类列表）。

    踩过的坑：只加密 `value` 不够——`raw.idCard.candidates` 里同样躺着明文身份证
    （抽取器会把候选原样带出来），而 candidates 是个 list，被"只处理 dict 的 value 键"
    的写法整个跳过了。敏感字段的子树就整体封存，别逐键猜。
    """
    if isinstance(value, str):
        return seal_text(value)
    if isinstance(value, dict):
        return {k: _seal_deep(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_seal_deep(v) for v in value]
    return value


def _seal_nested(item: Any) -> Any:
    if isinstance(item, str):
        return seal_text(item)
    if isinstance(item, dict):
        # 这里只加密"值"类键：reason/label/field 是给人看的说明文字，加密后日志不可读
        return {
            k: (_seal_deep(v) if k in ("value", "text", "answer", "candidates") else v)
            for k, v in item.items()
        }
    if isinstance(item, list):
        return [_seal_nested(v) for v in item]
    return item


def _seal_field_map(block: Dict[str, Any], sensitive: Set[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for prop, item in block.items():
        out[prop] = _seal_deep(item) if (prop in sensitive or isinstance(item, (dict, list))) else item
    return out


def seal_dict_all(block: Any) -> Any:
    """把 dict 里所有字符串值加密（不看字段定义）。

    用于「还不知道 schema 时要落盘的用户数据」——典型是前端回传的 currentValues：
    图还没跑到 load_schema，无法判断哪一格敏感，而这些值本身全是用户填的表单数据。
    """
    if not isinstance(block, dict):
        return block
    return {k: _seal_deep(v) for k, v in block.items()}


def seal_state(patch: Dict[str, Any], plain: Dict[str, Any]) -> Dict[str, Any]:
    """节点出口用：把要落盘的 patch 里敏感值加密，其余原样返回。

    `plain` 用来判断哪些 prop 属于敏感字段（字段定义在 state.schema_fields 里）。
    """
    if not isinstance(patch, dict):
        return patch
    sensitive = _sensitive_props(plain or {})
    out = dict(patch)
    for key in _ALWAYS_SEAL_KEYS:
        if isinstance(out.get(key), str) and out[key]:
            out[key] = seal_text(out[key])
    for key in _ALWAYS_SEAL_MAPS:
        block = out.get(key)
        if isinstance(block, dict):
            out[key] = {prop: _seal_deep(item) for prop, item in block.items()}
    for key in _FIELD_MAP_KEYS:
        block = out.get(key)
        if isinstance(block, dict):
            out[key] = _seal_field_map(block, sensitive)
    result = out.get("result")
    if isinstance(result, dict):
        result = dict(result)
        if isinstance(result.get("fields"), dict):
            result["fields"] = _seal_field_map(result["fields"], sensitive)
        for key in ("skipped", "rejected"):
            if isinstance(result.get(key), list):
                result[key] = _seal_nested(result[key])
        out["result"] = result
    return out


def seal_maybe(value: Any) -> Any:
    """给「可能带敏感串」的任意值加密：字符串直接封，dict/list 递归封字符串。

    用在 `Command(resume=...)` 上——LangGraph 会把 resume 载荷原样写进
    `checkpoint_writes`（框架行为，不受我们的 state 加密管），不封就是明文落盘。
    """
    if isinstance(value, str):
        return seal_text(value)
    if isinstance(value, dict):
        return {k: seal_maybe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [seal_maybe(v) for v in value]
    return value


def open_maybe(value: Any) -> Any:
    """seal_maybe 的逆操作：没加过密的原样返回，加过密的解开。"""
    if isinstance(value, str):
        return open_text(value) if value.startswith(PREFIX) else value
    if isinstance(value, dict):
        return {k: open_maybe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [open_maybe(v) for v in value]
    return value
