"""OCR 外部 MCP 工具服务（Roadmap P2 挂载的首个外部工具）。

安全约束：
- 仅做只读识别，绝不提交业务表单、不写业务库；
- 按角色白名单拦截：viewer / mcp_readonly / 未知角色 100% 拒绝调用；
- 支持 Base64 图片与字段范围（attachment field），内部走统一 ocr_service（同一套 validators）。
"""

from __future__ import annotations

import base64
import binascii
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parent.parent
SERVICE = ROOT / "assistant-service"
for _p in (str(ROOT), str(SERVICE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from mcp.server.fastmcp import FastMCP  # noqa: E402

from form_fill_mcp.policy import ToolDenied, _env_role  # noqa: E402

OCR_ALLOWED_ROLES = ("assistant", "tmsdispatcher", "admin")

mcp = FastMCP("tms-ocr-mcp", instructions="TMS 证件/单据 OCR 只读识别工具（永不提交表单）")


def call_ocr_tool(
    image_base64: str,
    form_key: str = "driver",
    field: Optional[str] = None,
    role: Optional[str] = None,
) -> Dict[str, Any]:
    effective_role = (role or _env_role() or "").strip().lower()
    if effective_role not in OCR_ALLOWED_ROLES:
        raise ToolDenied("当前角色无权调用 OCR 工具（需要已授权的助手/调度角色）")
    if not image_base64 or len(image_base64) > 12 * 1024 * 1024:
        raise ValueError("图片 Base64 为空或过大")
    try:
        image_bytes = base64.b64decode(image_base64, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("图片 Base64 非法") from exc

    from app.services.ocr_service import process as ocr_process

    result = ocr_process(image_bytes, form_key, user_key="mcp-ocr", trace_id="mcp-ocr", attachment_field=field)
    data = result.data.model_dump()
    # 敏感字段值对外部 MCP 调用方默认脱敏展示（与 MCP 策略一致）；内部业务侧车已具备校验值
    return {
        "formKey": form_key,
        "engine": result.data.engine,
        "fields": data.get("fields") or {},
        "labels": data.get("labels") or {},
        "needsConfirm": result.needs_confirm,
        "rejected": [i.model_dump() for i in result.data.rejected],
        "message": "识别建议已生成，需人工确认后使用；本工具不会提交表单",
    }


@mcp.tool(description="对证件/单据图片做 OCR 识别并返回经格式校验的字段候选（只读，不提交表单）")
def ocr_extract(image_base64: str, form_key: str = "driver", field: Optional[str] = None) -> Dict[str, Any]:
    return call_ocr_tool(image_base64, form_key=form_key, field=field)


if __name__ == "__main__":
    mcp.run()
