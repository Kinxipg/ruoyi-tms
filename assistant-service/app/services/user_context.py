"""当前登录用户令牌与角色的运行时上下文（只在内存中存在，绝不写 LangGraph state / checkpoint）。

两条通道：
1. ContextVar：HTTP 请求入口设置，LangGraph 内部 `asyncio.to_thread(...)` 会自动把
   contextvars 传播到工作线程，因此同步的 lookup / LLM 工具调用都能拿到当前请求用户身份；
2. 内存 TokenBroker：多轮会话恢复（resume）时新请求重新传入 token，按 session_id 绑定，
   滑动 TTL 与会话 TTL 一致（默认 1800s）。checkpoint 里只存 user_key（用于灰度/归属校验），
   令牌本体永远不落盘、不进日志、不进审计 payload。
"""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import threading
import time
from typing import Dict, Iterable, List, Optional, Tuple

_TOKEN: contextvars.ContextVar[str] = contextvars.ContextVar("assistant_user_token", default="")
_USER_KEY: contextvars.ContextVar[str] = contextvars.ContextVar("assistant_user_key", default="")
_ROLES: contextvars.ContextVar[Tuple[str, ...]] = contextvars.ContextVar("assistant_user_roles", default=())
_TRACE_ID: contextvars.ContextVar[str] = contextvars.ContextVar("assistant_trace_id", default="-")
_SESSION_ID: contextvars.ContextVar[str] = contextvars.ContextVar("assistant_session_id", default="")
_TRACEPARENT: contextvars.ContextVar[str] = contextvars.ContextVar("assistant_traceparent", default="")


def sanitize_header(value: Optional[str], max_len: int = 4096) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    # 防 CR/LF header 注入与异常超长串
    if any(ch in text for ch in ("\r", "\n", "\x00")):
        return ""
    return text[:max_len]


def parse_roles(raw: Optional[str]) -> Tuple[str, ...]:
    if not raw:
        return ()
    parts = [p.strip() for p in str(raw).replace(";", ",").split(",") if p.strip()]
    return tuple(dict.fromkeys(parts))


class _TokenBroker:
    """按会话 id 保存最新一次有效 token（内存单进程；多实例部署时可外置到加密 Redis，默认不落明文）。"""

    def __init__(self, ttl_seconds: int = 1800) -> None:
        self.ttl_seconds = int(ttl_seconds)
        self._items: Dict[str, Dict] = {}
        self._lock = threading.Lock()

    def bind(
        self,
        session_id: Optional[str],
        token: Optional[str],
        roles: Iterable[str] = (),
        user_key: Optional[str] = None,
    ) -> None:
        sid = (session_id or "").strip()
        clean_token = sanitize_header(token)
        if not sid:
            return
        with self._lock:
            self._purge_locked(time.time())
            old = self._items.get(sid) or {}
            # 新请求没带 token 时沿用会话仍有效的旧 token（滑动续期）；带了则立即更新（支持重新登录换号）
            token_val = clean_token or str(old.get("token") or "")
            self._items[sid] = {
                "token": token_val,
                "roles": tuple(r for r in roles if r) or tuple(old.get("roles") or ()),
                "user_key": user_key if user_key is not None else old.get("user_key", ""),
                "expires_at": time.time() + self.ttl_seconds,
            }

    def get(self, session_id: Optional[str]) -> Dict:
        sid = (session_id or "").strip()
        if not sid:
            return {}
        now = time.time()
        with self._lock:
            item = self._items.get(sid)
            if not item:
                return {}
            if float(item.get("expires_at") or 0) <= now:
                self._items.pop(sid, None)
                return {}
            item["expires_at"] = now + self.ttl_seconds
            return dict(item)

    def drop(self, session_id: Optional[str]) -> None:
        sid = (session_id or "").strip()
        if sid:
            with self._lock:
                self._items.pop(sid, None)

    def _purge_locked(self, now: float) -> None:
        for key in [k for k, v in self._items.items() if float(v.get("expires_at") or 0) <= now]:
            self._items.pop(key, None)

    def purge_expired(self) -> int:
        with self._lock:
            before = len(self._items)
            self._purge_locked(time.time())
            return before - len(self._items)


BROKER = _TokenBroker()


@contextlib.contextmanager
def request_context(
    token: Optional[str] = None,
    user_key: Optional[str] = None,
    roles: Iterable[str] = (),
    trace_id: Optional[str] = None,
    session_id: Optional[str] = None,
    traceparent: Optional[str] = None,
):
    token_val = sanitize_header(token)
    sid = (session_id or "").strip()
    if sid and token_val:
        BROKER.bind(sid, token_val, roles, user_key)

    tokens = [
        _TOKEN.set(token_val or _TOKEN.get("")),
        _USER_KEY.set((user_key or "").strip() or _USER_KEY.get("")),
        _ROLES.set(tuple(r for r in roles if r) or _ROLES.get(())),
        _TRACE_ID.set((trace_id or "").strip() or _TRACE_ID.get("-")),
        _SESSION_ID.set(sid or _SESSION_ID.get("")),
        _TRACEPARENT.set(sanitize_header(traceparent, 128) or _TRACEPARENT.get("")),
    ]
    try:
        yield
    finally:
        for var, tok in zip((_TOKEN, _USER_KEY, _ROLES, _TRACE_ID, _SESSION_ID, _TRACEPARENT), tokens):
            var.reset(tok)


def current_token(session_id: Optional[str] = None) -> str:
    tok = _TOKEN.get("")
    if tok:
        return tok
    sid = (session_id or "").strip() or _SESSION_ID.get("")
    item = BROKER.get(sid)
    if item:
        tok = str(item.get("token") or "")
        if tok:
            # 同步回填 contextvar，保证同请求后续工作线程直接读到
            _TOKEN.set(tok)
        return tok
    return ""


def current_roles(session_id: Optional[str] = None) -> Tuple[str, ...]:
    roles = _ROLES.get(())
    if roles:
        return roles
    sid = (session_id or "").strip() or _SESSION_ID.get("")
    item = BROKER.get(sid)
    if item:
        return tuple(item.get("roles") or ())
    return ()


def current_user_key(session_id: Optional[str] = None) -> str:
    uk = _USER_KEY.get("")
    if uk:
        return uk
    sid = (session_id or "").strip() or _SESSION_ID.get("")
    item = BROKER.get(sid)
    return str(item.get("user_key") or "") if item else ""


def current_trace_id() -> str:
    return _TRACE_ID.get("-") or "-"


def current_traceparent() -> str:
    return _TRACEPARENT.get("")


def current_session_id() -> str:
    return _SESSION_ID.get("")


def identity_digest(token: Optional[str] = None, user_key: Optional[str] = None) -> str:
    """缓存 key 用的身份摘要（不存原始 token）。"""
    effective = token if token is not None else current_token()
    raw = "t:" + effective if effective else "u:" + (user_key if user_key is not None else current_user_key())
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
