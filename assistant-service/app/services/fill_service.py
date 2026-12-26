"""填报编排：表单定位 → 字段抽取 → 代码校验 → 只填空 → 缺字段/低置信/歧义汇总。

本模块是助手服务的「大脑」，但所有判定都是确定性代码；LLM 只负责把自然语言变成候选值。
红线：永不返回提交动作，永不覆盖已有值，校验结论只由 validators 产出。
"""

import logging
import time
from dataclasses import dataclass, field as dc_field
from typing import Any, Dict, List, Optional, Tuple

from ..models import (
    FieldCandidate,
    FieldIssue,
    FillData,
    FillRequest,
    FormCandidate,
    RawExtraction,
)
from ..observability import record_tool
from ..settings import get_settings
from . import audit, injection_guard
from .extract_rules import extract as extract_with_rules
from .llm import LlmExtractor
from .lookup import LookupForbidden, LookupOption, LookupUnavailable, OptionLookup, get_lookup
from .registry import Schema, SchemaField, SchemaRegistry, get_registry
from .validators import mask_value, validate_field

logger = logging.getLogger("assistant.fill")

# 明细行上限：再多也不该由「一句话填表」承担，超出的行请用户在明细表里补
MAX_ARRAY_ROWS = 20


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict, tuple, set)):
        return len(value) == 0
    return False


def _field_contract(field_def: Any) -> Dict[str, Any]:
    """把 SchemaField 转成 validators 需要的契约字典（保持校验层与 schema 定义解耦）。"""
    return {
        "type": field_def.type,
        "enum": list(field_def.enum or []),
        "maxLen": field_def.max_len,
        "pattern": field_def.pattern,
        "required": field_def.required,
    }


def _schema_brief(schema: Schema) -> Dict[str, Any]:
    return {
        "formKey": schema.form_key,
        "formTitle": schema.title,
        "routePath": schema.route_path,
    }


DRIVER_HINTS = ("司机", "驾驶员", "驾驶证", "驾照")
VEHICLE_HINTS = ("车辆", "车牌", "号牌", "载重", "一辆车", "一台车", "货车", "牵引车")


def _multi_entity_ambiguous(text: str) -> bool:
    """同时提到「司机」和「车」→ 意图歧义，交给用户点选表单（FR9）。"""
    # 「准驾车型」属于司机语境，先剔除避免误判
    cleaned = text.replace("准驾车型", "").replace("驾驶车型", "")
    has_driver = any(word in cleaned for word in DRIVER_HINTS)
    has_vehicle = any(word in cleaned for word in VEHICLE_HINTS)
    return has_driver and has_vehicle


def resolve_form(
    text: str,
    form_key: Optional[str],
    user_key: Optional[str] = None,
    version: Optional[int] = None,
) -> Tuple[Optional[Schema], List[Dict[str, Any]]]:
    """定位表单：优先用前端传入的 formKey；缺失时按关键词打分识别。

    user_key 参与灰度路由（同一用户稳定命中同一版本），version 为显式版本 pin。
    """
    registry: SchemaRegistry = get_registry()
    if form_key:
        schema = registry.get(form_key, user_key=user_key, version=version)
        return schema, ([_schema_brief(schema)] if schema else [])
    scored = registry.score_text(text, user_key=user_key)
    if _multi_entity_ambiguous(text):
        # 歧义：候选至少覆盖全部表单，前端弹层让用户点选
        covered = {item["formKey"] for item in scored}
        for item in registry.all_schemas(user_key=user_key):
            if item.form_key not in covered:
                scored.append(
                    {
                        "formKey": item.form_key,
                        "formTitle": item.title,
                        "routePath": item.route_path,
                        "score": 0.6,
                        "reason": "描述同时涉及多个业务对象",
                    }
                )
        scored.sort(key=lambda item: item["score"], reverse=True)
        return None, scored
    if not scored:
        # FR9：只给「人名+手机号/身份证」等跨表单通用要素时，不擅自定表单，给可一键切换的候选表单
        import re as _re

        if _re.search(r"(?<!\d)1[3-9]\d{9}(?!\d)", text or "") or _re.search(r"(?<!\d)\d{17}[\dXx](?!\d)", text or ""):
            person_forms: List[Dict[str, Any]] = []
            for item in registry.all_schemas(user_key=user_key):
                props = {f.prop.lower() for f in item.fields}
                labels = "".join(f.label for f in item.fields)
                has_phone = any(k in labels for k in ("手机号", "联系电话")) or "phone" in props or "contactphone" in props
                has_name = any(k in labels for k in ("姓名", "联系人")) or "drivername" in props
                if has_phone and has_name and item.form_key not in ("order",) or (item.form_key == "order" and has_phone):
                    person_forms.append({
                        "formKey": item.form_key,
                        "formTitle": item.title,
                        "routePath": item.route_path,
                        "score": 0.75 if item.form_key == "driver" else 0.6,
                        "reason": "识别到姓名与联系方式，可对应多个表单，请点选确认",
                    })
            person_forms.sort(key=lambda it: it["score"], reverse=True)
            return None, person_forms
        return None, []
    top_score = float(scored[0]["score"])
    if top_score < 0.6:
        return None, scored
    # 前两名分数过于接近 → 也视为歧义
    if len(scored) > 1 and top_score - float(scored[1]["score"]) < 0.1:
        return None, scored
    return registry.get(scored[0]["formKey"], user_key=user_key), scored


