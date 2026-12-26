"""真实 OpenTelemetry（opentelemetry-sdk）+ Langfuse v3 观测接入。

设计约束（与红线对齐）：
1. 使用官方 ``TracerProvider`` + ``BatchSpanProcessor`` + ``OTLPSpanExporter``；
   未配置 OTLP endpoint 时也能创建真实 OTel span（供本地 traceId 贯通与上下文关联），
   不往不存在的后端强发数据。
2. Langfuse v3 自托管：配置了 ``LANGFUSE_PUBLIC_KEY`` / ``LANGFUSE_SECRET_KEY``
   （默认 host ``http://127.0.0.1:3001``，可用 ``LANGFUSE_HOST`` 覆盖）时启用，
   通过 ``trace_context={"trace_id": <32hex>}`` 把 Java traceId 与 Langfuse trace 对齐。
3. 敏感零泄漏：span attribute 与 Langfuse metadata 只放模型名、token 数、耗时、字段数、
   表单 key、角色/用户哈希摘要；绝不放用户原文、字段值、图片或完整 token。
4. 所有导出失败一律旁路吞掉并限频告警，绝不影响填报主流程。
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
import time
from typing import Any, Dict, Optional

logger = logging.getLogger("assistant.tracing")

_TRACEPARENT_RE = re.compile(r"^([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$", re.IGNORECASE)

_LOCK = threading.Lock()
_TRACER: Any = None
_TRACER_PROVIDER: Any = None
_LANGFUSE: Any = None
_LAST_WARN: Dict[str, float] = {}


def _warn_once(key: str, msg: str) -> None:
    now = time.time()
    with _LOCK:
        last = _LAST_WARN.get(key, 0)
        if now - last > 60:
            _LAST_WARN[key] = now
            logger.warning(msg)


def get_tracer() -> Any:
    """进程内单例 OTel Tracer（TracerProvider 全局唯一）。"""
    global _TRACER, _TRACER_PROVIDER
    if _TRACER is not None:
        return _TRACER
    with _LOCK:
        if _TRACER is not None:
            return _TRACER
        try:
            from opentelemetry import trace
            from opentelemetry.sdk.resources import Resource
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import BatchSpanProcessor

            resource = Resource.create(
                {
                    "service.name": os.getenv("OTEL_SERVICE_NAME", "tms-assistant-service"),
                    "service.version": "2.0.0",
                }
            )
            provider = TracerProvider(resource=resource)
            endpoint = os.getenv("ASSISTANT_OTEL_ENDPOINT") or os.getenv(
                "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", ""
            )
            if endpoint:
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

                exporter = OTLPSpanExporter(endpoint=endpoint)
                provider.add_span_processor(BatchSpanProcessor(exporter))
            trace.set_tracer_provider(provider)
            _TRACER_PROVIDER = provider
            _TRACER = provider.get_tracer("tms-assistant-service", "2.0.0")
            logger.info("OpenTelemetry TracerProvider 初始化完成（OTLP endpoint=%s）", endpoint or "未配置，仅本地关联")
            return _TRACER
        except Exception as exc:  # noqa: BLE001
            _warn_once("otel_init", "OTel 初始化失败，已旁路降级：%s" % type(exc).__name__)
            return None


def get_langfuse() -> Any:
    """Langfuse v3 客户端单例；未配置密钥时返回 None（不报错）。"""
    global _LANGFUSE
    if _LANGFUSE is not None:
        return _LANGFUSE
    public_key = (os.getenv("LANGFUSE_PUBLIC_KEY") or "").strip()
    secret_key = (os.getenv("LANGFUSE_SECRET_KEY") or "").strip()
    if not public_key or not secret_key or (os.getenv("ASSISTANT_LANGFUSE_ENABLED", "1") == "0"):
        return None
    with _LOCK:
        if _LANGFUSE is not None:
            return _LANGFUSE
        try:
            from langfuse import Langfuse

            host = (os.getenv("LANGFUSE_HOST") or os.getenv("LANGFUSE_BASE_URL") or "http://127.0.0.1:3001").rstrip("/")
            _LANGFUSE = Langfuse(public_key=public_key, secret_key=secret_key, base_url=host)
            logger.info("Langfuse v3 客户端已初始化（自托管 host=%s，只发指标不发文案）", host)
            return _LANGFUSE
        except Exception as exc:  # noqa: BLE001
            _warn_once("lf_init", "Langfuse 初始化失败，已旁路跳过：%s" % type(exc).__name__)
            return None


def langfuse_trace_id(raw_trace_id: str) -> str:
    """Langfuse v3 需要 32 位 hex traceId；非 hex 格式做确定性 md5 映射（原 traceId 放 metadata）。"""
    t = (raw_trace_id or "").strip().lower()
    if re.fullmatch(r"[0-9a-f]{32}", t):
        return t
    if "-" in t:
        compact = t.replace("-", "")
        if re.fullmatch(r"[0-9a-f]{32}", compact):
            return compact
    return hashlib.md5(("tms-trace|" + (raw_trace_id or "-")).encode("utf-8")).hexdigest()


def parent_context_from_traceparent(traceparent: str) -> Dict[str, Any]:
    """把 W3C traceparent 解析为可挂接的 OTel NonRecordingSpan 上下文。"""
    match = _TRACEPARENT_RE.match((traceparent or "").strip())
    if not match:
        return {}
    try:
        from opentelemetry import trace
        from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags

        sc = SpanContext(
            trace_id=int(match.group(2), 16),
            span_id=int(match.group(3), 16),
            is_remote=True,
            trace_flags=TraceFlags(int(match.group(4), 16)),
        )
        return {"parent": trace.set_span_in_context(NonRecordingSpan(sc))}
    except Exception:  # noqa: BLE001
        return {}


def _hash_identity(value: str) -> str:
    if not value or value == "-":
        return "-"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def export_record(record: Dict[str, Any]) -> None:
    """把一条 SpanStore 指标记录同时发成 OTel span 和 Langfuse observation（全部指标化）。"""
    kind = str(record.get("kind") or "span")
    raw_trace_id = str(record.get("trace_id") or "-")
    session_id = str(record.get("session_id") or "-")
    form_key = str(record.get("form_key") or "-")

    # 1) 真实 OTel span
    try:
        tracer = get_tracer()
        if tracer is not None:
            attrs = {
                "tms.kind": kind,
                "tms.trace_id": raw_trace_id,
                "tms.session_id": session_id,
                "tms.form_key": form_key,
                "tms.node": str(record.get("node") or "-"),
                "tms.model": str(record.get("model") or "-"),
                "tms.tool_name": str(record.get("tool_name") or "-"),
                "tms.prompt_tokens": int(record.get("prompt_tokens") or 0),
                "tms.completion_tokens": int(record.get("completion_tokens") or 0),
                "tms.total_tokens": int(record.get("total_tokens") or 0),
                "tms.ok": bool(record.get("ok", True)),
                "tms.degraded": bool(record.get("degraded", False)),
            }
            duration_ms = float(record.get("latency_ms") or record.get("total_ms") or 0.0)
            with tracer.start_as_current_span("tms." + kind, **parent_context_from_traceparent(str(record.get("traceparent") or ""))) as span:
                for k, v in attrs.items():
                    try:
                        span.set_attribute(k, v)
                    except Exception:  # noqa: BLE001
                        pass
                span.add_event("metrics", attributes={"duration_ms": duration_ms})
    except Exception as exc:  # noqa: BLE001
        _warn_once("otel_span", "OTel span 导出异常（已忽略）：%s" % type(exc).__name__)

    # 2) Langfuse v3 observation（trace_context 传 32hex traceId 关联同一条链路）
    try:
        lf = get_langfuse()
        if lf is None:
            return
        lf_tid = langfuse_trace_id(raw_trace_id)
        metadata = {
            "rawTraceId": raw_trace_id,
            "formKey": form_key,
            "node": record.get("node") or "-",
            "toolName": record.get("tool_name") or "-",
            "status": record.get("status") or ("ok" if record.get("ok", True) else "error"),
            "errorCode": record.get("error_code") or "",
            "userHash": _hash_identity(str(record.get("user_key") or "-")),
        }
        ctx = {"trace_id": lf_tid}
        if kind == "llm":
            obs = lf.start_observation(
                trace_context=ctx,
                name="llm:" + str(record.get("model") or "-"),
                as_type="generation",
                model=str(record.get("model") or "-"),
                usage_details={
                    "input": int(record.get("prompt_tokens") or 0),
                    "output": int(record.get("completion_tokens") or 0),
                    "total": int(record.get("total_tokens") or 0),
                },
                metadata=metadata,
                level="ERROR" if not record.get("ok", True) else "DEFAULT",
            )
            obs.update()
            obs.end()
        elif kind == "tool":
            obs = lf.start_observation(
                trace_context=ctx,
                name="tool:" + str(record.get("tool_name") or "-"),
                as_type="tool",
                metadata=metadata,
                level="ERROR" if not record.get("ok", True) else "DEFAULT",
            )
            obs.update()
            obs.end()
        else:
            obs = lf.start_observation(
                trace_context=ctx,
                name="trace:" + str(record.get("engine") or "-"),
                as_type="span",
                metadata=metadata,
                level="ERROR" if record.get("status") == "error" else "DEFAULT",
            )
            obs.update()
            obs.end()
    except Exception as exc:  # noqa: BLE001
        _warn_once("lf_span", "Langfuse observation 导出异常（已忽略）：%s" % type(exc).__name__)


def flush() -> None:
    """进程退出或测试结束时刷出批处理队列。"""
    try:
        if _TRACER_PROVIDER is not None:
            _TRACER_PROVIDER.force_flush(timeout_millis=2000)
    except Exception:  # noqa: BLE001
        pass
    try:
        if _LANGFUSE is not None:
            _LANGFUSE.flush()
    except Exception:  # noqa: BLE001
        pass
