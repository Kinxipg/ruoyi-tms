"""TMS 表单填报助手的 MCP 工具层（M2）。

为什么不把能力写成"我们 Agent 内部函数"：工具化之后，同一套能力能被三方消费——
我们的 LangGraph Agent、Claude Desktop、Cursor，调的是**同一份实现**，不是三份复制品。
`server.py` 只做三件事：参数规整 → 调 `assistant-service/app/services` 里的纯函数 → 用
pydantic 模型返回（dict 返回时 MCP 客户端的 `structuredContent` 是 null，等于白给）。

四个工具全是**只读**：get_form_schema / extract_fields / validate_fields / suggest_fill。
本版没有任何写类工具 —— "永不自动提交"不是靠自觉，是工具表里根本没有那个工具。

启动（stdio，Claude Desktop / Cursor 用这个）：
    python form_fill_mcp/server.py

启动（streamable-http，供需要 HTTP 的宿主；本仓库侧车走进程内调用，不需要它）：
    python form_fill_mcp/server.py --http --port 8765
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
SERVICE = ROOT / "assistant-service"
for path in (str(ROOT), str(SERVICE)):
    if path not in sys.path:
        sys.path.insert(0, path)

from pydantic import BaseModel, Field  # noqa: E402

try:
    from . import policy as _policy_mod
except ImportError:
    import policy as _policy_mod
ROLE_VAR = _policy_mod.ROLE_VAR

from app.services.fill_service import (  # noqa: E402
    _field_contract,
    extract_candidates,
    judge_fields,
    summarize,
)
from app.services.registry import get_registry  # noqa: E402
from app.services.validators import mask_value, validate_field  # noqa: E402

try:  # 以包方式导入（tests）与直接跑脚本（python form_fill_mcp/server.py）都要能用
    from .policy import ToolDenied, check_text, check_tool  # noqa: E402
except ImportError:  # pragma: no cover
    from policy import ToolDenied, check_text, check_tool  # noqa: E402

try:  # MCP SDK 版本差异兜底：老版本没有 FastMCP 时给出明确提示，而不是 ImportError 栈
    from mcp.server.fastmcp import FastMCP
except Exception as exc:  # pragma: no cover
    raise SystemExit("需要 mcp SDK（pip install mcp>=1.2）：%s" % exc)

SERVER_NAME = "tms-form-fill"
mcp = FastMCP(SERVER_NAME)


# --------------------------------------------------------------------------- #
# 出参模型（决定客户端能不能拿到 structuredContent）
# --------------------------------------------------------------------------- #
class FieldDefOut(BaseModel):
    prop: str
    label: str
    type: str
    required: bool = False
    fillable: bool = True
    sensitive: bool = False
    max_len: Optional[int] = None
    options: List[str] = Field(default_factory=list)
    hint: str = ""


class FormSchemaOut(BaseModel):
    form_key: str
    title: str
    route_path: str
    version: str = ""
    source: str = ""
    fields: List[FieldDefOut] = Field(default_factory=list)


class CandidateOut(BaseModel):
    value: Any = None
    confidence: float = 1.0
    candidates: List[str] = Field(default_factory=list)


class ExtractionOut(BaseModel):
    form_key: str
    engine: str
    degraded: bool = False
    degrade_reason: Optional[str] = None
    candidates: Dict[str, CandidateOut] = Field(default_factory=dict)


class IssueOut(BaseModel):
    prop: str
    label: str = ""
    reason: str = ""


class ValidationOut(BaseModel):
    form_key: str
    ok: bool
    normalized: Dict[str, Any] = Field(default_factory=dict)
    issues: List[IssueOut] = Field(default_factory=list)


class SuggestionOut(BaseModel):
    form_key: str
    suggested: Dict[str, Any] = Field(default_factory=dict)
    skipped: List[IssueOut] = Field(default_factory=list)
    rejected: List[IssueOut] = Field(default_factory=list)
    needs_confirm: List[IssueOut] = Field(default_factory=list)
    missing: List[IssueOut] = Field(default_factory=list)
    summary: str = ""
    # 永远为 True：这是"给建议"，不是"写数据"。写进返回体，客户端也能一眼看到。
    submit_required: bool = True


# --------------------------------------------------------------------------- #
# 内部工具
# --------------------------------------------------------------------------- #
def _schema_or_raise(form_key: str):
    schema = get_registry().get(form_key)
    if schema is None:
        raise ToolDenied("表单不存在或未发布：%s" % form_key)
    return schema


def _issues(items) -> List[IssueOut]:
    return [IssueOut(prop=item.field, label=item.label, reason=item.reason) for item in items or []]


def _plain(values: Dict[str, Any], schema) -> Dict[str, Any]:
    """出参前把敏感字段打码：MCP 客户端拿到的建议值不该带着完整身份证号四处流转。"""
    out: Dict[str, Any] = {}
    for prop, value in (values or {}).items():
        field_def = schema.field_map().get(prop)
        out[prop] = mask_value(prop, value) if field_def is not None and field_def.sensitive else value
    return out


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
@mcp.tool()
def get_form_schema(form_key: str) -> FormSchemaOut:
    """读取表单字段契约（字段名、中文标签、类型、是否必填、是否可回填、选项）。"""
    check_tool("get_form_schema", form_key=form_key)
    schema = _schema_or_raise(form_key)
    return FormSchemaOut(
        form_key=schema.form_key,
        title=schema.title,
        route_path=schema.route_path,
        version=str(schema.version or ""),
        source=str(schema.source or ""),
        fields=[
            FieldDefOut(
                prop=f.prop,
                label=f.label,
                type=f.type,
                required=bool(f.required),
                fillable=bool(f.fillable),
                sensitive=bool(f.sensitive),
                max_len=f.max_len,
                options=list(f.enum or []),
                hint=f.hint or "",
            )
            for f in schema.fields
        ],
    )


@mcp.tool()
def extract_fields(form_key: str, text: str, current_values: Optional[Dict[str, Any]] = None) -> ExtractionOut:
    """从一段自然语言里抽字段候选（只读：不落库、不记原文）。"""
    check_tool("extract_fields", form_key=form_key)
    check_text(text)
    schema = _schema_or_raise(form_key)
    raw, engine, degraded, degrade_reason = extract_candidates(text, schema)
    candidates: Dict[str, CandidateOut] = {}
    for prop, item in (raw or {}).items():
        field_def = schema.field_map().get(prop)
        value = item.value
        alternatives = list(getattr(item, "candidates", []) or [])
        if field_def is not None and field_def.sensitive:
            # 打码要连 candidates 一起打：只打 value、候选里留着完整身份证，
            # 等于没打（会话加密那轮就是被这句话坑过一次）
            value = mask_value(prop, value)
            alternatives = [mask_value(prop, it) for it in alternatives]
        candidates[prop] = CandidateOut(
            value=value,
            confidence=float(getattr(item, "confidence", 1.0) or 1.0),
            candidates=alternatives,
        )
    return ExtractionOut(
        form_key=schema.form_key,
        engine=engine,
        degraded=degraded,
        degrade_reason=degrade_reason,
        candidates=candidates,
    )


@mcp.tool()
def validate_fields(form_key: str, fields: Dict[str, Any]) -> ValidationOut:
    """纯函数校验：逐字段跑代码校验并归一化，不信任任何"看起来对"的值。"""
    check_tool("validate_fields", form_key=form_key)
    schema = _schema_or_raise(form_key)
    field_map = schema.field_map()
    normalized: Dict[str, Any] = {}
    issues: List[IssueOut] = []
    for prop, value in (fields or {}).items():
        field_def = field_map.get(prop)
        if field_def is None:
            issues.append(IssueOut(prop=prop, reason="表单里不存在该字段"))
            continue
        ok, normalized_value, reason = validate_field(_field_contract(field_def), value)
        if ok:
            normalized[prop] = normalized_value
        else:
            issues.append(IssueOut(prop=prop, label=field_def.label, reason=reason))
    return ValidationOut(
        form_key=schema.form_key, ok=not issues, normalized=normalized, issues=issues
    )


@mcp.tool()
def suggest_fill(
    form_key: str, text: str, current_values: Optional[Dict[str, Any]] = None
) -> SuggestionOut:
    """给回填建议（只填空白、绝不覆盖已有值、绝不提交）。"""
    check_tool("suggest_fill", form_key=form_key)
    check_text(text)
    schema = _schema_or_raise(form_key)
    raw, engine, degraded, degrade_reason = extract_candidates(text, schema)
    (
        filled,
        _confidence,
        skipped,
        rejected,
        low_confidence,
        ambiguous,
        missing,
    ) = judge_fields(schema, raw, current_values or {}, {})
    summary = summarize(filled, skipped, rejected, low_confidence, ambiguous, missing, degrade_reason)
    needs_confirm = _issues(low_confidence) + [
        IssueOut(prop=item.field, label=item.label, reason="存在多候选：" + "、".join(item.options))
        for item in ambiguous or []
    ]
    return SuggestionOut(
        form_key=schema.form_key,
        suggested=_plain(filled, schema),
        skipped=_issues(skipped),
        rejected=_issues(rejected),
        needs_confirm=needs_confirm,
        missing=_issues(missing),
        summary=summary,
    )


class McpAuthMiddleware:
    """纯 ASGI 中间件：HTTP 传输强制独立 Bearer API Key（与 X-Assistant-Key 分开），并绑定角色上下文。"""

    def __init__(self, app, api_key: str = "", default_role: str = "mcp_readonly"):
        self.app = app
        self.api_key = (api_key or "").strip()
        self.default_role = default_role

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        auth = headers.get("authorization", "")
        token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        import hmac
        if not self.api_key or not hmac.compare_digest(token, self.api_key):
            body = b'{"jsonrpc":"2.0","error":{"code":-32001,"message":"MCP API key required or invalid"},"id":null}'
            await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")]})
            await send({"type": "http.response.body", "body": body})
            return
        role = headers.get("x-mcp-role", "").strip().lower() or self.default_role
        # 外部客户端不得自报特权角色提升权限：只有 viewer/mcp_readonly/assistant 生效
        if role not in ("viewer", "mcp_readonly", "assistant"):
            role = self.default_role
        tok_role = ROLE_VAR.set(role)
        try:
            await self.app(scope, receive, send)
        finally:
            ROLE_VAR.reset(tok_role)


def run_http_with_api_key(host: str, port: int, api_key: str, default_role: str = "mcp_readonly") -> None:
    """以 streamable-http 启动 FastMCP，并在最外层套上 Bearer API Key 鉴权。"""
    import uvicorn

    mcp.settings.host = host
    mcp.settings.port = port
    inner_app = mcp.streamable_http_app()
    app = McpAuthMiddleware(inner_app, api_key=api_key, default_role=default_role)
    uvicorn.run(app, host=host, port=port, log_level="warning")


def main() -> int:
    parser = argparse.ArgumentParser(description="TMS 表单填报 MCP Server")
    parser.add_argument("--http", action="store_true", help="改用 streamable-http 传输")
    parser.add_argument("--port", type=int, default=int(os.getenv("ASSISTANT_MCP_PORT", "8765")))
    parser.add_argument("--host", default=os.getenv("ASSISTANT_MCP_HOST", "127.0.0.1"))
    parser.add_argument("--api-key", default=os.getenv("ASSISTANT_MCP_API_KEY", ""), help="HTTP 独立 Bearer API Key（不入库、不明文写仓库）")
    args = parser.parse_args()

    if args.http:
        default_role = (os.getenv("ASSISTANT_MCP_HTTP_ROLE") or "mcp_readonly").strip().lower()
        run_http_with_api_key(args.host, args.port, args.api_key, default_role=default_role)
    else:
        mcp.run()  # 默认 stdio
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