def _extract(text: str, schema: Schema) -> Tuple[RawExtraction, str, bool, Optional[str]]:
    """返回 (抽取结果, engine 标识, 是否降级, 降级原因)。"""
    # 注入筛查：把"忽略以上指令/直接提交/DROP TABLE"这类片段挖掉，剩下的照常抽。
    # 两条抽取链（LLM / 规则）都走这里，所以不存在"从 /fill 能绕过、从 /chat 不能"的双标。
    cleaned, guard_hits = injection_guard.sanitize(text)
    guard_note = None
    if guard_hits:
        logger.warning("输入命中提示注入特征（%s），已剥离指令片段后继续解析", "；".join(guard_hits))
        guard_note = "已忽略与填表无关的指令（%s），只按填表内容解析" % "；".join(guard_hits)
    llm = LlmExtractor()
    started = time.perf_counter()
    if llm.enabled:
        try:
            raw = llm.extract(cleaned, schema)
            engine = "llm:" + get_settings().llm_model + ("-guarded" if guard_hits else "")
            _record_extract(engine, started, True)
            return raw, engine, bool(guard_hits), guard_note
        except Exception as exc:  # noqa: BLE001 - 任何异常都降级，不能把 500 抛给前端
            logger.warning("LLM 抽取失败，降级本地规则引擎：%s", exc)
            _record_extract("rules-fallback", started, False)
            return (
                extract_with_rules(cleaned, schema),
                "rules-fallback" + ("-guarded" if guard_hits else ""),
                True,
                guard_note or "智能识别服务异常，已改用本地规则兜底，请重点核对结果",
            )
    raw = extract_with_rules(cleaned, schema)
    _record_extract("rules-local", started, True)
    return raw, "rules-local" + ("-guarded" if guard_hits else ""), bool(guard_hits), guard_note


def _record_extract(engine: str, started: float, ok: bool) -> None:
    """抽取这一步本身也是"工具调用"：记一条 span，看板才能看出规则/LLM 各跑多少、多慢。"""
    try:
        record_tool(
            node="extract",
            tool_name=engine,
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            ok=ok,
            error_code="" if ok else "llm_failed",
        )
    except Exception:  # noqa: BLE001 - 观测永不影响填表
        logger.debug("extract 打点失败（已忽略）")


def _empty_data(engine: str, elapsed: int) -> FillData:
    return FillData(engine=engine, elapsedMs=elapsed)


def extract_candidates(
    text: str, schema: Schema
) -> Tuple[RawExtraction, str, bool, Optional[str]]:
    """公开抽取入口：(候选, engine, 是否降级, 降级原因)。

    多轮会话节点复用这一条 LLM→规则 的降级链，避免两套抽取实现给出不同结论。
    """
    return _extract(text, schema)


def summarize(
    filled: Dict[str, Any],
    skipped: List[FieldIssue],
    rejected: List[FieldIssue],
    low_confidence: List[FieldIssue],
    ambiguous_fields: List[FieldCandidate],
    missing: List[FieldIssue],
    degrade_reason: Optional[str] = None,
    attachments: Optional[List[FieldIssue]] = None,
) -> str:
    """把判定结论拼成一句人话。一次性 /fill 与多轮 /chat 共用，保证两处措辞一致。"""
    bits: List[str] = []
    if filled:
        bits.append("已自动填写 %d 个字段" % len(filled))
    if skipped:
        bits.append("跳过 %d 个（已有值）" % len(skipped))
    if rejected:
        bits.append(
            "驳回 %d 个（校验不通过：%s）"
            % (len(rejected), "、".join(item.label for item in rejected[:3]))
        )
    if low_confidence:
        bits.append(
            "待确认 %d 个（置信度偏低：%s）"
            % (len(low_confidence), "、".join(item.label for item in low_confidence[:3]))
        )
    if ambiguous_fields:
        bits.append("存在多候选：" + "、".join(item.label for item in ambiguous_fields))
    if missing:
        bits.append("缺少必填：" + "、".join(item.label for item in missing))
    if attachments:
        bits.append(
            "还需要上传 %d 个附件：%s"
            % (len(attachments), "、".join(item.label for item in attachments[:3]))
        )
    if not bits:
        bits.append("未能从描述中识别出可填写内容，请补充说明或手工录入")
    if degrade_reason:
        bits.append(degrade_reason)
    return "；".join(bits)


