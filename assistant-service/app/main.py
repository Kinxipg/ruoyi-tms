"""TMS 表单填报助手（Python 侧车）。

设计红线（与 Java 网关、前端共同遵守）：
- 本服务只做「识别 + 校验 + 回填建议」，**永不提交业务表单**；
- 不接触数据库、不接触若依令牌，只信任网关透传的 X-User / X-Trace-Id；
- 任何内部异常都收敛为「识别失败，请手工录入」，让管理端表单原本的手工录入能力不受影响。
"""

import asyncio
import contextlib
import hmac
import io
import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Dict

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import __version__
from .api.attachment import router as attachment_router
from .api.chat import reset_runner, router as chat_router
from .api.metrics import router as metrics_router
from .api.ocr import router as ocr_router
from .api.agent import router as agent_router
from .graph.store import get_store
from .models import BatchRequest, BatchResponse, FillRequest, FillResponse
from .security import _safe_key_compare, require_internal_key  # noqa: F401 - 对外仍从 main 导出的兼容名
from .services import audit, user_context
from .services.registry import validate_schema_text
from .services.batch_service import batch_form
from .services.fill_service import fill_form
from .services.pii_log import install_pii_filter
from .services.registry import get_registry
from .settings import get_settings

# 原始流必须留引用：TextIOWrapper 被 GC 时会关闭底层 buffer，
# 在 pytest 的捕获流上那就是 "I/O operation on closed file" 崩溃。
_ORIGINAL_STREAMS = (sys.stdout, sys.stderr)


def _force_utf8_streams() -> None:
    """Windows 控制台/重定向默认可能是 cp936，强制 UTF-8 避免中文日志抛 UnicodeEncodeError。

    测试环境直接跳过：pytest 的捕获流不归我们管，重包装只会把它的临时文件关掉。
    """
    if os.environ.get("PYTEST_CURRENT_TEST") or "pytest" in sys.modules:
        return
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        buffer = getattr(stream, "buffer", None)
        if buffer is None or (getattr(stream, "encoding", "") or "").lower() == "utf-8":
            continue
        try:
            setattr(
                sys,
                name,
                io.TextIOWrapper(buffer, encoding="utf-8", errors="replace", line_buffering=True),
            )
        except Exception:  # pragma: no cover - 环境相关
            pass


_force_utf8_streams()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("assistant")

# 红线：日志里不得出现用户原文与 PII。这里在 logging 层装一道兜底脱敏，
# 即使将来某处漏了打码（例如把 pydantic 校验错误整条丢进日志），落盘前也会被掩掉。
install_pii_filter()

# 同时落盘一份 UTF-8 日志（验收时可查看脱敏审计记录）
try:  # pragma: no cover - 文件系统相关
    _log_dir = Path(__file__).resolve().parent.parent / "logs"
    _log_dir.mkdir(parents=True, exist_ok=True)
    _fh = logging.FileHandler(_log_dir / "assistant.log", encoding="utf-8")
    _fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
    logging.getLogger().addHandler(_fh)
except Exception:  # pragma: no cover
    pass

# 落盘 handler 是后建的，再装一次（过滤器幂等，不会重复挂）
install_pii_filter()


