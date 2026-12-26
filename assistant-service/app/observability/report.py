"""观测看板的聚合层：把 span 记录算成"图能画的东西"。

指标口径（与 docs/agent-upgrade-plan.md §7.3 对齐）：
    calls / sessions / avgTurns / p50 / p95 / tokens / costEstimate /
    degradeRate / rejectedRate / topFailures / topMissing / byModel / byHour

一律只读 span（不记原文），所以这里也不可能泄漏敏感值。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional

from .spans import SpanStore


def _pct(values: List[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, int(round(ratio * (len(ordered) - 1))))
    return round(ordered[idx], 2)


def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """把原始 span 行折成看板所需指标。空数据也返回完整结构（前端不必判空）。"""
    traces = [row for row in rows if row.get("kind") == "trace"]
    llms = [row for row in rows if row.get("kind") == "llm"]
    tools = [row for row in rows if row.get("kind") == "tool"]

    total_ms = [float(row.get("total_ms") or 0) for row in traces]
    sessions = {row.get("session_id") for row in traces if row.get("session_id")}
    turns = [int(row.get("turn") or 0) for row in traces if int(row.get("turn") or 0) > 0]
    prompt_tokens = sum(int(row.get("prompt_tokens") or 0) for row in llms)
    completion_tokens = sum(int(row.get("completion_tokens") or 0) for row in llms)

    by_model: Dict[str, Dict[str, Any]] = {}
    for row in llms:
        model = str(row.get("model") or "-")
        bucket = by_model.setdefault(model, {"calls": 0, "tokens": 0, "latency_ms": []})
        bucket["calls"] += 1
        bucket["tokens"] += int(row.get("total_tokens") or 0)
        bucket["latency_ms"].append(float(row.get("latency_ms") or 0))
    for bucket in by_model.values():
        bucket["p95_ms"] = _pct(bucket.pop("latency_ms"), 0.95)

    by_hour: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"calls": 0, "latency_ms": []})
    for row in traces:
        hour = str(row.get("created_at") or "")[11:13] or "-"
        by_hour[hour]["calls"] += 1
        by_hour[hour]["latency_ms"].append(float(row.get("total_ms") or 0))
    for bucket in by_hour.values():
        bucket["p95_ms"] = _pct(bucket.pop("latency_ms"), 0.95)

    failures = Counter(str(row.get("error_code") or "") for row in llms if not row.get("ok"))
    tools_failed = Counter(str(row.get("tool_name") or "-") for row in tools if not row.get("ok"))
    for name, count in tools_failed.items():
        failures["tool:" + name] += count

    degrade_count = sum(1 for row in traces if row.get("degraded"))
    rejected_total = sum(int(row.get("rejected_count") or 0) for row in traces)
    missing_total = sum(int(row.get("missing_count") or 0) for row in traces)

    return {
        "calls": len(traces),
        "sessions": len(sessions),
        "avgTurns": round(sum(turns) / len(turns), 2) if turns else 0.0,
        "tools": len(tools),
        "llmCalls": len(llms),
        "latency": {
            "p50": _pct(total_ms, 0.5),
            "p95": _pct(total_ms, 0.95),
            "max": round(max(total_ms), 2) if total_ms else 0.0,
        },
        "tokens": {
            "prompt": prompt_tokens,
            "completion": completion_tokens,
            "total": prompt_tokens + completion_tokens,
        },
        "degradeRate": round(degrade_count / len(traces), 4) if traces else 0.0,
        "rejectedTotal": rejected_total,
        "missingTotal": missing_total,
        "topFailures": [{"code": code or "unknown", "count": count}
                        for code, count in failures.most_common(8)],
        "byModel": by_model,
        "byHour": dict(sorted(by_hour.items())),
        "statusCodes": dict(Counter(str(row.get("status") or "ok") for row in traces)),
    }


def list_traces(rows: List[Dict[str, Any]], page: int = 1, size: int = 20) -> Dict[str, Any]:
    """最近 trace 分页（新的在前），供前端点击查看一次请求的耗时。"""
    traces = [row for row in rows if row.get("kind") == "trace"]
    traces.sort(key=lambda row: str(row.get("created_at") or ""), reverse=True)
    page = max(1, int(page or 1))
    size = min(200, max(1, int(size or 20)))
    start = (page - 1) * size
    return {
        "total": len(traces),
        "page": page,
        "size": size,
        "rows": traces[start : start + size],
    }


def build(store: Optional[SpanStore] = None, days: int = 7) -> Dict[str, Any]:
    from .spans import get_store

    rows = (store or get_store()).load(days=days)
    return {"days": days, "summary": summarize(rows), "rawCount": len(rows)}