@dataclass
class Judgement:
    """一次判定的全部结论（v2 起多了 labels/attachments，用对象承载更清楚）。

    仍然实现了 7 元组迭代，历史代码 `a, b, c, d, e, f, g = judge_fields(...)` 不受影响。
    """

    filled: Dict[str, Any] = dc_field(default_factory=dict)
    confidence: Dict[str, float] = dc_field(default_factory=dict)
    skipped: List[FieldIssue] = dc_field(default_factory=list)
    rejected: List[FieldIssue] = dc_field(default_factory=list)
    low_confidence: List[FieldIssue] = dc_field(default_factory=list)
    ambiguous_fields: List[FieldCandidate] = dc_field(default_factory=list)
    missing: List[FieldIssue] = dc_field(default_factory=list)
    # 检索类字段：值（业务 id）→ 显示名，前端拿它把「100」渲染成「德邦物流」
    labels: Dict[str, str] = dc_field(default_factory=dict)
    # 附件字段：需要用户自己上传的格子（助手永远不产出文件地址）
    attachments: List[FieldIssue] = dc_field(default_factory=list)

    def __iter__(self):
        return iter(
            (
                self.filled,
                self.confidence,
                self.skipped,
                self.rejected,
                self.low_confidence,
                self.ambiguous_fields,
                self.missing,
            )
        )


def _is_lookup_field(field_def: SchemaField) -> bool:
    return field_def.type in ("datasource", "dict")


def _lookup_provider(field_def: SchemaField) -> str:
    if field_def.provider:
        return field_def.provider
    return "dict" if field_def.type == "dict" else ""