async def _session_sweeper() -> None:
    """后台清理过期会话（TTL 由 ASSISTANT_SESSION_TTL 决定，默认 30 分钟）。

    为什么不用 Redis 过期键：会话状态在 checkpointer 里（多张表 + 二进制 payload），
    Redis 只能过期一个标记，清不掉真正的 checkpoint，所以必须自己扫。
    """
    settings = get_settings()
    interval = max(30, int(settings.session_sweep_seconds))
    while True:
        try:
            await asyncio.sleep(interval)
            store = get_store()
            if store.ready:
                await store.sweep()
            # Roadmap P4：同步清理 OCR 临时副本（30 分钟 TTL）与加密归档对象存储（7 天 TTL）
            from .services import object_store, ocr_service

            await asyncio.to_thread(ocr_service.purge_expired)
            await asyncio.to_thread(object_store.purge_expired)
        except asyncio.CancelledError:  # pragma: no cover - 正常退出路径
            raise
        except Exception as exc:  # noqa: BLE001 - 清理任务绝不能把进程带崩
            logger.warning("会话清理任务异常（下一轮继续）：%s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """打开会话存储 + 拉起清理任务；退出时按顺序收尾。

    注意：Postgres 后端要求 SelectorEventLoop（Windows），
    所以侧车必须用 `scripts/run-assistant.py` 启动，不能用 `uvicorn app.main:app`。
    """
    store = get_store()
    await store.open()
    # 图握着 saver，存储换了（重启/降级/测试重建）就必须重建图，否则拿着已关闭的连接跑
    reset_runner()
    task = asyncio.create_task(_session_sweeper())
    try:
        yield
    finally:
        task.cancel()
        # CancelledError 继承 BaseException，suppress(Exception) 抓不到它；
        # 漏掉这一句会让「取消清理任务」把整个应用关停流程一起取消（TestClient 退出即炸）。
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
        reset_runner()
        await store.close()


app = FastAPI(
    title="TMS 表单填报助手",
    version=__version__,
    description="自然语言 → 表单字段候选 → 代码校验 → 前端回填（不提交）",
    lifespan=lifespan,
)

app.include_router(chat_router)
app.include_router(metrics_router)
app.include_router(ocr_router)
app.include_router(agent_router)
app.include_router(attachment_router)


# --------------------------------------------------------------------------- #
# 生命周期
# --------------------------------------------------------------------------- #
@app.on_event("startup")
def _startup() -> None:
    settings = get_settings()
    registry = get_registry()
    info = registry.describe()
    logger.info(
        "助手服务启动：版本=%s 引擎=%s 表单=%s 阈值=%s 上限=%s 字符",
        __version__,
        settings.engine,
        ",".join(registry.keys()) or "-",
        settings.conf_threshold,
        settings.max_text,
    )
    # 双源可观测性：db 为空/不可用时立刻能看出来（此时靠 schemas_data/*.yaml 兜底）
    logger.info(
        "表单 Schema 来源：db=%s（%s） file=%s dbError=%s 轮询=%ss",
        ",".join(info["dbSchemas"]) or "-",
        info["dbSource"],
        ",".join(info["fileSchemas"]) or "-",
        info["dbError"] or "-",
        info["pollSeconds"],
    )
    if settings.internal_key_is_default:
        # P0-02：不阻断启动（本机演示要能起），但必须醒目——生产漏配等于内部接口裸奔
        logger.error(
            "ASSISTANT_INTERNAL_KEY 使用默认值，仅限本地开发，生产必须通过环境变量注入！"
        )
    # OCR 识别副本 30 分钟 TTL：启动时清一次；每次 OCR 上传时也会顺手清（见 api/ocr.py）
    try:
        from .services.ocr_service import purge_expired

        purge_expired()
    except Exception:  # noqa: BLE001 - 清理失败不影响启动
        logger.debug("OCR 临时目录清理失败（已忽略）")


# --------------------------------------------------------------------------- #
# 鉴权与统一异常收敛
# 鉴权实现搬到 `app/security.py`（main 与 api.chat 都要用，留在 main 会成循环导入）
# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
# 统一异常收敛（FR7：对外只能是「识别失败，请手工录入」）
# --------------------------------------------------------------------------- #
@app.exception_handler(RequestValidationError)
async def _on_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # 红线：pydantic v2 的 errors() 每项都带 `input`（就是用户原文），
    # 直接 logging 出去等于把身份证/手机号写进日志。这里只保留定位信息与错误类型。
    safe_errors = [
        {"loc": list(item.get("loc", [])), "type": item.get("type")}
        for item in exc.errors()[:5]
    ]
    logger.warning("请求参数校验失败：%s", safe_errors)
    return JSONResponse(
        status_code=400,
        content={"code": 400, "msg": "参数校验失败，请检查输入格式", "data": None},
    )


@app.exception_handler(Exception)
async def _on_unhandled(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("未处理异常：%s", exc)
    return JSONResponse(
        status_code=500,
        content={"code": 500, "msg": "识别失败，请手工录入", "data": None},
    )


# --------------------------------------------------------------------------- #
# 接口
# --------------------------------------------------------------------------- #
@app.get("/health")
def health() -> Dict[str, Any]:
    """公开探活：只回答"活着没"，不暴露引擎/密钥/阈值等实现细节。"""
    return {"status": "UP", "version": __version__}


@app.get("/internal/detail", dependencies=[Depends(require_internal_key)])
def internal_detail() -> Dict[str, Any]:
    """详细运行态（需内部密钥）：原来 /health 里的那些实现细节搬到这里。"""
    settings = get_settings()
    registry = get_registry()
    store = get_store()
    return {
        "status": "UP",
        "version": __version__,
        "engine": settings.engine,
        "mock": settings.mock,
        "llmModel": settings.llm_model if settings.llm_enabled else None,
        "ocrProvider": settings.ocr_provider,
        "vlmModel": settings.vlm_model if settings.vlm_enabled else None,
        "schemas": list(registry.keys()),
        "schemaSources": registry.describe(),
        "confThreshold": settings.conf_threshold,
        "maxText": settings.max_text,
        "internalKeyIsDefault": settings.internal_key_is_default,
        # M1：多轮会话的存储后端与开关（验收/排障一眼可见用了哪个后端）
        "chat": {
            "enabled": settings.chat_enabled,
            "stateBackend": store.backend_effective or store.backend,
            "stateBackendRequested": store.backend,
            "stateReady": store.ready,
            "stateError": store.last_error or None,
            "ttlSeconds": int(settings.session_ttl_seconds),
            "maxTurns": settings.session_max_turns,
        },
    }


@app.post("/internal/schema/refresh", dependencies=[Depends(require_internal_key)])
def refresh_schemas() -> Dict[str, Any]:
    """强制刷新 Schema 缓存（管理端发布/下线后预热；也可用于验收脚本缩短等待）。

    注意：刷新不是必需的——注册表按 settings 的轮询间隔自动感知数据库变更，
    全程不需要重启侧车。
    """
    registry = get_registry()
    registry.refresh(force=True)
    logger.info("表单 Schema 缓存已强制刷新：%s", registry.describe())
    return {"code": 200, "msg": "success", "data": registry.describe()}


@app.get("/api/v1/assistant/schemas", dependencies=[Depends(require_internal_key)])
def list_schemas(x_user: str = Header(default="", alias="X-User")) -> Dict[str, Any]:
    """列出各表单当前生效版本；带 X-User 时按该用户的灰度命中的版本返回。"""
    registry = get_registry()
    return {
        "code": 200,
        "msg": "success",
        "data": [schema.as_view() for schema in registry.all_schemas(user_key=x_user or None)],
    }


@app.get("/api/v1/assistant/schemas/{form_key}", dependencies=[Depends(require_internal_key)])
def get_schema(
    form_key: str,
    version: int = Query(default=0, ge=0, description="0 表示按 online/灰度解析，>0 表示版本 pin"),
    x_user: str = Header(default="", alias="X-User"),
) -> Dict[str, Any]:
    registry = get_registry()
    schema = registry.get(form_key, user_key=x_user or None, version=version or None)
    if schema is None:
        raise HTTPException(status_code=404, detail="表单不存在：%s" % form_key)
    data = schema.as_view()
    data["versions"] = registry.versions(form_key)
    return {"code": 200, "msg": "success", "data": data}


@app.post("/api/v1/assistant/fill", response_model=FillResponse)
def fill(
    request: Request,
    payload: FillRequest = Body(...),
    _: None = Depends(require_internal_key),
    x_user: str = Header(default="-", alias="X-User"),
    x_trace_id: str = Header(default="-", alias="X-Trace-Id"),
    x_traceparent: str = Header(default="", alias="traceparent"),
    x_user_token: str = Header(default="", alias="X-User-Token"),
    x_user_roles: str = Header(default="", alias="X-User-Roles"),
) -> FillResponse:
    settings = get_settings()
    text = (payload.text or "").strip()
    if not text:
        return FillResponse(code=400, msg="请输入要识别的文字", data=None)
    if len(text) > settings.max_text:
        return FillResponse(
            code=400,
            msg="输入内容过长（最多 %d 字），请精简后重试" % settings.max_text,
            data=None,
        )

    with user_context.request_context(x_user_token, x_user, user_context.parse_roles(x_user_roles), x_trace_id, traceparent=x_traceparent):
        data = fill_form(payload, user=x_user, trace_id=x_trace_id)
    logger.info(
        "fill trace=%s form=%s(ver=%s/%s) engine=%s elapsed=%sms filled=%s skipped=%s rejected=%s missing=%s",
        x_trace_id,
        getattr(data, "formKey", None) or "-",
        getattr(data, "schemaVersion", 0) or "yaml",
        getattr(data, "schemaStatus", None) or "-",
        data.engine,
        data.elapsedMs,
        len(data.fields),
        len(data.skipped),
        len(data.rejected),
        len(data.missing),
    )
    # 观测（M4）：一次性 /fill 也算一次调用，否则看板只统计多轮会话，数字对不上
    try:
        from .observability import record_trace

        record_trace(
            trace_id=x_trace_id or "-",
            session_id="",  # 一次性填表没有会话
            turn=1,
            user_key=x_user or "-",
            form_key=str(getattr(data, "formKey", None) or "-"),
            engine=str(data.engine or "-"),
            degraded="fallback" in str(data.engine or "").lower(),
            status="done",
            total_ms=float(data.elapsedMs or 0),
            rejected_count=len(data.rejected),
            missing_count=len(data.missing),
        )
    except Exception:  # noqa: BLE001 - 观测失败不影响返回
        logger.debug("fill 打点失败（已忽略）")
    return FillResponse(code=200, msg="success", data=data)


@app.post("/api/v1/assistant/batch", response_model=BatchResponse)
def batch(
    payload: BatchRequest = Body(...),
    _: None = Depends(require_internal_key),
    x_user: str = Header(default="-", alias="X-User"),
    x_trace_id: str = Header(default="-", alias="X-Trace-Id"),
    x_traceparent: str = Header(default="", alias="traceparent"),
    x_user_token: str = Header(default="", alias="X-User-Token"),
    x_user_roles: str = Header(default="", alias="X-User-Roles"),
) -> BatchResponse:
    """跨表单批量填报：多行文本 → 多条 FillData（逐条仍走同一套 fill_form）。

    只产出回填建议，绝不提交表单。
    """
    settings = get_settings()
    text = (payload.text or "").strip()
    if not text:
        return BatchResponse(code=400, msg="请输入要识别的文字", data=None)
    if len(text) > settings.max_text:
        return BatchResponse(
            code=400,
            msg="输入内容过长（最多 %d 字），请精简后重试" % settings.max_text,
            data=None,
        )

    with user_context.request_context(x_user_token, x_user, user_context.parse_roles(x_user_roles), x_trace_id, traceparent=x_traceparent):
        data = batch_form(payload, user=x_user, trace_id=x_trace_id)
    logger.info(
        "batch trace=%s total=%s crossForm=%s",
        x_trace_id,
        data.total,
        data.crossForm,
    )
    return BatchResponse(code=200, msg="success", data=data)


@app.post("/internal/schema/validate", dependencies=[Depends(require_internal_key)])
def validate_schema_endpoint(payload: Dict[str, Any] = Body(default={})) -> Dict[str, Any]:
    """保存/发布 Schema 前的服务端硬校验（返回中文错误清单，空列表表示通过）。"""
    yaml_text = str((payload or {}).get("yaml") or (payload or {}).get("yamlContent") or "")
    errors = validate_schema_text(yaml_text)
    return {"code": 200 if not errors else 400, "msg": "success" if not errors else "；".join(errors), "data": {"valid": not errors, "errors": errors}}


@app.get("/api/v1/assistant/audit/recent", dependencies=[Depends(require_internal_key)])
def audit_recent(limit: int = Query(default=20, ge=1, le=200)) -> Dict[str, Any]:
    """联调与验收用：最近若干次识别的字段结论（已脱敏，不含用户原文）。"""
    return {"code": 200, "msg": "success", "data": audit.recent(limit)}
