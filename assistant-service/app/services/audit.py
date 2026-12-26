"""审计与脱敏日志。

红线 4 的落点：日志里**只有字段名、校验结论、耗时、引擎、traceId**，
既没有用户原文，也没有身份证/手机号的任何片段；需要展示时只给脱敏值。
"""

import json
import logging
import threading
from collections import deque
from typing import Any, Deque, Dict, List

logger = logging.getLogger("assistant.audit")

_RING: Deque[Dict[str, Any]] = deque(maxlen=200)
_LOCK = threading.Lock()


def log_fill(
    *,
    user: str,
    trace_id: str,
    form_key: str,
    engine: str,
    elapsed_ms: int,
    filled: List[str],
    rejected: List[str],
    missing: List[str],
    low: List[str],
    skipped: List[str],
    degraded: bool,
) -> Dict[str, Any]:
    """写一条结构化审计日志，并保留最近 200 条供联调查看。"""
    record = {
        "user": user or "-",
        "traceId": trace_id or "-",
        "formKey": form_key,
        "engine": engine,
        "elapsedMs": elapsed_ms,
        "filledFields": filled,
        "rejectedFields": rejected,
        "missingFields": missing,
        "lowConfidenceFields": low,
        "skippedFields": skipped,
        "degraded": degraded,
    }
    line = json.dumps(record, ensure_ascii=False)
    if degraded:
        logger.warning("[fill] %s", line)
    else:
        logger.info("[fill] %s", line)
    with _LOCK:
        _RING.append(record)
    return record


def recent(limit: int = 20) -> List[Dict[str, Any]]:
    with _LOCK:
        items = list(_RING)
    return items[-max(1, limit) :]
