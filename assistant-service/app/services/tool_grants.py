"""工具白名单授权：按 ``form_key × RuoYi roleKey`` 从 ``tms_assistant_tool_grant`` 读取。

优先级与兜底语义：
- 显式指定 ``role_keys`` 且 ``tms_assistant_tool_grant`` 表里**存在该角色记录**时，严格以 DB 为准；
  表里的 ``allowed=0`` 记录就是显式封禁。
- 若 DB 不可用（测试离线 / 表还没建），回退到代码内置最小只读白名单（绝不回退到"全部放行"）。
- 任何名字带写操作语义（submit/save/insert/update/delete/drop/create 等）的工具**无条件拒绝**——
  永不代提交由工具名和策略双层硬保证。
"""

from __future__ import annotations
import sys
from pathlib import Path
_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import logging
import os
import threading
import time
from typing import Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger("assistant.tool_grants")

# 内部 Agent 默认可用只读工具（不含任何提交/落库工具）
DEFAULT_AGENT_TOOLS: Tuple[str, ...] = (
    "get_form_schema",
    "extract_fields",
    "validate_fields",
    "suggest_fill",
    "search_datasource",
    "ocr_extract",
)

WRITE_TOOL_WORDS = (
    "submit", "save", "insert", "update", "delete", "drop", "create", "remove", "write", "execute_sql"
)

_CACHE_TTL = 30.0
_cache_lock = threading.Lock()
_cache: Dict[str, Tuple[float, Dict[Tuple[str, str], bool]]] = {}


def is_write_like(tool_name: str) -> bool:
    lowered = (tool_name or "").lower()
    return any(word in lowered for word in WRITE_TOOL_WORDS)


def _load_db_grants(role_keys: Tuple[str, ...]) -> Dict[Tuple[str, str], bool]:
    """查询 tms_assistant_tool_grant；查不到行返回空 dict（调用方区分未配置与显式拒绝）。"""
    if not role_keys or os.getenv("ASSISTANT_TOOL_GRANT_DB", "1") == "0":
        return {}
    now = time.time()
    cache_key = ",".join(sorted(role_keys))
    with _cache_lock:
        hit = _cache.get(cache_key)
        if hit and now - hit[0] < _CACHE_TTL:
            return dict(hit[1])
    try:
        import pymysql
        from .settings import get_settings

        st = get_settings()
        conn = pymysql.connect(
            host=st.db_host, port=int(st.db_port), user=st.db_user, password=st.db_password,
            database=st.db_name, charset="utf8mb4", connect_timeout=2, read_timeout=2,
        )
        try:
            placeholders = ",".join(["%s"] * len(role_keys))
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT form_key, role_key, tool_name, allowed FROM tms_assistant_tool_grant "
                    f"WHERE role_key IN ({placeholders}) AND del_flag = '0'",
                    tuple(role_keys),
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        mapping: Dict[Tuple[str, str], bool] = {}
        for form_key, role_key, tool_name, allowed in rows or []:
            mapping[(str(form_key or "*"), str(tool_name))] = bool(int(allowed or 0))
            mapping.setdefault(("role:" + str(role_key), str(tool_name)), bool(int(allowed or 0)))
        with _cache_lock:
            _cache[cache_key] = (now, dict(mapping))
        return mapping
    except Exception as exc:  # noqa: BLE001
        logger.debug("tool_grant 表暂不可用，使用内置只读白名单：%s", type(exc).__name__)
        return {}


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def is_tool_allowed(
    tool_name: str,
    form_key: Optional[str] = None,
    role_keys: Iterable[str] = (),
    allow_suggest: bool = True,
) -> bool:
    """统一判定工具是否允许执行。越权调用方必须拿到 False，不得静默放行。"""
    if not tool_name or is_write_like(tool_name):
        return False
    if tool_name == "suggest_fill" and not allow_suggest:
        return False
    roles = tuple(dict.fromkeys(r.strip() for r in role_keys if r and str(r).strip()))
    grants = _load_db_grants(roles) if roles else {}
    fk = (form_key or "*").strip() or "*"
    if grants:
        # DB 显式配置过的工具按 (form_key, tool) 或 ("*", tool) 或角色专属判定
        if (fk, tool_name) in grants:
            return grants[(fk, tool_name)]
        if ("*", tool_name) in grants:
            return grants[("*", tool_name)]
        # 若该角色在 DB 里有记录但不含此工具 → 拒绝（白名单语义）
        return False
    # 角色级策略（严格最小权限，fail-closed）：
    if tool_name not in DEFAULT_AGENT_TOOLS:
        return False
    if roles:
        elevated = {"admin", "tmsDispatcher", "assistant", "writer"}
        if not (set(roles) & elevated):
            return tool_name == "get_form_schema"
        if tool_name == "ocr_extract" and not (set(roles) & {"admin", "tmsDispatcher", "assistant"}):
            return False
    return True


def effective_tools(
    form_key: Optional[str] = None,
    role_keys: Iterable[str] = (),
    available_tools: Optional[Iterable[str]] = None,
) -> List[str]:
    pool = list(available_tools or DEFAULT_AGENT_TOOLS)
    return sorted({t for t in pool if is_tool_allowed(t, form_key=form_key, role_keys=role_keys)})
