"""OCR 拍照识别接口（M5）。

一条原则：**这里不产生任何新的校验逻辑**。
图像只是"另一种拿到候选值的方式"，拿到的候选照样进 `fill_service.assemble_data`
走同一套 validators，出参结构与 `/fill`、`/chat` 的 `fillData` 完全一致，
前端 `applyResult()` 一行都不用改就能复用。

失败语义（都在这里收敛，不让异常冒到全局）：
- 未授权 → 403（`require_internal_key`，与其它内部接口一致）
- 不是图片 / 太大 / 空白图 → 400，提示人重拍
- OCR 引擎没装或推理失败 → 503 + `degraded=true`，前端转"手工录入"
  程序不会因为没装 OCR 依赖就启动不了（引擎是懒加载的）。
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Optional, Dict

from fastapi import APIRouter, Depends, File, Header, Query, UploadFile
from fastapi.responses import JSONResponse

from ..observability import record_tool
from ..security import require_internal_key
from ..services import ocr_service, user_context

logger = logging.getLogger("assistant.ocr.api")

router = APIRouter(
    prefix="/api/v1/assistant",
    tags=["ocr"],
    dependencies=[Depends(require_internal_key)],
)

ALLOWED_TYPES = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}

_SESSION_UPLOADS: Dict[str, int] = {}
_SESSION_UPLOADS_LOCK = threading.Lock()


def reset_session_uploads() -> None:
    """测试用：清空会话级上传计数。"""
    with _SESSION_UPLOADS_LOCK:
        _SESSION_UPLOADS.clear()


def _read_limited(upload: UploadFile, limit_mb: int) -> bytes:
    """分块读并在超限时立刻中断——不把 100MB 的文件全读进内存再判断。"""
    limit = limit_mb * 1024 * 1024
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = upload.file.read(256 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise ocr_service.OcrInputError("图片过大（最多 %d MB）" % limit_mb)
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/ocr")
async def ocr_image(
    file: UploadFile = File(..., description="证件照片（jpg/png/webp，≤5MB）"),
    formKey: str = Query(default="driver", description="目标表单：driver / vehicle / order"),
    sessionId: str = Query(default="", description="会话 ID（用于每会话 ≤10 张的限额）"),
    model: str = Query(default="", description="可选：当前会话使用的模型"),
    x_user: str = Header(default="-", alias="X-User"),
    x_trace_id: str = Header(default="-", alias="X-Trace-Id"),
    x_traceparent: str = Header(default="", alias="traceparent"),
    x_user_token: str = Header(default="", alias="X-User-Token"),
    x_user_roles: str = Header(default="", alias="X-User-Roles"),
    field: Optional[str] = None,
) -> Any:
    """拍照 → 字段候选 → 代码校验 → 返回 fillData + 需人工核对的字段。"""
    from ..settings import get_settings

    settings = get_settings()
    try:
        ocr_service.purge_expired()
    except Exception:  # noqa: BLE001 - 清理失败不影响本次上传
        logger.debug("OCR 过期副本清理失败（已忽略）")
    content_type = (file.content_type or "").lower()
    if content_type not in ALLOWED_TYPES:
        return JSONResponse(
            status_code=400,
            content={"code": 400, "msg": "只支持 jpg / png / webp 图片（当前：%s）" % (content_type or "未知"), "data": None},
        )
    sid = (sessionId or "").strip()
    if sid:
        with _SESSION_UPLOADS_LOCK:
            used = int(_SESSION_UPLOADS.get(sid, 0))
        if used >= int(settings.ocr_max_per_session):
            return JSONResponse(
                status_code=429,
                content={"code": 429, "msg": "本会话最多上传 %d 张图片，请新开会话" % int(settings.ocr_max_per_session), "data": None},
            )

    try:
        payload = _read_limited(file, int(settings.ocr_max_mb))
    except ocr_service.OcrInputError as exc:
        return JSONResponse(status_code=400, content={"code": 400, "msg": str(exc), "data": None})

    started_ok = True
    try:
        with user_context.request_context(x_user_token, x_user, user_context.parse_roles(x_user_roles), x_trace_id, session_id=sid, traceparent=x_traceparent):
            result = ocr_service.process(payload, formKey, user_key=x_user, trace_id=x_trace_id, model=model or None, attachment_field=field)
        _record(started_ok)
    except ocr_service.OcrInputError as exc:
        _record(False, "ocr_input")
        return JSONResponse(status_code=400, content={"code": 400, "msg": str(exc), "data": None})
    except ocr_service.OcrUnavailable as exc:
        _record(False, "ocr_unavailable")
        logger.warning("OCR 不可用，已提示前端降级手工录入：%s", exc)
        return JSONResponse(
            status_code=503,
            content={
                "code": 503,
                "msg": "拍照识别暂不可用（%s），请手工录入" % exc.__class__.__name__,
                "data": {"degraded": True},
            },
        )

    data: Dict[str, Any] = result.data.model_dump() if hasattr(result.data, "model_dump") else dict(result.data)
    data["needsConfirm"] = result.needs_confirm
    data["ocr"] = {
        "blocks": result.blocks,
        "avgScore": result.avg_score,
        "elapsedMs": result.elapsed_ms,
        "stored": bool(result.stored_path),  # 默认 false：照片识别完即丢
    }
    if sid:
        with _SESSION_UPLOADS_LOCK:
            _SESSION_UPLOADS[sid] = int(_SESSION_UPLOADS.get(sid, 0)) + 1
    logger.info(
        "ocr api trace=%s form=%s filled=%d confirm=%d",
        x_trace_id,
        formKey,
        len(data.get("fields") or {}),
        len(result.needs_confirm),
    )
    return {"code": 200, "msg": "success", "data": data}


def _record(ok: bool, error_code: str = "") -> None:
    try:
        record_tool(node="ocr", tool_name="ocr", latency_ms=0.0, ok=ok, error_code=error_code)
    except Exception:  # noqa: BLE001 - 观测是旁路
        logger.debug("ocr 打点失败（已忽略）")
