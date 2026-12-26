"""观测（M4）：span 记录 + 看板聚合。

对外只暴露三件事：
    record_llm / record_tool / record_trace   —— 业务侧打点
    summarize / list_traces / build           —— 看板侧取数
    get_store / reset_store                    —— 单例管理（测试用）
"""

from .report import build, list_traces, summarize
from .spans import (
    LlmCall,
    SpanStore,
    ToolCall,
    TraceRow,
    get_store,
    record_llm,
    record_tool,
    record_trace,
    reset_store,
)

__all__ = [
    "LlmCall",
    "SpanStore",
    "ToolCall",
    "TraceRow",
    "build",
    "get_store",
    "list_traces",
    "record_llm",
    "record_tool",
    "record_trace",
    "reset_store",
    "summarize",
]
