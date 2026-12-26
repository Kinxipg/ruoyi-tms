"""阶段二 Agent 工具循环 HTTP 入口（内部密钥鉴权 + 用户 token/角色透传）。"""

from __future__ import annotations

import asyncio
import selectors
import sys
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, Header

from ..agent.loop import run_tool_loop
from ..security import require_internal_key
from ..services import tool_grants, user_context
from ..services import untrusted

router = APIRouter(
    prefix="/api/v1/assistant/agent",
    tags=["agent"],
    dependencies=[Depends(require_internal_key)],
)


@router.get("/tools")
def list_agent_tools(
    formKey: Optional[str] = None,
    x_user_roles: str = Header(default="", alias="X-User-Roles"),
) -> Dict[str, Any]:
    roles = user_context.parse_roles(x_user_roles)
    return {"code": 200, "data": {"tools": tool_grants.effective_tools(form_key=formKey, role_keys=roles)}}


@router.post("/invoke")
async def invoke_agent(
    payload: Dict[str, Any] = Body(default={}),
    x_user: str = Header(default="-", alias="X-User"),
    x_trace_id: str = Header(default="-", alias="X-Trace-Id"),
    x_user_token: str = Header(default="", alias="X-User-Token"),
    x_user_roles: str = Header(default="", alias="X-User-Roles"),
) -> Dict[str, Any]:
    text = str((payload or {}).get("text") or (payload or {}).get("message") or "").strip()
    form_key = (payload or {}).get("formKey") or (payload or {}).get("form_key")
    roles = user_context.parse_roles(x_user_roles)
    if not roles and (payload or {}).get("roleKey"):
        roles = [str(payload["roleKey"])]
    # 请求级角色允许用于显式白名单拦截测试，但仍受 DB/静态 tool_grants 与写语义双重硬限制

    def _work() -> Dict[str, Any]:
        with user_context.request_context(x_user_token, x_user, roles, x_trace_id):
            return run_tool_loop(
                text=text or "请查看当前表单结构并给出填报建议",
                form_key=form_key,
                role_keys=roles,
                user_key=x_user,
                session_id=str((payload or {}).get("sessionId") or "-"),
                trace_id=x_trace_id or "-",
                max_tool_calls=int((payload or {}).get("maxToolCalls") or 30),
                timeout_seconds=float((payload or {}).get("timeoutSeconds") or 25),
            )

    data = await asyncio.to_thread(_work)
    return {"code": 200, "msg": "success", "data": data}


__all__ = ["router"]