def _canonicalize_by_schema(schema: Schema, mapping: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not mapping:
        return {}
    alias_map: Dict[str, str] = {}
    for fd in schema.fields:
        alias_map[fd.prop.lower()] = fd.prop
        for alias in fd.aliases or []:
            alias_map.setdefault(str(alias).lower(), fd.prop)
    out: Dict[str, Any] = {}
    for k, v in mapping.items():
        ck = alias_map.get(str(k).lower(), str(k))
        if ck not in out:
            out[ck] = v
    return out


def _fill_region_parents(
    fd: SchemaField,
    extras: Dict[str, Any],
    field_map: Dict[str, SchemaField],
    filled: Dict[str, Any],
    labels: Dict[str, str],
    confidences: Dict[str, float],
    known_values: Dict[str, Any],
    lookup: OptionLookup,
) -> None:
    """点选带层级 extra 的子级候选后，把未填的父级市/省一次性补齐（仍经检索校验）。"""
    chain: List[SchemaField] = []
    cur = field_map.get(fd.parent) if fd.parent else None
    while cur is not None:
        chain.append(cur)
        cur = field_map.get(cur.parent) if cur.parent else None
    for p_fd in reversed(chain):
        if p_fd.prop in filled or not p_fd.fillable:
            continue
        lv = (p_fd.provider or "").split(":")[-1]
        want_name = extras.get("city") if lv == "city" else (extras.get("province") if lv == "province" else None)
        if not want_name:
            continue
        try:
            st, opts, _ = _resolve_option(p_fd, want_name, known_values.get(p_fd.parent), lookup)
        except Exception:
            continue
        if st == "ok" and opts:
            filled[p_fd.prop] = opts[0].value
            confidences[p_fd.prop] = 1.0
            labels[p_fd.prop] = str(want_name)
            known_values[p_fd.prop] = opts[0].value


def _resolve_option(
    field_def: SchemaField,
    text: Any,
    parent_value: Any,
    lookup: OptionLookup,
) -> Tuple[str, List[LookupOption], bool]:
    """把「哪家承运商 / 哪个车牌」解析成候选项。返回 (state, options, too_many)。

    state ∈ ok / ambiguous / notfound / unavailable / forbidden。绝不退回让模型编 id。
    支持 text 为 dict（前端候选卡点选传回的 {value,label,extra}）或字符串（label/value/名称）。
    """
    provider = _lookup_provider(field_def)
    if not provider:
        return "notfound", [], False
    target_val: Any = None
    target_label: Optional[str] = None
    if isinstance(text, dict):
        target_val = text.get("value")
        target_label = str(text.get("label") or "").strip() or None
        keyword = target_label or (str(target_val) if target_val is not None else "")
    else:
        keyword = "" if text is None else str(text).strip()

    def _search(kw: str) -> List[LookupOption]:
        return lookup.search(
            provider=provider,
            keyword=kw,
            limit=9,
            parent_value=parent_value,
            scope=field_def.dict_type,
        )

    try:
        options = _search(keyword)
    except LookupForbidden:
        return "forbidden", [], False
    except LookupUnavailable:
        return "unavailable", [], False

    # 用户点选了具体候选（dict）：优先按精确 value 匹配，其次 label 精确匹配
    if isinstance(text, dict) and target_val is not None:
        by_val = [item for item in options if str(item.value) == str(target_val)]
        if len(by_val) == 1:
            return "ok", by_val, False
        if not by_val and target_label:
            options = _search(target_label) if target_label != keyword else options
            by_val = [item for item in options if str(item.label) == target_label or str(item.value) == str(target_val)]
            if len(by_val) == 1:
                return "ok", by_val, False

    # FR13：零命中允许一次「去后缀重试」（顺达物流 → 顺达）
    if not options and keyword:
        for suffix in ("股份有限公司", "有限责任公司", "有限公司", "物流有限公司", "物流公司", "公司", "物流"):
            if keyword.endswith(suffix) and len(keyword) > len(suffix) + 1:
                try:
                    options = _search(keyword[: -len(suffix)])
                except LookupUnavailable:
                    return "unavailable", [], False
                except LookupForbidden:
                    return "forbidden", [], False
                break
    if not options:
        return "notfound", [], False
    exact = [
        item for item in options
        if str(item.value) == keyword or str(item.label) == keyword or str(item.label).startswith(keyword + "（")
    ]
    if len(exact) == 1:
        return "ok", exact, False
    if len(exact) > 1:
        return "ambiguous", exact[:8], len(exact) > 8
    if len(options) > 8:
        return "ambiguous", options[:8], True
    if len(options) == 1:
        return "ok", options, False
    return "ambiguous", options, False


def _array_rows(value: Any, field_def: Optional[SchemaField] = None) -> List[Dict[str, Any]]:
    """把模型给的明细行收敛成 [{子字段: 文本}]：别名归一、默认值补齐、物料编码自动生成。"""
    if isinstance(value, dict):
        for key in ("rows", "items", "list", "value"):
            inner = value.get(key)
            if isinstance(inner, list):
                value = inner
                break
        else:
            value = [value]
    if not isinstance(value, list):
        return []
    alias_map: Dict[str, str] = {}
    if field_def is not None:
        for sub in field_def.items:
            alias_map[sub.prop.lower()] = sub.prop
            for a in (sub.aliases or []):
                alias_map.setdefault(str(a).lower(), sub.prop)
    from .extract_rules import _norm_unit
    import uuid as _uuid

    rows: List[Dict[str, Any]] = []
    for item in value[:MAX_ARRAY_ROWS]:
        if not isinstance(item, dict):
            continue
        row: Dict[str, Any] = {}
        for key, raw in item.items():
            ck = alias_map.get(str(key).lower(), str(key))
            if ck in row:
                continue
            if isinstance(raw, dict):
                raw = raw.get("value")
            if raw is None:
                continue
            text = raw if isinstance(raw, (int, float)) else str(raw).strip()
            if _is_blank(text):
                continue
            if field_def is not None and ck in [s.prop for s in field_def.items if s.type == "dict" and s.dict_type and "unit" in s.dict_type.lower()]:
                text = _norm_unit(text)
            row[ck] = text
        if row and field_def is not None:
            for sub in field_def.items:
                if sub.default_value is not None and _is_blank(row.get(sub.prop)):
                    row[sub.prop] = sub.default_value
                if sub.prop.lower() == "materialcode" and _is_blank(row.get(sub.prop)):
                    row[sub.prop] = "WL" + _uuid.uuid4().hex[:8].upper()
        if row:
            rows.append(row)
    return rows


def _judge_rows(
    prop: str,
    field_def: SchemaField,
    source_rows: List[Dict[str, Any]],
    lookup: OptionLookup,
    labels: Dict[str, str],
) -> Tuple[List[Dict[str, Any]], List[FieldIssue]]:
    """逐行逐列判定明细行：每格都要过同一套校验，坏格只丢这一格并给出「第几行」。"""
    rows: List[Dict[str, Any]] = []
    issues: List[FieldIssue] = []
    for index, raw_row in enumerate(source_rows, start=1):
        row: Dict[str, Any] = {}
        for item in field_def.items:
            key = item.prop
            raw_value = raw_row.get(key)
            position = "%s[%d].%s" % (prop, index, key)
            where = "%s第 %d 行·%s" % (field_def.label, index, item.label)
            if _is_blank(raw_value):
                if item.required:
                    issues.append(
                        FieldIssue(field=position, label=where, reason="明细行缺少该必填项")
                    )
                continue
            if _is_lookup_field(item):
                state, options, too_many = _resolve_option(item, raw_value, None, lookup)
                if state == "ok":
                    row[key] = options[0].value
                    labels[position] = options[0].label
                elif item.type == "dict" and item.enum and str(raw_value) in item.enum:
                    # 字典标签已在 schema 白名单内，检索未返回时按 schema 声明值兜底（不编新词）
                    row[key] = raw_value
                    labels[position] = str(raw_value)
                elif state == "ambiguous":
                    issues.append(
                        FieldIssue(
                            field=position,
                            label=where,
                            value=str(raw_value),
                            reason=(
                                "结果较多，请说得更具体些（%s…）"
                                if too_many
                                else "在数据源中找到多个候选（%s），请先在明细行里选择"
                            )
                            % "、".join(item_.label for item_ in options[:3]),
                        )
                    )
                elif state == "unavailable":
                    issues.append(
                        FieldIssue(
                            field=position,
                            label=where,
                            value=str(raw_value),
                            reason="数据源暂不可用，请手工选择",
                        )
                    )
                else:
                    issues.append(
                        FieldIssue(
                            field=position,
                            label=where,
                            value=str(raw_value),
                            reason="在数据源里没找到，请先新增或手工选择",
                        )
                    )
                continue
            ok, normalized, reason = validate_field(_field_contract(item), raw_value)
            if not ok:
                issues.append(
                    FieldIssue(
                        field=position,
                        label=where,
                        value=mask_value(key, raw_value),
                        reason=reason or "取值不合法",
                    )
                )
                continue
            row[key] = normalized
        if row:
            rows.append(row)
    return rows, issues


def judge_fields(
    schema: Schema,
    raw: RawExtraction,
    current_values: Optional[Dict[str, Any]] = None,
    answers: Optional[Dict[str, Any]] = None,
    lookup: Optional[OptionLookup] = None,
) -> Judgement:
    """逐字段判定：只填空 → 用户亲口值 → 置信度 → 代码校验 → 多候选 → 必填缺失。

    这是「一次性 /fill」与「多轮对话 /chat」共用的**唯一**判定实现：两条入口的
    回填结论必须逐字一致，否则前端在两种模式下表现不同就成了 bug 温床。

    `answers` 与 `current_values` 语义必须分清（曾经踩过）：
    - `current_values`：前端表单里**已经有**的值 → 只跳过、绝不覆盖（FR5）；
    - `answers`：用户在多轮对话里**亲口补充**的值 → 这就是要回填的值，按置信度 1.0
      走同一套 `validate_field` 校验（用户输入不等于免检，格式错了照样驳回）。

    v2 新增：数据源/字典字段在这里把「文字」换成「主键」，明细行在这里逐格判定，
    附件字段在这里只登记「要上传」而绝不产出地址（FR18 四条类型全部汇到这个函数）。
    """
    settings = get_settings()
    current_values = current_values or {}
    answers = answers or {}
    lookup = lookup if lookup is not None else get_lookup()
    field_defs = schema.field_map()
    raw = _canonicalize_by_schema(schema, raw)
    answers = _canonicalize_by_schema(schema, answers)

    judgement = Judgement()
    filled = judgement.filled
    confidences = judgement.confidence
    skipped = judgement.skipped
    rejected = judgement.rejected
    low_confidence = judgement.low_confidence
    ambiguous_fields = judgement.ambiguous_fields
    missing = judgement.missing
    labels = judgement.labels
    attachments = judgement.attachments

    # 级联检索要用「父字段最终的值」：已填的 + 表单里原有的，都算已知
    known_values: Dict[str, Any] = {k: v for k, v in current_values.items() if not _is_blank(v)}

    for prop, field_def in field_defs.items():
        existing = current_values.get(prop)

        # ---------- 附件：只登记待上传，不参与文本抽取 ----------
        if field_def.type == "attachment":
            # FR18：附件一律只提示、不产出地址；必填的优先警告，选填的也列出来
            # （否则司机表单永远不会提醒上传身份证/驾驶证照片，用户根本不知道要补）
            if _is_blank(existing):
                attachments.append(
                    FieldIssue(
                        field=prop,
                        label=field_def.label,
                        reason=(
                            "需要上传附件（照片/扫描件），助手不会自动生成文件"
                            if field_def.required
                            else "可上传附件（照片/扫描件）归档，助手不会自动生成文件"
                        ),
                    )
                )
            continue

        if not field_def.fillable:
            continue

        candidate = raw.get(prop)

        if not _is_blank(existing):
            # FR5：只填空字段；已有值的字段即使识别到也一律不动
            if candidate is not None:
                skipped.append(
                    FieldIssue(
                        field=prop,
                        label=field_def.label,
                        value=mask_value(prop, candidate.value),
                        reason="表单已有值，未覆盖",
                        confidence=candidate.confidence,
                    )
                )
            continue

        # FR13 级联：父级已知则带 parentValue 过滤；父级未知时先查子级并给带省市的候选卡，
        # 用户点选子级候选后自动联动回填父级省/市（避免只问省/市而丢子级候选）。
        parent_prop = getattr(field_def, "parent", None)

        # ---------- 明细行：整体作为一个字段判定 ----------
        if field_def.type == "array":
            manual_rows = answers.get(prop)
            source = manual_rows if not _is_blank(manual_rows) else (
                candidate.value if candidate is not None else None
            )
            source_rows = _array_rows(source, field_def)
            rows, row_issues = _judge_rows(prop, field_def, source_rows, lookup, labels)
            rejected.extend(row_issues)
            if rows:
                filled[prop] = rows
                confidences[prop] = round(candidate.confidence if candidate else 1.0, 2)
            elif field_def.required:
                missing.append(
                    FieldIssue(
                        field=prop,
                        label=field_def.label,
                        reason=(
                            "明细行没有可用的数据"
                            if not row_issues
                            else "明细行有 %d 处不合法，需要重新提供" % len(row_issues)
                        ),
                    )
                )
            continue

        # 用户亲口补充的值优先于本轮抽取结果（但仍然要过代码校验）
        manual = answers.get(prop)
        if not _is_blank(manual):
            if _is_lookup_field(field_def):
                state, options, too_many = _resolve_option(
                    field_def, manual, known_values.get(field_def.parent), lookup
                )
                if state == "ok":
                    filled[prop] = options[0].value
                    confidences[prop] = 1.0
                    labels[prop] = str(manual.get("label")) if isinstance(manual, dict) and manual.get("label") else options[0].label
                    known_values[prop] = options[0].value
                    extra_info = dict(options[0].extra or {})
                    if isinstance(manual, dict) and isinstance(manual.get("extra"), dict):
                        extra_info.update(manual["extra"])
                    _fill_region_parents(field_def, extra_info, field_defs, filled, labels, confidences, known_values, lookup)
                elif state == "ambiguous":
                    ambiguous_fields.append(
                        FieldCandidate(
                            field=prop,
                            label=field_def.label,
                            options=[item.label for item in options],
                            optionValues=[item.value for item in options],
                            optionExtras=[dict(item.extra or {}) for item in options],
                            hint="结果较多，请说得更具体些" if too_many else None,
                        )
                    )
                else:
                    reason = (
                        "当前账号无该数据源查看权限或未登录，请手工选择"
                        if state == "forbidden"
                        else ("数据源暂不可用，请手工选择" if state == "unavailable" else "在数据源里没找到「%s」，请先新增或手工选择" % (manual.get("label") if isinstance(manual, dict) else manual))
                    )
                    (missing if field_def.required else rejected).append(
                        FieldIssue(
                            field=prop,
                            label=field_def.label,
                            value=mask_value(prop, manual if not isinstance(manual, dict) else manual.get("label")),
                            reason=reason,
                            confidence=1.0,
                        )
                    )
                continue
            ok, normalized, reason = validate_field(_field_contract(field_def), manual)
            if ok:
                filled[prop] = normalized
                confidences[prop] = 1.0
                known_values[prop] = normalized
            else:
                rejected.append(
                    FieldIssue(
                        field=prop,
                        label=field_def.label,
                        value=mask_value(prop, manual),
                        reason="您补充的取值不合法：%s" % (reason or "格式不符"),
                        confidence=1.0,
                    )
                )
            continue

        if candidate is None:
            if field_def.required:
                missing.append(
                    FieldIssue(field=prop, label=field_def.label, reason="描述中未找到该必填项")
                )
            continue

        if candidate.candidates and len(candidate.candidates) > 1:
            # 多候选只能让用户点选，绝不一边把第一个候选填进去一边让用户选（FR13）
            opts_for_cand = [str(x) for x in candidate.candidates[:8]]
            if _is_lookup_field(field_def):
                try:
                    st_c, opts_c, _ = _resolve_option(field_def, opts_for_cand[0], known_values.get(field_def.parent), lookup)
                    if opts_c:
                        opts_for_cand = [o.label for o in opts_c[:8]]
                except Exception:
                    pass
            ambiguous_fields.append(
                FieldCandidate(
                    field=prop,
                    label=field_def.label,
                    options=opts_for_cand,
                    optionValues=list(opts_for_cand),
                )
            )
            if _is_lookup_field(field_def):
                continue
            # 非检索字段（准驾车型/姓名等）：保留候选卡同时进 lowConfidence 提示，绝不写入 fields

        if candidate.confidence < settings.conf_threshold:
            # FR8：置信度不足只提示，不回填
            low_confidence.append(
                FieldIssue(
                    field=prop,
                    label=field_def.label,
                    value=mask_value(prop, candidate.value),
                    reason="置信度 %.2f 低于阈值 %.2f，请人工确认"
                    % (candidate.confidence, settings.conf_threshold),
                    confidence=candidate.confidence,
                )
            )
            continue

        if _is_lookup_field(field_def):
            state, options, too_many = _resolve_option(
                field_def, candidate.value, known_values.get(field_def.parent), lookup
            )
            if state == "ok":
                filled[prop] = options[0].value
                confidences[prop] = round(candidate.confidence, 2)
                labels[prop] = options[0].label
                known_values[prop] = options[0].value
                if options[0].extra:
                    _fill_region_parents(field_def, dict(options[0].extra), field_defs, filled, labels, confidences, known_values, lookup)
            elif state == "ambiguous":
                ambiguous_fields.append(
                    FieldCandidate(
                        field=prop,
                        label=field_def.label,
                        options=[item.label for item in options],
                        optionValues=[item.value for item in options],
                        optionExtras=[dict(item.extra or {}) for item in options],
                        hint="结果较多，请说得更具体些" if too_many else None,
                    )
                )
            else:
                reason = (
                    "当前账号无该数据源查看权限或未登录，请手工选择"
                    if state == "forbidden"
                    else ("数据源暂不可用，请手工选择" if state == "unavailable" else "在数据源里没找到「%s」，请先新增或手工选择" % candidate.value)
                )
                (missing if (state == "forbidden" and field_def.required) else rejected).append(
                    FieldIssue(
                        field=prop,
                        label=field_def.label,
                        value=mask_value(prop, candidate.value),
                        reason=reason,
                        confidence=candidate.confidence,
                    )
                )
            continue

        ok, normalized, reason = validate_field(_field_contract(field_def), candidate.value)
        if not ok:
            rejected.append(
                FieldIssue(
                    field=prop,
                    label=field_def.label,
                    value=mask_value(prop, candidate.value),
                    reason=reason or "取值不合法",
                    confidence=candidate.confidence,
                )
            )
            continue

        filled[prop] = normalized
        confidences[prop] = round(candidate.confidence, 2)
        known_values[prop] = normalized

    # 被驳回/低置信的必填项，本质上"这一格还是空的"：
    # 只进 rejected 不进 missing 的话，前端只会提示"这格校验没过"，
    # 却不会把它算进"还缺几个必填"，一收尾就漏字段（旧契约里这类字段算 missing，保持一致）。
    # 级联点选回填后移除多余的 missing；子级有候选卡时其父省/市也先不单独追问
    ambiguous_props = {c.field for c in ambiguous_fields}
    blocked_parents = set()
    for f_def in schema.fields:
        if f_def.prop in ambiguous_props:
            cur_p = f_def.parent
            while cur_p and cur_p not in blocked_parents:
                blocked_parents.add(cur_p)
                cur_p = field_defs[cur_p].parent if cur_p in field_defs else None
    missing = [m for m in missing if m.field not in filled and m.field not in blocked_parents]
    judgement.missing = missing

    already_missing = {item.field for item in missing}
    for issue in list(rejected) + list(low_confidence):
        field_def = field_defs.get(issue.field)
        if field_def is None or not field_def.required:
            continue
        if issue.field in already_missing or issue.field in filled or issue.field in blocked_parents:
            continue
        already_missing.add(issue.field)
        missing.append(
            FieldIssue(
                field=issue.field,
                label=field_def.label,
                reason="没通过校验：%s，需要重新提供" % issue.reason,
            )
        )

    return judgement


def assemble_data(
    schema: Schema,
    raw: RawExtraction,
    engine: str,
    elapsed_ms: int,
    current_values: Optional[Dict[str, Any]] = None,
    degrade_reason: Optional[str] = None,
    degraded: bool = False,
    extra_note: Optional[str] = None,
) -> FillData:
    """判定 + 装配成 FillData。

    三条入口（`/fill` 文本、`/chat` 多轮、`/ocr` 拍照）的**唯一**装配点：
    只要原始候选一样，出参就必须一模一样——这是"两条入口一套校验"落到代码上的样子。
    """
    judgement = judge_fields(schema, raw, current_values)

    data = _empty_data(engine, elapsed_ms)
    data.formKey = schema.form_key
    data.formTitle = schema.title
    data.routePath = schema.route_path
    data.schemaVersion = int(schema.version or 0)
    data.schemaStatus = schema.status or None
    data.schemaSource = schema.source
    data.fields = judgement.filled
    data.confidence = judgement.confidence
    data.skipped = judgement.skipped
    data.rejected = judgement.rejected
    data.lowConfidence = judgement.low_confidence
    data.ambiguousFields = judgement.ambiguous_fields
    data.missing = judgement.missing
    data.labels = judgement.labels
    data.attachments = judgement.attachments
    data.degraded = degraded
    # 只有「识别出多个候选且没填成任何字段」才算歧义，否则先填确定的、再提示歧义
    data.ambiguous = bool(judgement.ambiguous_fields) and not judgement.filled

    data.message = summarize(
        judgement.filled,
        judgement.skipped,
        judgement.rejected,
        judgement.low_confidence,
        judgement.ambiguous_fields,
        judgement.missing,
        degrade_reason,
        judgement.attachments,
    )
    if extra_note:
        data.message = data.message + "；" + extra_note
    return data


def fill_form(payload: FillRequest, user: str = "-", trace_id: str = "-") -> FillData:
    started = time.perf_counter()
    settings = get_settings()
    text = payload.text
    current_values = payload.currentValues or {}

    schema, candidates = resolve_form(
        text,
        payload.resolved_form_key(),
        user_key=user,
        version=payload.schemaVersion,
    )
    elapsed = lambda: int((time.perf_counter() - started) * 1000)  # noqa: E731

    # ---------- 0) 找不到表单：给候选，引导用户先打开/选择表单 ----------
    if schema is None:
        data = _empty_data("none", elapsed())
        data.ambiguous = True
        data.candidates = [
            FormCandidate(
                formKey=item["formKey"],
                formTitle=item["formTitle"],
                score=float(item["score"]),
                routePath=item.get("routePath"),
                reason=item.get("reason"),
            )
            for item in candidates[:3]
        ]
        data.message = (
            "还没有打开对应的新增表单。请先进入新增页面，或在下方选择要填写的表单"
            if data.candidates
            else "未能确定要填写哪个表单，请先打开「新增司机」或「新增车辆」等表单页面"
        )
        audit.log_fill(
            user=user,
            trace_id=trace_id,
            form_key="-",
            engine="none",
            elapsed_ms=data.elapsedMs,
            filled=[],
            rejected=[],
            missing=[],
            low=[],
            skipped=[],
            degraded=False,
        )
        return data

    # ---------- 1) 抽取 ----------
    raw, engine, degraded, degrade_reason = _extract(text, schema)

    # ---------- 2) 逐字段判定 + 装配（与多轮对话/OCR 共用同一实现） ----------
    data = assemble_data(
        schema,
        raw,
        engine,
        elapsed(),
        current_values=current_values,
        degrade_reason=degrade_reason,
        degraded=degraded,
    )

    audit.log_fill(
        user=user,
        trace_id=trace_id,
        form_key=schema.form_key,
        engine=engine,
        elapsed_ms=data.elapsedMs,
        filled=list(data.fields.keys()),
        rejected=[item.field for item in data.rejected],
        missing=[item.field for item in data.missing],
        low=[item.field for item in data.lowConfidence],
        skipped=[item.field for item in data.skipped],
        degraded=degraded,
    )
    return data
