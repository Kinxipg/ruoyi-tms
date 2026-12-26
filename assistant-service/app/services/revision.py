"""FR12 / FR15：回填后的「修正指令」——只改目标字段，不重跑整表解析。

PRD 场景 H / US13 / US12 的落点：
- 「手机号改成 13900002222」→ 只改 phone 这个字段，其余字段与会话状态不动；
- 「第二笔数量改成 8 吨」→ 只改明细第 2 行的 planQty。

设计约束：
1. 全是确定性规则 + 同一套 validators 校验（红线：校验代码判定，不信模型）；
2. 认不出来就明确说「没听懂」，**绝不退回重新整表抽取**（那会把其它字段改坏）；
3. 校验不过照样进 rejected，和其他入口同形状；
4. 当前数据集（filled）只做「按目标改一格」，不重建、不清空其它值。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field as dc_field
from typing import Any, Dict, List, Optional, Tuple

from ..models import FieldIssue
from .lookup import OptionLookup, get_lookup
from .validators import validate_field

# --------------------------------------------------------------------------- #
# 文本解析
# --------------------------------------------------------------------------- #
_CORRECTION_RE = re.compile(
    r"(?:把|将)?\s*(?P<target>[^，,。；;\n]+?)\s*"
    r"(?:改成|改为|换成|修正为|修改为|更新为|设为|设置为|改到)\s*"
    r"(?P<value>[^，,。；;\n]+)"
)
_PREFIX_RE = re.compile(r"^(?:请|麻烦|帮我|帮忙|再|我|想)+")
_PARTICLE_RE = re.compile(r"(?:吧|谢谢|呢|哦|啊|呀)+$")

_ORD_RE = re.compile(
    r"^第\s*([0-9一二三四五六七八九十两]+)\s*(?:笔|条|行|项|列|个)?\s*"
    r"(?:货物明细|明细|货物)?\s*的?\s*(.*)$"
)

_CN_DIGIT = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def looks_like_revision(text: Any) -> bool:
    """一句话像不像「修正指令」。只做入口判断，真正的目标定位在 apply_revision。"""
    return bool(_CORRECTION_RE.search(str(text or "")))


def _clean_target(target: str) -> str:
    text = _PREFIX_RE.sub("", (target or "").strip())
    text = re.sub(r"^(?:把|将)\s*", "", text).strip()
    return text.strip("「」\"' ")


def _clean_value(value: str) -> str:
    text = (value or "").strip().strip("「」\"' ")
    text = re.sub(r"[。!?！？]+$", "", text).strip()
    text = _PARTICLE_RE.sub("", text).strip()
    return text


def _parse_clauses(text: str) -> List[Tuple[str, str]]:
    clauses: List[Tuple[str, str]] = []
    for match in _CORRECTION_RE.finditer(text or ""):
        target = _clean_target(match.group("target"))
        value = _clean_value(match.group("value"))
        if target and value:
            clauses.append((target, value))
    return clauses


def _cn_to_int(token: str) -> Optional[int]:
    text = (token or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if text == "十":
        return 10
    if "十" in text:
        left, _, right = text.partition("十")
        tens = _CN_DIGIT.get(left, 1) if left else 1
        ones = _CN_DIGIT.get(right, 0) if right else 0
        return tens * 10 + ones
    return _CN_DIGIT.get(text)


# --------------------------------------------------------------------------- #
# 目标定位
# --------------------------------------------------------------------------- #
def _match_field(schema: Any, name: str) -> Optional[Any]:
    """把「手机号」这类口语称呼定位到顶层字段。"""
    name = (name or "").strip()
    if not name:
        return None
    fields = [f for f in schema.fields if getattr(f, "fillable", True) and f.type != "attachment"]
    for item in fields:
        if item.label == name:
            return item
    candidates = [item for item in fields if name in item.label or item.label in name]
    if len(candidates) == 1:
        return candidates[0]
    # 「手机号」在订单表单里叫「联系电话」：按字段类型兜底（只有一个 phone 字段才认）
    if any(word in name for word in ("手机", "电话", "联系方式")):
        phones = [item for item in fields if item.type == "phone"]
        if len(phones) == 1:
            return phones[0]
    return None


def _match_subfield(field_def: Any, name: str) -> Optional[Any]:
    name = re.sub(r"^的", "", (name or "").strip()).strip()
    if not name:
        return None
    items = list(getattr(field_def, "items", None) or [])
    for item in items:
        if item.label == name:
            return item
    candidates = [item for item in items if name in item.label or item.label in name]
    if len(candidates) == 1:
        return candidates[0]
    return None


def _find_array_field(schema: Any, filled: Dict[str, Any]) -> Optional[Any]:
    arrays = [
        f
        for f in schema.fields
        if f.type == "array" and isinstance(filled.get(f.prop), list) and filled.get(f.prop)
    ]
    if len(arrays) == 1:
        return arrays[0]
    if len(arrays) > 1:
        return None
    all_arrays = [f for f in schema.fields if f.type == "array"]
    return all_arrays[0] if len(all_arrays) == 1 else None


# --------------------------------------------------------------------------- #
# 值校验（和 /fill、/chat 同一个 validators）
# --------------------------------------------------------------------------- #
def _field_contract(field_def: Any) -> Dict[str, Any]:
    return {
        "type": field_def.type,
        "enum": list(field_def.enum or []),
        "maxLen": field_def.max_len,
        "pattern": field_def.pattern,
        "required": field_def.required,
    }


def _coerce_value(
    field_def: Any, raw: str, parent_value: Any, lookup: OptionLookup
) -> Tuple[bool, Any, Optional[str], str]:
    """返回 (ok, 规范化后的值, 显示名(可空), 驳回原因) —— 和 /fill 的判定保持同一套。"""
    if field_def.type in ("datasource", "dict"):
        from .fill_service import _resolve_option

        state, options, _too_many = _resolve_option(field_def, raw, parent_value, lookup)
        if state == "ok":
            return True, options[0].value, options[0].label, ""
        if state == "ambiguous":
            return (
                False,
                None,
                None,
                "在数据源中找到多个候选（%s），请说得更具体"
                % "、".join(item.label for item in options[:3]),
            )
        if state == "unavailable":
            return False, None, None, "数据源暂不可用，请手工选择"
        return False, None, None, "在数据源里没找到「%s」，请先新增或手工选择" % raw

    text = str(raw).strip()
    if field_def.type == "number":
        # 「8 吨」只取数字：数量/重量本来就是数字字段，量词不影响取值
        match = re.search(r"-?\d+(?:\.\d+)?", text)
        if match:
            text = match.group(0)
    ok, normalized, reason = validate_field(_field_contract(field_def), text)
    if ok:
        return True, normalized, None, ""
    return False, None, None, reason or "取值不合法"


# --------------------------------------------------------------------------- #
# 主入口
# --------------------------------------------------------------------------- #
@dataclass
class RevisionResult:
    """一次修正的结论。changes 是给前端做精确落表的指令。"""

    changes: List[Dict[str, Any]] = dc_field(default_factory=list)
    rejected: List[FieldIssue] = dc_field(default_factory=list)
    message: str = ""


def _describe(change: Dict[str, Any]) -> str:
    if change.get("kind") == "row":
        return "%s第 %d 行·%s → %s" % (
            change.get("label") or change.get("prop"),
            int(change.get("rowIndex", 0)) + 1,
            change.get("subLabel") or change.get("key"),
            change.get("display") if change.get("display") is not None else change.get("value"),
        )
    return "%s → %s" % (
        change.get("label") or change.get("prop"),
        change.get("display") if change.get("display") is not None else change.get("value"),
    )


def apply_revision(
    schema: Any,
    filled: Dict[str, Any],
    text: str,
    labels: Optional[Dict[str, str]] = None,
    lookup: Optional[OptionLookup] = None,
) -> RevisionResult:
    """对已回填结果执行一句修正指令。未命中任何目标时 changes 为空 + message 说明。"""
    labels = labels if labels is not None else {}
    lookup = lookup if lookup is not None else get_lookup()
    clauses = _parse_clauses(text)
    if not clauses:
        return RevisionResult(
            message="没听懂要改哪一项。请说「<字段名>改成<新值>」，如「手机号改成 13900002222」"
        )

    result = RevisionResult()
    for target, value in clauses:
        ordinal = _ORD_RE.match(target)
        if ordinal and _cn_to_int(ordinal.group(1)) is not None:
            number = _cn_to_int(ordinal.group(1))
            rest = ordinal.group(2).strip()
            array_field = _find_array_field(schema, filled)
            sub = _match_subfield(array_field, rest) if array_field is not None else None
            if array_field is None or sub is None:
                result.rejected.append(
                    FieldIssue(
                        field=target,
                        label=target,
                        value=value,
                        reason="明细行里没找到这个要改的列，请说「第几笔 + 列名」，如「第二笔数量改成 8」",
                    )
                )
                continue
            rows = filled.get(array_field.prop)
            index = int(number) - 1
            if not isinstance(rows, list) or index < 0 or index >= len(rows):
                result.rejected.append(
                    FieldIssue(
                        field=array_field.prop,
                        label=array_field.label,
                        value=value,
                        reason="明细只有 %d 行，没有第 %d 笔" % (len(rows) if isinstance(rows, list) else 0, number),
                    )
                )
                continue
            ok, normalized, display, reason = _coerce_value(sub, value, None, lookup)
            if not ok:
                result.rejected.append(
                    FieldIssue(
                        field="%s[%d].%s" % (array_field.prop, number, sub.prop),
                        label="%s第 %d 行·%s" % (array_field.label, number, sub.label),
                        value=value,
                        reason=reason,
                    )
                )
                continue
            new_rows = [dict(row) for row in rows]
            new_rows[index][sub.prop] = normalized
            filled[array_field.prop] = new_rows
            if display:
                labels["%s[%d].%s" % (array_field.prop, number, sub.prop)] = display
            result.changes.append(
                {
                    "kind": "row",
                    "prop": array_field.prop,
                    "label": array_field.label,
                    "subLabel": sub.label,
                    "key": sub.prop,
                    "rowIndex": index,
                    "value": normalized,
                    "display": display,
                }
            )
            continue

        field_def = _match_field(schema, target)
        if field_def is None:
            result.rejected.append(
                FieldIssue(
                    field=target,
                    label=target,
                    value=value,
                    reason="没找到叫「%s」的字段，请用表单上的字段名" % target,
                )
            )
            continue
        if field_def.type == "array":
            result.rejected.append(
                FieldIssue(
                    field=field_def.prop,
                    label=field_def.label,
                    value=value,
                    reason="明细行请说「第几笔 + 列名」，如「第二笔数量改成 8 吨」",
                )
            )
            continue
        ok, normalized, display, reason = _coerce_value(
            field_def, value, filled.get(getattr(field_def, "parent", None)), lookup
        )
        if not ok:
            result.rejected.append(
                FieldIssue(
                    field=field_def.prop,
                    label=field_def.label,
                    value=value,
                    reason=reason,
                )
            )
            continue
        filled[field_def.prop] = normalized
        if display:
            labels[field_def.prop] = display
        result.changes.append(
            {
                "kind": "field",
                "prop": field_def.prop,
                "label": field_def.label,
                "value": normalized,
                "display": display,
            }
        )

    if result.changes:
        result.message = "已更新 %d 项：%s" % (
            len(result.changes),
            "、".join(_describe(item) for item in result.changes),
        )
    elif result.rejected:
        result.message = "没有改成：%s" % "；".join(
            item.reason or "不合法" for item in result.rejected
        )
    return result
