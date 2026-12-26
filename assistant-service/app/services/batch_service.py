"""跨表单批量填报编排（阶段二 v2 增强）。

把一段文本按「换行 / 分号 / 编号 / 重复的司机/车主关键词」拆成多条独立描述，
逐条复用 `fill_form`（同一套 resolve_form → 抽取 → 校验 → 只填空 流水线）。

「跨表单」：当同一条描述同时命中多个表单（如既说司机又说车辆）时，
按候选表单分别试填，能抽出字段的候选各产出一条独立记录（crossForm=True）。

红线与 /fill 完全一致：只产出回填建议，绝不提交表单，绝不覆盖已有值。
"""

import re
from typing import List

from ..models import BatchData, BatchItem, BatchRequest, FillRequest
from .fill_service import fill_form

# 行首编号：1. / 1、/ (1) / 第1条 / - 等
_LEAD_MARKER = re.compile(
    r"^\s*(?:"
    r"第\s*[0-9一二三四五六七八九十百零〇]+\s*[条个位名]\s*[:：、.．]?\s*"
    r"|[-*•·]\s+"
    r"|[(（]\s*[0-9一二三四五六七八九十]+\s*[)）]\s*"
    r"|[0-9]+\s*[、.．)）]\s*"
    r")"
)

# 同一行的编号串：「1. xxx 2. xxx」
_INLINE_NUMBER = re.compile(
    r"\s(?=(?:第\s*[0-9一二三四五六七八九十]+\s*[条个位名]|[(（]?[0-9]+\s*[、.．)）]))"
)


def _clean(part: str) -> str:
    return _LEAD_MARKER.sub("", (part or "").strip()).strip().strip("；;")


def _drop_blank(parts: List[str]) -> List[str]:
    out: List[str] = []
    for raw in parts:
        cleaned = _clean(raw)
        if cleaned:
            out.append(cleaned)
    return out


def split_records(text: str) -> List[str]:
    """把批量文本拆成记录列表（确定性的纯函数，便于单测）。"""
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []

    # 1) 换行：最常用、最可控（前端批量模式提示「每行一条」）
    parts = _drop_blank(raw.split("\n"))
    if len(parts) > 1:
        return parts

    # 2) 中文/英文分号
    for sep in ("；", ";"):
        parts = _drop_blank(raw.split(sep))
        if len(parts) > 1:
            return parts

    # 3) 同一行的编号串
    parts = _drop_blank(_INLINE_NUMBER.split(raw))
    if len(parts) > 1:
        return parts

    # 4) 一句话多个司机/车主：「司机张伟，...，司机李娜，...」
    for keyword in ("司机", "车主", "押运员"):
        if raw.count(keyword) >= 2:
            seg = _drop_blank(re.split(r"(?=%s)" % keyword, raw))
            if len(seg) > 1:
                return seg

    return _drop_blank([raw])


def _has_evidence(fill) -> bool:
    """这一条候选表单是否真的抽到了东西（可填 / 被拒 / 低置信都算）。"""
    return bool(fill.fields) or bool(fill.rejected) or bool(fill.lowConfidence)


def _request(part: str, form_key, payload: BatchRequest) -> FillRequest:
    return FillRequest(
        text=part,
        formKey=form_key,
        currentValues=payload.currentValues or {},
        schemaVersion=payload.schemaVersion,
    )


def batch_form(payload: BatchRequest, user: str = "-", trace_id: str = "-") -> BatchData:
    """批量填报入口：不抛业务异常（由 main 的入参校验兜底），总是返回可读的 BatchData。"""
    parts = split_records(payload.text)
    form_key = payload.resolved_form_key()
    items: List[BatchItem] = []
    cross_form = False

    for part in parts:
        if form_key:
            data = fill_form(_request(part, form_key, payload), user=user, trace_id=trace_id)
            items.append(BatchItem(index=len(items) + 1, text=part, fill=data))
            continue

        first = fill_form(_request(part, None, payload), user=user, trace_id=trace_id)
        if first.ambiguous and first.candidates:
            # 跨表单：对候选表单逐个试填，有两个以上能抽出字段 → 拆成多条
            matched = []
            for cand in first.candidates[:4]:
                trial = fill_form(_request(part, cand.formKey, payload), user=user, trace_id=trace_id)
                if _has_evidence(trial):
                    matched.append(trial)
            if len(matched) >= 2:
                cross_form = True
                for trial in matched:
                    items.append(BatchItem(index=len(items) + 1, text=part, fill=trial))
                continue

        items.append(BatchItem(index=len(items) + 1, text=part, fill=first))

    if not items:
        message = "没有识别到可处理的记录，请每行写一条要填的内容"
    elif len(items) == 1:
        message = "只识别到 1 条记录；批量模式请每行写一条，或用分号分隔"
    else:
        message = "已拆分为 %d 条记录，请逐条核对并填入；助手不会替你提交表单" % len(items)
        if cross_form:
            message += "（同一条描述按表单拆成了多条）"

    return BatchData(total=len(items), records=items, crossForm=cross_form, message=message)
