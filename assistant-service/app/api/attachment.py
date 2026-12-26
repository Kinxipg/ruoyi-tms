"""附件回填接口（v2 FR14 的「URL 回填」半边）。

职责边界：
- 通用上传通道（/common/upload）负责把照片落到站内存储并返回 URL；
- 这里只做「URL → schema 附件字段」的落位与校验，**不生成文件、不存图**；
- 照片文本识别仍走 `/ocr`，两边都经过同一套 validators，失败只降级不阻断。

为什么单独一个接口：VLM/OCR 不可用时，前端仍要能把刚上传的照片地址回填到
「身份证照片/驾驶证照片」格子里；把附件回填绑在 OCR 成功路径上会违背 FR14 的降级要求。
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from ..models import FillData
from ..security import require_internal_key
from ..services.fill_service import resolve_form
from ..services.validators import validate_field

logger = logging.getLogger("assistant.api.attachment")

router = APIRouter(
    prefix="/api/v1/assistant",
    tags=["attachment"],
    dependencies=[Depends(require_internal_key)],
)


class AttachmentRequest(BaseModel):
    formKey: str = Field(..., description="目标表单 key")
    url: str = Field(..., description="通用上传通道返回的站内地址")
    field: Optional[str] = Field(default=None, description="附件字段 prop；不传取第一个可填附件字段")


@router.post("/attachment", response_model=FillData)
def attachment(
    payload: AttachmentRequest,
    x_user: str = Header(default="", alias="X-User"),
) -> FillData:
    """把已上传文件的 URL 回填到表单的附件字段（只回填，不提交表单）。"""
    schema, _ = resolve_form(text="", form_key=payload.formKey, user_key=x_user or None)
    if schema is None:
        raise HTTPException(status_code=404, detail="表单不存在：%s" % payload.formKey)

    # 附件字段在 schema 里通常 fillable=false（LLM 不能凭空生成文件），
    # 但「用户上传后回填 URL」是允许的，所以这里不看 fillable，只看类型。
    target = None
    for item in schema.attachment_fields():
        if payload.field:
            if item.prop == payload.field:
                target = item
                break
        elif target is None:
            target = item
    if target is None:
        raise HTTPException(status_code=400, detail="该表单没有可回填的附件字段")

    ok, value, reason = validate_field(target.as_dict(), payload.url)
    if not ok:
        raise HTTPException(status_code=400, detail=reason or "附件地址不合法")

    logger.info(
        "attachment form=%s field=%s user=%s",
        schema.form_key,
        target.prop,
        x_user or "-",
    )
    return FillData(
        formKey=schema.form_key,
        formTitle=schema.title,
        routePath=schema.route_path,
        schemaVersion=schema.version,
        schemaStatus=schema.status or None,
        schemaSource=schema.source,
        fields={target.prop: value},
        labels={target.prop: target.label},
        engine="attachment",
        message="已回填附件：%s" % target.label,
    )


__all__ = ["router", "AttachmentRequest"]
