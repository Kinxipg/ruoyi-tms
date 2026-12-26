"""多轮会话编排：起会话、续会话、取快照、结束会话。

这一层只做「会话生命周期 + 响应组装」，业务判定全在图上（nodes.py），
所以 Java 网关重启、侧车多 worker 都不会让会话语义漂移——状态在 checkpointer 里。
"""

import logging
import secrets
import time
from typing import Any, Dict, Optional

from langgraph.types import Command

from ..models import ChatReply, ChatRequest, FillData
from ..observability import record_trace
from ..services.revision import looks_like_revision
from ..services.user_context import BROKER
from ..settings import get_settings
from .build import build_graph
from .crypto import open_state, seal_dict_all, seal_maybe, seal_text
from .state import ChatState, empty_state
from .store import SessionStore

logger = logging.getLogger("assistant.runner")


class ChatSessionMissing(Exception):
    """会话不存在（或已被 TTL 清理）。"""


class ChatSessionClosed(Exception):
    """会话已出结论，没有待回答的问题。"""


class ChatSessionExpired(ChatSessionMissing):
    """会话因 30 分钟无活动过期，已触发物理清理。"""


class ChatTurnExceeded(Exception):
    """会话达到最大轮次上限，必须新开会话。"""


def _answer_text(answer: Any) -> str:
    """从 resume 载荷里取口语原话（给「回填后修正」判断用）。"""
    if isinstance(answer, str):
        return answer.strip()
    if isinstance(answer, dict):
        return str(answer.get("text") or "").strip()
    return ""


def new_session_id() -> str:
    """会话 ID：`s-` 前缀便于日志里一眼认出，随机 12 位十六进制不可枚举。"""
    return "s-" + secrets.token_hex(6)


def _required_progress(state: Dict[str, Any]) -> tuple:
    """FR17 会话状态条：已收集 N / M 必填（只数 required 的 schema 字段）。"""
    total = 0
    collected = 0
    filled = state.get("filled") or {}
    for item in state.get("schema_fields") or []:
        if not isinstance(item, dict) or not item.get("required"):
            continue
        total += 1
        value = filled.get(item.get("prop"))
        if value is not None and value != "" and value != []:
            collected += 1
    return total, collected


