"""M4 观测层测试：span 落盘 / 聚合口径 / 看板接口 / "结构里没有原文位置"。

这里测的是**旁路**：它坏掉不能让人填不了表，所以既测"正常出数"，
也测"写盘失败只是丢弃、接口无数据也返回完整结构"。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.metrics import router as metrics_router
from app.observability import report, spans
from app.observability.spans import LlmCall, SpanStore, ToolCall, TraceRow


@pytest.fixture()
def store(tmp_path: Path) -> SpanStore:
    """每个用例一个干净的 JSONL 目录，避免读到真实 _state/spans。"""
    return SpanStore(directory=str(tmp_path / "spans"), batch_size=2, flush_seconds=0, enabled=True)


# --------------------------------------------------------------------------- #
# 1. 落盘与读回
# --------------------------------------------------------------------------- #
def test_spans_are_flushed_to_daily_jsonl(store: SpanStore) -> None:
    # batch_size=2：第二条到达即触发 flush，不需要等定时器（侧车没有后台线程）
    store.add(LlmCall(trace_id="t-1", model="qwen-plus", prompt_tokens=10, total_tokens=14))
    assert store.written == 0
    store.add(ToolCall(trace_id="t-1", tool_name="rules-local"))
    assert store.written == 2

    files = list(Path(store.directory).glob("*.jsonl"))
    assert len(files) == 1
    lines = [json.loads(line) for line in files[0].read_text(encoding="utf-8").splitlines() if line.strip()]
    assert [line["kind"] for line in lines] == ["llm", "tool"]
    # created_at 自动补齐，前端才能画时间轴
    assert all(len(line["created_at"]) == 19 for line in lines)


def test_load_reads_back_in_write_order(store: SpanStore) -> None:
    for idx in range(3):
        store.add(TraceRow(trace_id="t-%d" % idx, total_ms=idx * 10))
    store.flush()
    rows = store.load(days=1)
    assert [row["trace_id"] for row in rows] == ["t-0", "t-1", "t-2"]


def test_disabled_store_records_nothing(tmp_path: Path) -> None:
    off = SpanStore(directory=str(tmp_path / "off"), enabled=False)
    off.add(TraceRow(trace_id="t-x"))
    off.flush()
    assert off.written == 0
    assert not (tmp_path / "off").exists()  # 连目录都不建


def test_write_failure_is_swallowed(tmp_path: Path) -> None:
    # 把目录占成普通文件 → makedirs 必失败；观测只能吞掉，绝不能把异常抛给业务
    blocker = tmp_path / "blocked"
    blocker.write_text("x", encoding="utf-8")
    bad = SpanStore(directory=str(blocker / "spans"), batch_size=1, flush_seconds=0)
    bad.add(TraceRow(trace_id="t-bad"))
    assert bad.dropped == 1
    assert bad.written == 0


# --------------------------------------------------------------------------- #
# 2. span 里没有"原文位置"
# --------------------------------------------------------------------------- #
def test_trace_row_has_no_text_or_value_fields() -> None:
    fields = set(TraceRow.__dataclass_fields__) | set(LlmCall.__dataclass_fields__)
    forbidden = {"text", "raw", "prompt", "response", "content", "value", "fields", "payload"}
    assert not (fields & forbidden), "观测模型里不允许出现承载原文/字段值的字段"


def test_spans_file_never_contains_field_values(store: SpanStore) -> None:
    # 模拟真实调用：只传指标，绝不传用户输入
    spans.reset_store(store)
    try:
        spans.record_trace(trace_id="t-pii", session_id="s-1", turn=2, form_key="driver",
                           engine="rules-local", status="need_input", total_ms=12.5,
                           rejected_count=1, missing_count=2)
        spans.record_llm(trace_id="t-pii", session_id="s-1", node="extract", model="qwen-plus",
                         prompt_tokens=300, total_tokens=320, latency_ms=680.0)
        store.flush()
    finally:
        spans.reset_store(None)

    blob = "".join(p.read_text(encoding="utf-8") for p in Path(store.directory).glob("*.jsonl"))
    for leaked in ("330102199003074567", "13800138000", "张三", "浙A12345"):
        assert leaked not in blob


# --------------------------------------------------------------------------- #
# 3. 聚合口径
# --------------------------------------------------------------------------- #
def test_summarize_computes_dashboard_metrics() -> None:
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    rows = [
        {"kind": "trace", "trace_id": "t-1", "session_id": "s-1", "turn": 1, "status": "need_input",
         "form_key": "driver", "engine": "rules-local", "degraded": False, "total_ms": 10.0,
         "rejected_count": 0, "missing_count": 3, "created_at": now},
        {"kind": "trace", "trace_id": "t-2", "session_id": "s-1", "turn": 2, "status": "done",
         "form_key": "driver", "engine": "llm:qwen-plus", "degraded": True, "total_ms": 30.0,
         "rejected_count": 1, "missing_count": 0, "created_at": now},
        {"kind": "llm", "trace_id": "t-2", "model": "qwen-plus", "prompt_tokens": 100,
         "completion_tokens": 20, "total_tokens": 120, "latency_ms": 800.0, "ok": True,
         "created_at": now},
        {"kind": "llm", "trace_id": "t-2", "model": "qwen-plus", "prompt_tokens": 50,
         "completion_tokens": 0, "total_tokens": 0, "latency_ms": 3000.0, "ok": False,
         "error_code": "TimeoutException", "created_at": now},
        {"kind": "tool", "trace_id": "t-2", "tool_name": "ocr", "latency_ms": 400.0, "ok": False,
         "error_code": "OcrError", "created_at": now},
    ]
    summary = report.summarize(rows)

    assert summary["calls"] == 2
    assert summary["sessions"] == 1            # 同一会话两轮只算一个
    assert summary["avgTurns"] == 1.5
    assert summary["llmCalls"] == 2
    assert summary["tools"] == 1
    assert summary["latency"]["max"] == 30.0
    assert summary["tokens"] == {"prompt": 150, "completion": 20, "total": 170}
    assert summary["degradeRate"] == 0.5        # 2 次调用里 1 次降级
    assert summary["rejectedTotal"] == 1
    assert summary["missingTotal"] == 3
    assert summary["statusCodes"] == {"need_input": 1, "done": 1}
    # 失败Top：LLM 失败码按 error_code，工具失败归到 tool:<name>
    codes = {item["code"] for item in summary["topFailures"]}
    assert "TimeoutException" in codes and "tool:ocr" in codes
    # 按模型聚合的 token 与 p95（token=0 的那次也算调用，说明"重试也花钱"）
    assert summary["byModel"]["qwen-plus"]["calls"] == 2
    assert summary["byModel"]["qwen-plus"]["tokens"] == 120
    assert summary["byModel"]["qwen-plus"]["p95_ms"] == 3000.0


def test_summarize_on_empty_data_returns_full_shape() -> None:
    summary = report.summarize([])
    for key in ("calls", "sessions", "avgTurns", "tools", "llmCalls", "latency", "tokens",
                "degradeRate", "rejectedTotal", "missingTotal", "topFailures", "byModel",
                "byHour", "statusCodes"):
        assert key in summary
    assert summary["calls"] == 0 and summary["tokens"]["total"] == 0


def test_list_traces_paginates_newest_first() -> None:
    rows = [
        {"kind": "trace", "trace_id": "t-old", "created_at": "2026-12-01 10:00:00"},
        {"kind": "trace", "trace_id": "t-new", "created_at": "2026-12-09 10:00:00"},
        {"kind": "llm", "trace_id": "t-x", "created_at": "2026-12-09 11:00:00"},  # 非 trace，应被过滤
    ]
    page = report.list_traces(rows, page=1, size=1)
    assert page["total"] == 2
    assert page["rows"][0]["trace_id"] == "t-new"
    assert report.list_traces(rows, page=2, size=1)["rows"][0]["trace_id"] == "t-old"
    # 越界页返回空，不报错
    assert report.list_traces(rows, page=9, size=5)["rows"] == []


# --------------------------------------------------------------------------- #
# 4. 看板接口
# --------------------------------------------------------------------------- #
@pytest.fixture()
def client(store: SpanStore, monkeypatch: pytest.MonkeyPatch):
    spans.reset_store(store)
    app = FastAPI()
    app.include_router(metrics_router)
    with TestClient(app) as test_client:
        yield test_client
    spans.reset_store(None)


def test_metrics_endpoints_require_internal_key(client: TestClient) -> None:
    assert client.get("/api/v1/assistant/metrics/summary").status_code in (401, 403)
    assert client.get("/api/v1/assistant/metrics/traces").status_code in (401, 403)


def test_metrics_summary_and_traces_shape(client: TestClient, store: SpanStore) -> None:
    store.add(TraceRow(trace_id="t-1", session_id="s-1", turn=1, form_key="driver",
                       engine="rules-local", status="need_input", total_ms=8.0, missing_count=2))
    store.add(LlmCall(trace_id="t-1", model="qwen-plus", prompt_tokens=100,
                      completion_tokens=10, total_tokens=110, latency_ms=500.0))
    store.flush()

    headers = {"X-Assistant-Key": "dev-internal-key"}
    summary = client.get("/api/v1/assistant/metrics/summary?days=7", headers=headers)
    assert summary.status_code == 200
    body = summary.json()
    assert body["days"] == 7
    assert body["summary"]["calls"] == 1
    assert body["summary"]["tokens"]["total"] == 110

    traces = client.get("/api/v1/assistant/metrics/traces?page=1&size=10", headers=headers)
    assert traces.status_code == 200
    rows = traces.json()["rows"]
    assert len(rows) == 1 and rows[0]["trace_id"] == "t-1"
