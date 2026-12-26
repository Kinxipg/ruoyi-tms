"""M4 观测：span 模型 + 批量落库 + JSONL 兜底。

三条硬规则（写在最前面，因为改这段代码的人最容易破坏它们）：

1. **只记指标，不记原文**。一个 span 里没有 prompt、没有 response、没有用户输入文本，
   只有 模型名 / token 数 / 耗时 / 状态码。身份证号和手机号天然进不来——
   这是"脱敏"最省事也最可靠的做法：不在数据模型里留位置。
2. **绝不影响主流程**。写盘失败、库连不上、批量队列满了，全部吞掉并降级到 JSONL，
   观测是旁路，不能因为看板挂了就让人填不了表。
3. **可离线复现**。默认 sink 是本地 JSONL（`_state/spans/*.jsonl`），
   答辩现场拔网线也能出图；MySQL sink 打开后才多写一份给看板用。

OPENTELEMETRY / Langfuse 说明：已正式接入 `opentelemetry-sdk`（TracerProvider +
BatchSpanProcessor + OTLPSpanExporter）与 Langfuse v3 自托管客户端，统一在
`app/observability/tracing.py` 实现，随本模块 flush 旁路导出（只带指标属性，绝不带原文/字段值）。
OTel/Langfuse 故障全部在 `tracing.py` 内旁路吞掉，本地 JSONL 看板始终可用。
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger("assistant.observability")


@dataclass
class LlmCall:
    """一次 LLM 调用（成本视角）。不含 prompt/response 原文。"""

    kind: str = "llm"
    trace_id: str = "-"
    session_id: str = "-"
    turn: int = 0
    node: str = "-"
    model: str = "-"
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0
    retry: int = 0
    ok: bool = True
    error_code: str = ""
    created_at: str = ""


@dataclass
class ToolCall:
    """一次工具调用（MCP / OCR / 规则引擎都算）。"""

    kind: str = "tool"
    trace_id: str = "-"
    session_id: str = "-"
    node: str = "-"
    tool_name: str = "-"
    latency_ms: float = 0.0
    ok: bool = True
    error_code: str = ""
    created_at: str = ""


@dataclass
class TraceRow:
    """一次请求一行（会话视角）。"""

    kind: str = "trace"
    trace_id: str = "-"
    session_id: str = "-"
    turn: int = 0
    user_key: str = "-"
    form_key: str = "-"
    engine: str = "-"
    degraded: bool = False
    status: str = "ok"
    total_ms: float = 0.0
    rejected_count: int = 0
    missing_count: int = 0
    created_at: str = ""
    # W3C traceparent（仅链路 ID，不含业务原文）
    traceparent: str = ""


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")

class SpanStore:
    """span 缓冲 + 批量落盘。

    `flush_seconds` 只在记录到达时惰性判断（不启后台线程），
    因为侧车是跑在"请求驱动"里的：请求停了就没有 span 要刷。
    """

    def __init__(
        self,
        directory: str,
        batch_size: int = 50,
        flush_seconds: float = 5.0,
        enabled: bool = True,
    ) -> None:
        self.directory = directory
        self.batch_size = max(1, batch_size)
        self.flush_seconds = max(0.0, flush_seconds)
        self.enabled = enabled
        self._buffer: List[Dict[str, Any]] = []
        self._lock = threading.Lock()
        self._last_flush = time.time()
        self.written = 0
        self.dropped = 0

    # ---------- 写 ----------
    def add(self, span: Any) -> None:
        if not self.enabled:
            return
        record = asdict(span)
        record.setdefault("created_at", "")
        if not record.get("created_at"):
            record["created_at"] = _now()
        with self._lock:
            self._buffer.append(record)
            need_flush = len(self._buffer) >= self.batch_size or (
                self.flush_seconds and (time.time() - self._last_flush) >= self.flush_seconds
            )
        if need_flush:
            self.flush()

    def flush(self) -> int:
        with self._lock:
            rows, self._buffer = self._buffer, []
            self._last_flush = time.time()
        if not rows:
            return 0
        try:
            self._append(rows)
            self.written += len(rows)
        except Exception as exc:  # noqa: BLE001 - 观测失败绝不影响业务
            self.dropped += len(rows)
            logger.warning("观测 span 落盘失败（已丢弃 %d 条）：%s", len(rows), exc.__class__.__name__)
        return len(rows)

    def _append(self, rows: List[Dict[str, Any]]) -> None:
        os.makedirs(self.directory, exist_ok=True)
        path = os.path.join(self.directory, time.strftime("%Y-%m-%d") + ".jsonl")
        with open(path, "a", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        # 真实 OTel + Langfuse v3 旁路导出（不影响上面的 JSONL 落盘结果）
        if os.getenv("ASSISTANT_OBSERVE_EXPORT", "1") != "0":
            try:
                from .tracing import export_record

                for row in rows:
                    export_record(row)
            except Exception as exc:  # noqa: BLE001
                logger.debug("OTel/Langfuse 旁路导出跳过：%s", exc.__class__.__name__)

    # ---------- 读（看板用） ----------
    def load(self, days: int = 7) -> List[Dict[str, Any]]:
        """读最近 N 天的 span 记录（按文件日期倒序，最多 N 个文件）。"""
        if not os.path.isdir(self.directory):
            return []
        files = sorted(
            (name for name in os.listdir(self.directory) if name.endswith(".jsonl")),
            reverse=True,
        )[: max(1, days)]
        rows: List[Dict[str, Any]] = []
        for name in reversed(files):
            try:
                with open(os.path.join(self.directory, name), encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if line:
                            rows.append(json.loads(line))
            except Exception as exc:  # noqa: BLE001
                logger.warning("读取 span 文件 %s 失败：%s", name, exc.__class__.__name__)
        return rows


_STORE: Optional[SpanStore] = None


def get_store() -> SpanStore:
    """进程内单例（测试里用 reset_store 换掉）。"""
    global _STORE
    if _STORE is None:
        from ..settings import get_settings

        settings = get_settings()
        _STORE = SpanStore(
            directory=settings.spans_dir,
            batch_size=settings.metrics_batch,
            flush_seconds=settings.metrics_flush_seconds,
            enabled=settings.observe_enabled,
        )
    return _STORE


def reset_store(store: Optional[SpanStore] = None) -> None:
    global _STORE
    _STORE = store


# ---------- 三个便捷入口（业务代码只调这三个） ----------
def record_llm(**kwargs: Any) -> None:
    get_store().add(LlmCall(**kwargs))


def record_tool(**kwargs: Any) -> None:
    get_store().add(ToolCall(**kwargs))


def record_trace(**kwargs: Any) -> None:
    if not kwargs.get("traceparent"):
        try:
            from ..services import user_context
            kwargs["traceparent"] = user_context.current_traceparent()
        except Exception:
            pass
    get_store().add(TraceRow(**kwargs))