class ChatRunner:
    def __init__(self, store: SessionStore) -> None:
        self.store = store
        self.settings = get_settings()
        self._graph: Any = None

    # ------------------------------------------------------------------ #
    @property
    def graph(self) -> Any:
        if self._graph is None:
            self._graph = build_graph(self.store.saver)
        return self._graph

    def reset_graph(self) -> None:
        """存储后端变了（测试/降级切换）时重建图，避免图里握着旧的 saver。"""
        self._graph = None

    @staticmethod
    def _config(session_id: str) -> Dict[str, Any]:
        return {"configurable": {"thread_id": session_id}}

    @staticmethod
    def _question_of(out: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        interrupts = out.get("__interrupt__") or ()
        if not interrupts:
            return None
        first = interrupts[0]
        value = getattr(first, "value", None)
        if value is None and isinstance(first, dict):
            value = first.get("value")
        return value if isinstance(value, dict) else None

    def _reply(
        self,
        session_id: str,
        out: Dict[str, Any],
        started: float,
        trace_id: Optional[str],
    ) -> ChatReply:
        # ainvoke 返回的是**落盘后的 state**（敏感值已加密），出参前统一解回明文
        out = open_state(dict(out))
        question = self._question_of(out)
        raw_result = out.get("result")
        fill_data = FillData(**raw_result) if isinstance(raw_result, dict) else None
        required_total, required_collected = _required_progress(out)
        reply = ChatReply(
            sessionId=session_id,
            turn=int(out.get("turn") or 0),
            status="need_input" if question else "done",
            stage=str(out.get("stage") or ""),
            question=question,
            fillData=fill_data,
            message=str(out.get("message") or ""),
            elapsedMs=int((time.perf_counter() - started) * 1000),
            traceId=trace_id,
            expiresAt=time.time() + self.settings.session_ttl_seconds,
            requiredTotal=required_total,
            requiredCollected=required_collected,
        )
        logger.info(
            "chat session=%s turn=%s status=%s stage=%s form=%s filled=%s missing=%s elapsed=%sms",
            session_id[:10],
            reply.turn,
            reply.status,
            reply.stage,
            (out.get("form_key") or "-"),
            len(fill_data.fields) if fill_data else 0,
            len(fill_data.missing) if fill_data else 0,
            reply.elapsedMs,
        )
        # 观测（M4）：一次请求一行。只记指标，不记用户输入与字段值。
        try:
            record_trace(
                trace_id=trace_id or "-",
                session_id=session_id,
                turn=reply.turn,
                user_key=str(out.get("user_key") or "-"),
                form_key=str(out.get("form_key") or "-"),
                engine=str(out.get("engine") or "-"),
                degraded=bool(out.get("degraded")),
                status=reply.status,
                total_ms=float(reply.elapsedMs),
                rejected_count=len(fill_data.rejected) if fill_data else 0,
                missing_count=len(fill_data.missing) if fill_data else 0,
            )
        except Exception:  # noqa: BLE001 - 观测永不影响会话
            logger.debug("trace 打点失败（已忽略）")
        return reply

    # ------------------------------------------------------------------ #
    # 起会话
    # ------------------------------------------------------------------ #
    async def start(
        self,
        req: ChatRequest,
        user_key: str = "",
        trace_id: str = "-",
        token: str = "",
        roles: tuple = (),
    ) -> ChatReply:
        started = time.perf_counter()
        session_id = (req.sessionId or "").strip() or new_session_id()
        if token or roles:
            BROKER.bind(session_id, token, roles, user_key or "")
        text = (req.text or "").strip()

        state: ChatState = empty_state()
        state.update(
            {
                # 首次输入直接进 checkpointer，所以这里就得上密文；
                # 节点入口会解开，业务代码照样拿到明文原话
                "text": seal_text(text),
                "original_text": seal_text(text),
                "form_key": req.resolved_form_key(),
                "schema_version": req.schemaVersion,
                "current_values": seal_dict_all(dict(req.currentValues or {})),
                "user_key": user_key or "",
                "trace_id": trace_id or "-",
                "turn": 0,
            }
        )
        out = await self.graph.ainvoke(state, self._config(session_id))
        await self.store.touch(
            session_id,
            user_key=user_key or "",
            form_key=out.get("form_key"),
            turn=int(out.get("turn") or 0),
        )
        return self._reply(session_id, out, started, trace_id)

    # ------------------------------------------------------------------ #
    # 续会话
    # ------------------------------------------------------------------ #
    async def resume(
        self,
        session_id: str,
        answer: Any,
        user_key: str = "",
        trace_id: str = "-",
        token: str = "",
        roles: tuple = (),
    ) -> ChatReply:
        started = time.perf_counter()
        raw_meta = await self.store.snapshot_meta(session_id)
        meta = await self._live_meta(session_id, user_key)
        if meta is None:
            if raw_meta is not None and self._is_expired(raw_meta):
                raise ChatSessionExpired(session_id)
            raise ChatSessionMissing(session_id)
        BROKER.bind(session_id, token, roles, str(meta.get("user_key") or user_key or ""))
        config = self._config(session_id)
        snapshot = await self.graph.aget_state(config)
        if not snapshot or not getattr(snapshot, "values", None):
            await self.store.delete(session_id)
            BROKER.drop(session_id)
            raise ChatSessionMissing(session_id)
        if not snapshot.interrupts:
            # v2 FR12：回填结论之后用户还能说「手机号改成 X」——这不算「会话已关闭」：
            # 只要是一句修正指令，就在原会话上走 revise 节点（只改目标字段），
            # 不是修正指令仍保持原来的 409 语义（test_chat_api 有断言）。
            text = _answer_text(answer)
            if looks_like_revision(text):
                if int(snapshot.values.get("turn") or meta.get("turn") or 0) >= self.settings.session_max_turns:
                    raise ChatTurnExceeded(session_id)
                out = await self.graph.ainvoke({"revision_text": seal_text(text)}, config)
                await self.store.touch(
                    session_id,
                    user_key=str(meta.get("user_key") or user_key or ""),
                    form_key=out.get("form_key"),
                    turn=int(out.get("turn") or 0),
                )
                return self._reply(session_id, out, started, trace_id)
            raise ChatSessionClosed(session_id)

        # resume 载荷会被 LangGraph 原样写进 checkpoint_writes（框架行为），
        # 所以交给图之前先加密；节点侧由 _parse_answer 统一解开。
        out = await self.graph.ainvoke(Command(resume=seal_maybe(answer)), config)
        await self.store.touch(
            session_id,
            user_key=str(meta.get("user_key") or user_key or ""),
            form_key=out.get("form_key"),
            turn=int(out.get("turn") or 0),
        )
        return self._reply(session_id, out, started, trace_id)

    # ------------------------------------------------------------------ #
    # 快照 / 结束
    # ------------------------------------------------------------------ #
    def _owner_matches(self, meta: Dict[str, Any], user_key: str) -> bool:
        owner = str(meta.get("user_key") or "")
        return not owner or (bool(user_key) and owner == user_key)

    def _is_expired(self, meta: Dict[str, Any]) -> bool:
        try:
            updated_at = float(meta.get("updated_at") or 0)
        except (TypeError, ValueError):
            return False
        return bool(updated_at) and (time.time() - updated_at > self.settings.session_ttl_seconds)

    async def _live_meta(self, session_id: str, user_key: str = "") -> Optional[Dict[str, Any]]:
        """同步 TTL 与归属校验：过期立即物理删除；非属主视同不存在（防枚举）。"""
        meta = await self.store.snapshot_meta(session_id)
        if meta is None:
            return None
        if self._is_expired(meta):
            await self.store.delete(session_id)
            BROKER.drop(session_id)
            return None
        if not self._owner_matches(meta, user_key):
            return None
        return meta

    async def snapshot(self, session_id: str, user_key: str = "") -> Optional[Dict[str, Any]]:
        """刷新页面用：会话还在不在 + 当前阶段 + 待答问题 + 已确定的回填数据。"""
        raw_meta = await self.store.snapshot_meta(session_id)
        meta = await self._live_meta(session_id, user_key)
        if meta is None:
            self._last_expired = bool(raw_meta is not None and self._is_expired(raw_meta))
            return None
        self._last_expired = False
        snapshot = await self.graph.aget_state(self._config(session_id))
        values: Dict[str, Any] = open_state(dict(getattr(snapshot, "values", {}) or {}))
        question: Optional[Dict[str, Any]] = None
        for item in getattr(snapshot, "interrupts", ()) or ():
            value = getattr(item, "value", None)
            if isinstance(value, dict):
                question = value
                break
        required_total, required_collected = _required_progress(values)
        try:
            expires_at = float(meta.get("updated_at")) + self.settings.session_ttl_seconds
        except (TypeError, ValueError):
            expires_at = None
        return {
            "sessionId": session_id,
            "turn": int(values.get("turn") or meta.get("turn") or 0),
            "stage": values.get("stage") or "",
            "status": "need_input" if question else "done",
            "formKey": values.get("form_key"),
            "formTitle": values.get("form_title"),
            "question": question,
            "fillData": values.get("result"),
            "message": values.get("message") or "",
            "updatedAt": meta.get("updated_at"),
            "expiresAt": expires_at,
            "requiredTotal": required_total,
            "requiredCollected": required_collected,
        }

    async def end(self, session_id: str, user_key: str = "") -> bool:
        meta = await self.store.snapshot_meta(session_id)
        if meta is not None and not self._owner_matches(meta, user_key):
            return False
        existed = meta is not None and not self._is_expired(meta)
        await self.store.delete(session_id)
        BROKER.drop(session_id)
        return existed
