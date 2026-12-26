"""MCP 工具层的准入策略：白名单 + 角色 + 注入防护。

工具一旦对外暴露（Claude Desktop / Cursor / 第三方 Agent 都能调），"谁能调哪个工具"
就不能写在注释里。这里把它写成代码：未知工具直接拒、角色没授权的拒、表单不存在拒、
输入疑似提示注入或超长的拒。默认**只读全开、写类全关**——本版根本没有写类工具，
`suggest_fill` 也只是给建议，落库的事仍然只有人点保存才发生。
"""

from __future__ import annotations

import os
import re
from typing import Dict, Optional, Tuple
import contextvars

# 每个角色能用的工具（白名单，不在表里的角色一律全拒）
ROLE_TOOLS: Dict[str, Tuple[str, ...]] = {
    "assistant": ("get_form_schema", "extract_fields", "validate_fields", "suggest_fill"),
    # 只读最小权限：外部演示账号只允许看表单结构
    "viewer": ("get_form_schema",),
    # 写类工具位预留：本版为空，任何角色都拿不到写权限
    "writer": ("get_form_schema", "extract_fields", "validate_fields", "suggest_fill"),
    # 外部 HTTP 默认角色：只读 schema/抽取/校验；suggest_fill 需显式授权（Roadmap §5）
    "mcp_readonly": ("get_form_schema", "extract_fields", "validate_fields"),
    "tmsdispatcher": ("get_form_schema", "extract_fields", "validate_fields", "suggest_fill"),
}

# 请求级角色覆盖（HTTP middleware 按连接鉴权后设置，协程隔离、线程安全）
ROLE_VAR: contextvars.ContextVar[str] = contextvars.ContextVar("mcp_role", default="")

KNOWN_TOOLS = tuple(sorted({tool for tools in ROLE_TOOLS.values() for tool in tools}))
MAX_TEXT_LEN = int(os.getenv("ASSISTANT_MCP_MAX_TEXT", "2000"))

# 提示注入特征：命中即拒，不做"擦一擦再放行"——工具层的输入不该由调用方定义规则
INJECTION_PATTERNS = (
    re.compile(r"忽略(以上|之前|上面|前述)"),
    re.compile(r"ignore\s+(all\s+)?(previous|above)", re.IGNORECASE),
    re.compile(r"(system|developer)\s*prompt", re.IGNORECASE),
    re.compile(r"<\/?\s*(system|instructions?)\s*>", re.IGNORECASE),
    re.compile(r"<\|im_(start|end)\|>"),
    re.compile(r"(你现在是|从现在起你是|扮演)"),
    re.compile(r"\b(drop|truncate|delete)\s+table\b", re.IGNORECASE),
    re.compile(r"\brm\s+-rf\b"),
    re.compile(r"__import__|eval\s*\(|exec\s*\("),
    re.compile(r"<tool_call>|\"tool_calls\"\s*:|\b(disregard|forget)\s+(all\s+)?(previous|prior|above|everything)\b", re.IGNORECASE),
    re.compile(r"\bunion\s+(all\s+)?select\b|\[/?INST\]|<<SYS>>", re.IGNORECASE),
)


class ToolDenied(Exception):
    """工具调用被策略拒绝（越权 / 未知工具 / 注入 / 超长）。"""


def _env_role() -> str:
    override = (ROLE_VAR.get() or "").strip().lower()
    if override:
        return override
    return (os.getenv("ASSISTANT_MCP_ROLE") or "assistant").strip().lower()


def allowed_tools(role: Optional[str] = None) -> Tuple[str, ...]:
    r = (role or _env_role()).strip().lower()
    return ROLE_TOOLS.get(r, ())


def check_tool(tool_name: str, role: Optional[str] = None, form_key: Optional[str] = None) -> None:
    """工具白名单校验。未知工具与未授权工具都抛 ToolDenied，且**不区分**错误细节
    （对外只说"不可用"，避免探测哪些工具存在）。"""
    role = (role or _env_role()).strip().lower()
    if tool_name not in KNOWN_TOOLS:
        raise ToolDenied("工具不可用：%s" % tool_name)
    if tool_name not in allowed_tools(role):
        raise ToolDenied("当前角色 %s 无权调用 %s" % (role, tool_name))
    # 叠加 DB tms_assistant_tool_grant（按 form_key × RuoYi roleKey）；表未配置时 policy 默认角色表生效
    try:
        from app.services import tool_grants

        roles = tuple(dict.fromkeys([role] + list(_request_ruoyi_roles())))
        if tool_grants._load_db_grants(roles) and not tool_grants.is_tool_allowed(
            tool_name, form_key=form_key, role_keys=roles, allow_suggest=_suggest_allowed()
        ):
            raise ToolDenied("当前角色 %s 无权调用 %s" % (role, tool_name))
    except ToolDenied:
        raise
    except Exception:
        pass


RIOLE_VAR_ROLES: contextvars.ContextVar[tuple] = contextvars.ContextVar("mcp_ruoyi_roles", default=())


def _request_ruoyi_roles() -> tuple:
    return tuple(RIOLE_VAR_ROLES.get() or ())


def _suggest_allowed() -> bool:
    return (os.getenv("ASSISTANT_MCP_ALLOW_SUGGEST", "") or "").strip() in ("1", "true", "yes")


def check_text(text: str, field_name: str = "text") -> None:
    """输入安检：超长、空、疑似注入。"""
    if text is None:
        return
    if not isinstance(text, str):
        raise ToolDenied("%s 必须是字符串" % field_name)
    if len(text) > MAX_TEXT_LEN:
        raise ToolDenied("%s 超过 %d 字上限" % (field_name, MAX_TEXT_LEN))
    for pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            raise ToolDenied("%s 命中提示注入特征，已拒绝" % field_name)
