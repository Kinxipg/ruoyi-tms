"""观测看板取数接口（M4）。

只读、只给内部调用（Java 网关带 X-Assistant-Key）。
计划书 §7.3 的取数接口是给 Java 的（`/tms/assistant/metrics/*`），
这里提供同口径的侧车接口：Java 转发一层即可，侧车自身也能独立演示。

为什么口径放在侧车：指标是 span 的直接聚合，
放 Java 侧要么重复实现一遍聚合、要么让 Java 读侧车的私有目录——前者会漂移，后者越界。
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, Query

from ..observability import build, get_store, list_traces
from ..security import require_internal_key

router = APIRouter(
    prefix="/api/v1/assistant/metrics",
    tags=["metrics"],
    dependencies=[Depends(require_internal_key)],
)


@router.get("/summary")
def metrics_summary(days: int = Query(default=7, ge=1, le=90)) -> Dict[str, Any]:
    """今日/近 N 日总览：调用量、会话数、平均轮次、P50/P95、token、降级率、Top 失败。"""
    return build(get_store(), days=days)


@router.get("/traces")
def metrics_traces(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
    days: int = Query(default=7, ge=1, le=90),
) -> Dict[str, Any]:
    """最近 trace 列表（新的在前），供前端点开看一次请求的耗时。"""
    rows = get_store().load(days=days)
    return list_traces(rows, page=page, size=size)
