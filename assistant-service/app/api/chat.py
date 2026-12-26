"""多轮会话接口（M1）。

与一次性 `/fill` 的关系：
- `/fill` 保持原样（无状态、前端切页即用），M1 不动它，保证回归面最小；
- `/chat` 是「状态图版」：会追问、会续话，最终把同样的 FillData 交回前端。
两条路径回填结论由同一个 `judge_fields` 产出，所以不会出现「聊天填得和一次性不一样」。

红线段（贯穿全部接口）：任何异常都收敛成一句人话，绝不把业务表单提交掉。
"""

import logging
from typing import Any, Dict

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Path, Request

from ..graph.runner import ChatRunner, ChatSessionClosed, ChatSessionExpired, ChatSessionMissing, ChatTurnExceeded
from ..services import user_context
from ..graph.store import get_store
from ..models import ChatReply, ChatRequest, ChatResumeRequest
from ..security import require_internal_key
from ..settings import get_settings

logger = logging.getLogger("assistant.api.chat")

router = APIRouter(prefix="/api/v1/assistant", tags=["assistant-chat"])

# 会话 ID 的形态校验：只允许我们生成的 `s-<hex>`，避免把任意字符串当 thread_id 塞进 checkpointer
SESSION_ID_PATTERN = r"^s-[0-9a-f]{6,32}$"

_runner: ChatRunner | None = None


def get_runner() -> ChatRunner:
    """进程内单例。存储未就绪（Postgres 与 sqlite 都失败）时返回 503，而不是 500。"""
    global _runner
    store = get_store()
    if not store.ready:
        raise HTTPException(status_code=503, detail="会话存储未就绪，请稍后重试或改用一次性识别")
    if _runner is None:
        _runner = ChatRunner(store)
    return _runner


def reset_runner() -> None:
    """测试用：清掉 runner 单例（图里握着旧 saver 时必须清）。"""
    global _runner
    _runner = None


def _ensure_enabled() -> None:
    if not get_settings().chat_enabled:
        raise HTTPException(status_code=503, detail="多轮会话已关闭，请使用一次性识别")


@router.post("/chat", response_model=ChatReply, dependencies=[Depends(require_internal_key)])
async def chat(
    payload: ChatRequest = Body(...),
    runner: ChatRunner = Depends(get_runner),
    x_user: str = Header(default="", alias="X-User"),
    x_trace_id: str = Header(default="-", alias="X-Trace-Id"),
    x_traceparent: str = Header(default="", alias="traceparent"),
    x_user_token: str = Header(default="", alias="X-User-Token"),
    x_user_roles: str = Header(default="", alias="X-User-Roles"),
) -> ChatReply:
    _ensure_enabled()
    settings = get_settings()
    text = (payload.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="请输入要识别的文字")
    if len(text) > settings.max_text:
        raise HTTPException(
            status_code=400, detail="输入内容过长（最多 %d 字），请精简后重试" % settings.max_text
        )
    roles = user_context.parse_roles(x_user_roles)
    with user_context.request_context(x_user_token, x_user, roles, x_trace_id, traceparent=x_traceparent):
        return await runner.start(
            payload, user_key=x_user or "", trace_id=x_trace_id or "-",
            token=x_user_token, roles=roles,
        )


@router.post(
    "/chat/{session_id}/resume",
    response_model=ChatReply,
    dependencies=[Depends(require_internal_key)],
)
async def resume(
    session_id: str = Path(..., pattern=SESSION_ID_PATTERN),
    payload: ChatResumeRequest = Body(...),
    runner: ChatRunner = Depends(get_runner),
    x_user: str = Header(default="", alias="X-User"),
    x_trace_id: str = Header(default="-", alias="X-Trace-Id"),
    x_traceparent: str = Header(default="", alias="traceparent"),
    x_user_token: str = Header(default="", alias="X-User-Token"),
    x_user_roles: str = Header(default="", alias="X-User-Roles"),
) -> ChatReply:
    _ensure_enabled()
    roles = user_context.parse_roles(x_user_roles)
    try:
        with user_context.request_context(x_user_token, x_user, roles, x_trace_id, session_id, traceparent=x_traceparent):
            return await runner.resume(
                session_id,
                payload.answer,
                user_key=x_user or "",
                trace_id=x_trace_id or "-",
                token=x_user_token,
                roles=roles,
            )
    except ChatTurnExceeded:
        raise HTTPException(status_code=409, detail="会话过长，请新开会话")
    except ChatSessionExpired:
        raise HTTPException(status_code=404, detail="会话已过期，已开启新会话，请重新描述")
    except ChatSessionMissing:
        raise HTTPException(status_code=404, detail="会话不存在或已超时，请重新发起")
    except ChatSessionClosed:
        raise HTTPException(status_code=409, detail="该会话已给出结论，没有待回答的问题")


@router.get(
    "/chat/{session_id}", dependencies=[Depends(require_internal_key)]
)
async def chat_snapshot(
    session_id: str = Path(..., pattern=SESSION_ID_PATTERN),
    runner: ChatRunner = Depends(get_runner),
    x_user: str = Header(default="", alias="X-User"),
    x_user_token: str = Header(default="", alias="X-User-Token"),
    x_user_roles: str = Header(default="", alias="X-User-Roles"),
) -> Dict[str, Any]:
    with user_context.request_context(x_user_token, x_user, user_context.parse_roles(x_user_roles), "-", session_id):
        data = await runner.snapshot(session_id, user_key=x_user or "")
    if data is None:
        if getattr(runner, "_last_expired", False):
            raise HTTPException(status_code=404, detail="会话已过期，已开启新会话，请重新描述")
        raise HTTPException(status_code=404, detail="会话不存在")
    return {"code": 200, "msg": "success", "data": data}


@router.delete(
    "/chat/{session_id}", dependencies=[Depends(require_internal_key)]
)
async def chat_end(
    session_id: str = Path(..., pattern=SESSION_ID_PATTERN),
    runner: ChatRunner = Depends(get_runner),
    x_user: str = Header(default="", alias="X-User"),
) -> Dict[str, Any]:
    existed = await runner.end(session_id, user_key=x_user or "")
    return {"code": 200, "msg": "success", "data": {"sessionId": session_id, "closed": existed}}


__all__ = ["router", "get_runner", "reset_runner", "ChatRequest"]
