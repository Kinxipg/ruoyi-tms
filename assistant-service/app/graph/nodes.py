"""LangGraph 节点：把「一次性识别」拆成可中断、可恢复的多轮对话。

红线（每个节点都必须守）：
- **节点只读 state、只返回增量**，绝不在这里落任何业务副作用（写审计是 `respond` 独有）；
- **interrupt 之前的代码必须幂等**：LangGraph 恢复时会从节点开头重跑，
  所以 interrupt 前不能有「发消息 / 写库 / 计数」这类一次性动作；
- 用户亲口补充的值走 `answers`（会重新过代码校验），**不写进 `current_values`**，
  否则会被当成「表单已有值」跳过，用户补了等于没补（这条是最容易写错的地方）。

多轮语义：
    extract → validate → (缺/低置信/多候选) → ask_missing ⤶ 回到 extract
                      → (中置信/高风险) → confirm     ⤶ 回到 extract
                      → 都齐了           → respond → END
"""

import logging
import re
from typing import Any, Dict, List, Optional

from langgraph.types import interrupt

from ..models import FieldCandidate, FieldIssue, FillData, RawExtraction, RawField
from ..services import audit
from ..services.extract_rules import extract as extract_rules_text
from ..services.fill_service import (
    extract_candidates,
    judge_fields,
    resolve_form,
    summarize,
)
from ..services.registry import Schema, get_registry
from ..services.revision import apply_revision
from ..settings import get_settings
from .crypto import open_maybe
from .state import ChatState

logger = logging.getLogger("assistant.graph")

# 中断载荷类型（与 Java 网关、前端 mixin 三处必须一致）
Q_FORM_CHOICE = "form_choice"
Q_MISSING = "missing_fields"
Q_LOW_CONF = "low_confidence"
Q_AMBIGUOUS = "ambiguous"
Q_CONFIRM = "confirm"

_CONFIRM_TEXT_PATTERN = re.compile(
    r"(确认无误|确认|确定|没问题|同意|正确|可以|好的|是的)[\s。.!！?？]*$"
)


def _is_confirmation_text(text: str) -> bool:
    """用户对「敏感字段请确认」的回复是否为肯定确认（可带字段说明，如
    「联系电话：13812345678，确认」）。否定或纠错文本不当确认。"""
    content = (text or "").strip()
    return bool(content) and "不" not in content and bool(_CONFIRM_TEXT_PATTERN.search(content))


# --------------------------------------------------------------------------- #
# 小工具
# --------------------------------------------------------------------------- #
def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict, tuple, set)):
        return len(value) == 0
    return False


def compose_text(state: ChatState) -> str:
    """抽取输入 = 首轮原文 + 多轮累积的补充文本（顺序固定，保证同一 state 抽取结果稳定）。"""
    original = (state.get("original_text") or state.get("text") or "").strip()
    extra = (state.get("extra_text") or "").strip()
    if not extra:
        return original
    return (original + "，" + extra).strip("， ")


def _schema_from_state(state: ChatState) -> Optional[Schema]:
    """按 form_key + version 重新取 schema：state 里只存键，不存对象（见 state.py 约束 1）。"""
    form_key = state.get("form_key")
    if not form_key:
        return None
    return get_registry().get(
        form_key,
        user_key=state.get("user_key") or None,
        version=state.get("schema_version"),
    )


def _parse_answer(answer: Any) -> Dict[str, Any]:
    """把 resume 值规整成 dict：允许 {type:fields,values:{...}} / {type:text,text:...} / 纯字符串。

    传入的是**已加密**的载荷（runner 在 `Command(resume=...)` 前封的），这里统一解开——
    这是全图唯一一处把用户答案还原成明文的入口，加解密边界才不会散在三个 interrupt 点上。
    """
    if isinstance(answer, dict):
        parsed = answer
    elif isinstance(answer, str):
        parsed = {"type": "text", "text": answer}
    else:
        return {}
    return open_maybe(parsed)


def _issues(items: List[Dict[str, Any]]) -> List[FieldIssue]:
    """把 state 里的普通 dict 还原成 pydantic 模型（只取已知字段，多余键忽略）。"""
    allowed = set(FieldIssue.model_fields)
    return [FieldIssue(**{k: v for k, v in item.items() if k in allowed}) for item in (items or [])]


def _candidates(items: List[Dict[str, Any]]) -> List[FieldCandidate]:
    allowed = set(FieldCandidate.model_fields)
    return [
        FieldCandidate(**{k: v for k, v in item.items() if k in allowed}) for item in (items or [])
    ]


def _field_payload(
    field_def: Optional[Dict[str, Any]], label: str = "", reason: str = ""
) -> Dict[str, Any]:
    """给前端渲染用的字段描述（缺什么补什么，绝不把已识别的值塞进问题里）。"""
    field_def = field_def or {}
    payload: Dict[str, Any] = {
        "prop": field_def.get("prop") or "",
        "label": field_def.get("label") or label,
        "type": field_def.get("type") or "text",
        "required": bool(field_def.get("required", False)),
    }
    if reason:
        # 上一轮用户给的值为什么没被接受，得告诉他，否则同一个错会一直重复
        payload["reason"] = reason
    if field_def.get("hint"):
        payload["hint"] = field_def["hint"]
    if field_def.get("enum"):
        payload["enum"] = list(field_def["enum"])
    if field_def.get("maxLen"):
        payload["maxLen"] = field_def["maxLen"]
    return payload


def _turn(state: ChatState) -> int:
    return int(state.get("turn") or 0)


# --------------------------------------------------------------------------- #
# 节点 1：understand —— 定位表单（用户指定优先，其次关键词，最后让用户点选）
# --------------------------------------------------------------------------- #
async def understand(state: ChatState) -> Dict[str, Any]:
    text = compose_text(state)
    user_key = state.get("user_key") or None
    version = state.get("schema_version")
    registry = get_registry()

    form_key = (state.get("form_key") or "").strip() or None
    schema = registry.get(form_key, user_key=user_key, version=version) if form_key else None
    if form_key and schema is None:
        # 表单被管理端下线/改名：不能直接报错，退回关键词识别
        logger.info("会话沿用的表单已被下线，重新识别 form=%s", form_key)
        form_key = None

    extra_text = state.get("extra_text") or ""

    if schema is None:
        schema, scored = resolve_form(text, None, user_key=user_key, version=version)
        if schema is None:
            # 表单歧义/未命中：中断让用户点选或直接再打一段话
            payload = {
                "type": Q_FORM_CHOICE,
                "question": (
                    "请先选择要填写的表单" if scored else "未能确定要填写哪个表单，请先打开「新增」页面"
                ),
                "fields": [],
                "formCandidates": scored[:3],
                "allowFreeText": True,
            }
            answer = _parse_answer(interrupt(payload))
            chosen = str(answer.get("formKey") or answer.get("form_key") or "").strip()
            add_text = str(answer.get("text") or "").strip()
            if add_text:
                extra_text = ((extra_text + "，" + add_text) if extra_text else add_text).strip("，")
            if chosen:
                schema = registry.get(chosen, user_key=user_key, version=version)
            if schema is None and add_text:
                schema, scored = resolve_form(
                    compose_text({"original_text": state.get("original_text") or text, "extra_text": extra_text}),
                    None,
                    user_key=user_key,
                    version=version,
                )
            if schema is None:
                return {
                    "stage": "no_form",
                    "form_candidates": scored[:3],
                    "extra_text": extra_text,
                    "message": "未能确定要填写哪个表单，请先打开对应的新增页面后重试",
                }

    return {
        "form_key": schema.form_key,
        "schema_version": int(schema.version or 0) or None,
        "stage": "understood",
        # 原话在这里落一次（节点出口会被加密）：无论调用方有没有预先加密，
        # 只要走过 understand，checkpoint 里就只会是密文
        "original_text": state.get("original_text") or text,
        "extra_text": extra_text,
        "form_candidates": [],
    }


# --------------------------------------------------------------------------- #
# 节点 2：load_schema —— 取字段定义（M2 之后这一步改由 MCP get_form_schema 提供）
# --------------------------------------------------------------------------- #
async def load_schema(state: ChatState) -> Dict[str, Any]:
    schema = _schema_from_state(state)
    if schema is None:
        return {
            "stage": "no_form",
            "message": "表单不存在或已下线，请刷新页面后重试",
            "schema_fields": [],
        }
    return {
        "schema_fields": [f.as_dict() for f in schema.fields],
        "form_title": schema.title,
        "route_path": schema.route_path,
        "schema_source": schema.source,
        "schema_status": schema.status,
        "stage": "understood",
    }


# --------------------------------------------------------------------------- #
# 节点 3：extract —— 抽取候选（LLM 失败自动降级本地规则，降级原因要带给用户）
# --------------------------------------------------------------------------- #
async def extract(state: ChatState) -> Dict[str, Any]:
    schema = _schema_from_state(state)
    if schema is None:
        return {"stage": "no_form", "message": "表单不存在或已下线，请刷新页面后重试"}
    raw, engine, degraded, degrade_reason = extract_candidates(compose_text(state), schema)
    raw_map: Dict[str, Any] = {
        prop: {
            "value": item.value,
            "confidence": float(item.confidence),
            "candidates": [str(c) for c in (item.candidates or [])],
        }
        for prop, item in raw.items()
    }
    # 跨轮自由文本纠错：只对本论新增的 extra_text 片段单独跑规则抽取，
    # 新片段里明确提到的字段覆盖旧 raw、并从旧 answers 中移除（结构化 answers 除外），
    # 防止首轮旧值永远压住「第二句里改的联系电话/车牌」。
    extra_full = state.get("extra_text") or ""
    processed_len = int(state.get("extra_processed_len") or 0)
    if extra_full and len(extra_full) > processed_len and _turn(state) > 0:
        delta = extra_full[processed_len:].strip("，, ")
        protected = set(state.get("explicit_values_keys") or [])
        answers = dict(state.get("answers") or {})
        if delta:
            for prop, rf in extract_rules_text(delta, schema).items():
                if rf.value is None or rf.value == "" or rf.value == []:
                    continue
                raw_map[prop] = {
                    "value": rf.value,
                    "confidence": max(0.95, float(rf.confidence or 0.9)),
                    "candidates": [str(c) for c in (rf.candidates or [])],
                }
                if prop not in protected and str(answers.get(prop)) != str(rf.value):
                    answers.pop(prop, None)
        return {
            "raw": raw_map,
            "answers": answers,
            "explicit_values_keys": [],
            "extra_processed_len": len(extra_full),
            "engine": engine,
            "degraded": degraded,
            "degrade_reason": degrade_reason,
            "stage": "extracted",
        }
    return {
        "raw": raw_map,
        "engine": engine,
        "degraded": degraded,
        "degrade_reason": degrade_reason,
        "stage": "extracted",
    }


# --------------------------------------------------------------------------- #
# 节点 4：validate —— 逐字段判定（与 /fill 共用 judge_fields，结论必然一致）
# --------------------------------------------------------------------------- #
async def validate(state: ChatState) -> Dict[str, Any]:
    schema = _schema_from_state(state)
    if schema is None:
        return {"stage": "no_form", "message": "表单不存在或已下线，请刷新页面后重试"}

    raw: RawExtraction = {
        prop: RawField(
            value=item.get("value"),
            confidence=float(item.get("confidence") or 1.0),
            candidates=list(item.get("candidates") or []),
        )
        for prop, item in (state.get("raw") or {}).items()
    }

    judgement = judge_fields(
        schema,
        raw,
        state.get("current_values") or {},
        state.get("answers") or {},
    )
    filled = judgement.filled
    confidence = judgement.confidence
    skipped = judgement.skipped
    rejected = judgement.rejected
    low_conf = judgement.low_confidence
    ambiguous = judgement.ambiguous_fields
    missing = judgement.missing

    # 中置信度 + 敏感字段 → 回填前请用户点一下确认（不阻断回填，但要显式提示）
    settings = get_settings()
    field_map = schema.field_map()
    needs_confirm: List[Dict[str, Any]] = []
    for prop, value in filled.items():
        field_def = field_map.get(prop)
        score = float(confidence.get(prop) or 1.0)
        if field_def is None or not field_def.sensitive:
            continue
        if settings.conf_threshold <= score < settings.confirm_below:
            needs_confirm.append(
                {
                    "prop": prop,
                    "label": field_def.label,
                    "confidence": score,
                }
            )

    # 用户补充的必填值被驳回时，必须重新问一次：
    # 只记进 rejected 前端不会追问，用户会以为"答完了"而实际字段仍为空。
    missing_payloads: List[Dict[str, Any]] = [item.model_dump() for item in missing]
    known_missing = {item.get("field") for item in missing_payloads}
    for issue in rejected:
        field_def = field_map.get(issue.field)
        if field_def is None or not field_def.required or not field_def.fillable:
            continue
        if issue.field in filled or issue.field in known_missing:
            continue
        retry = issue.model_dump()
        retry["reason"] = "上次给的值没通过校验：%s" % (issue.reason or "格式不符")
        missing_payloads.append(retry)
        known_missing.add(issue.field)

    return {
        "filled": filled,
        "confidence": confidence,
        "skipped": [item.model_dump() for item in skipped],
        "rejected": [item.model_dump() for item in rejected],
        "low_conf": [item.model_dump() for item in low_conf],
        "ambiguous": [item.model_dump() for item in ambiguous],
        "missing": missing_payloads,
        "labels": dict(judgement.labels),
        "attachments": [item.model_dump() for item in judgement.attachments],
        "needs_confirm": needs_confirm,
        "stage": "validated",
        # 轮次在这里 +1，而不是在 ask_missing 里：
        # 命中 interrupt 的节点恢复时会「从节点开头重跑」，interrupt 之后的写入不会被保留，
        # 在那里 +1 会每次都丢掉。validate 是每轮必经且必定落盘的节点，计数才可靠。
        "turn": _turn(state) + 1,
    }


# --------------------------------------------------------------------------- #
# 节点 5：ask_missing —— 追问缺失/低置信/多候选（唯一的多轮入口）
# --------------------------------------------------------------------------- #
def build_question(state: ChatState) -> Dict[str, Any]:
    """构造中断载荷。纯函数：同 state 必得同问题，GET 会话快照时可直接复用。"""
    fields_by_prop = {f.get("prop"): f for f in (state.get("schema_fields") or [])}
    missing = state.get("missing") or []
    low_conf = state.get("low_conf") or []
    ambiguous = state.get("ambiguous") or []

    if missing:
        items = [
            _field_payload(
                fields_by_prop.get(item.get("field")),
                item.get("label") or "",
                item.get("reason") or "",
            )
            for item in missing
        ]
        labels = "、".join(str(item.get("label") or "") for item in missing[:4])
        return {
            "type": Q_MISSING,
            "question": "还缺 %d 个必填项：%s" % (len(missing), labels),
            "fields": items,
            "allowFreeText": True,
        }
    if low_conf:
        filled = state.get("filled") or {}
        items = []
        for item in low_conf:
            f = _field_payload(
                fields_by_prop.get(item.get("field")),
                item.get("label") or "",
                item.get("reason") or "",
            )
            f["kind"] = "low_confidence"
            f["suggested"] = filled.get(item.get("field"))
            items.append(f)
        return {
            "type": Q_LOW_CONF,
            "question": "有 %d 个字段我拿不准，请确认或直接告诉我正确值" % len(low_conf),
            "fields": items,
            "allowFreeText": True,
        }
    if ambiguous:
        items = []
        for item in ambiguous:
            payload = _field_payload(fields_by_prop.get(item.get("field")), item.get("label") or "")
            # 有识别出的多候选就用它；没有就退回 schema 里的枚举，别把选择题变成填空题
            options = [str(o) for o in (item.get("options") or [])]
            if options:
                payload["enum"] = options
            payload["optionValues"] = list(item.get("optionValues") or [])
            payload["optionExtras"] = list(item.get("optionExtras") or [])
            items.append(payload)
        return {
            "type": Q_AMBIGUOUS,
            "question": "有 %d 个字段存在多个可能取值，请点选" % len(ambiguous),
            "fields": items,
            "allowFreeText": True,
        }
    return {"type": Q_MISSING, "question": "", "fields": [], "allowFreeText": True}


def build_confirm_question(state: ChatState) -> Dict[str, Any]:
    """敏感字段确认载荷（纯函数）。与 build_question 分开：语义不同，别混在一条链里。"""
    pending = state.get("needs_confirm") or []
    fields_by_prop = {f.get("prop"): f for f in (state.get("schema_fields") or [])}
    return {
        "type": Q_CONFIRM,
        "question": "有 %d 个敏感字段识别置信度不高，请确认" % len(pending),
        "fields": [
            _field_payload(fields_by_prop.get(item.get("prop")), item.get("label") or "")
            for item in pending
        ],
        "allowFreeText": True,
    }


async def ask_missing(state: ChatState) -> Dict[str, Any]:
    settings = get_settings()
    if _turn(state) >= settings.session_max_turns:
        # 轮次上限：不再抛中断，交回前端让用户手工补，避免无效对话把会话拖死
        return {
            "stage": "done",
            "message": "会话过长，请新开会话（已达 %d 轮上限，剩余字段请手工补全）" % settings.session_max_turns,
            "needs_confirm": [],
        }

    question = build_question(state)
    answer = _parse_answer(interrupt(question))

    answers = dict(state.get("answers") or {})
    values = answer.get("values") or {}
    if isinstance(values, dict):
        for prop, value in values.items():
            if not _is_blank(value):
                answers[str(prop)] = value

    extra_text = state.get("extra_text") or ""
    add_text = str(answer.get("text") or "").strip()
    if add_text:
        extra_text = ((extra_text + "，" + add_text) if extra_text else add_text).strip("，")

    return {
        "answers": answers,
        "extra_text": extra_text,
        "explicit_values_keys": [str(k) for k in values.keys()] if isinstance(values, dict) else [],
        "stage": "answered",
        "pending_question": None,
    }


# --------------------------------------------------------------------------- #
# 节点 6：confirm —— 敏感字段回填前确认（M5 的 OCR 高风险字段也走这里）
# --------------------------------------------------------------------------- #
async def confirm(state: ChatState) -> Dict[str, Any]:
    pending = state.get("needs_confirm") or []
    if not pending:
        return {"stage": "validated"}
    payload = build_confirm_question(state)
    answer = _parse_answer(interrupt(payload))
    answers = dict(state.get("answers") or {})
    values = answer.get("values") or {}
    if isinstance(values, dict):
        for prop, value in values.items():
            if not _is_blank(value):
                answers[str(prop)] = value
    extra_text = state.get("extra_text") or ""
    add_text = str(answer.get("text") or "").strip()
    # 「确认」是确认题的合法回答，但文本只进 extra_text 的话，重跑 validate 仍会
    # 用原来的中置信度把同一字段再次列为 needs_confirm，形成永远退不出的追问循环。
    # 肯定确认 = 接受当前已识别值：把它记为 answers（按用户亲口值 1.0 走校验）。
    if add_text and _is_confirmation_text(add_text):
        filled = state.get("filled") or {}
        for item in pending:
            prop = str(item.get("prop") or "")
            value = filled.get(prop)
            if prop and not _is_blank(value):
                answers.setdefault(prop, value)
    if add_text:
        extra_text = ((extra_text + "，" + add_text) if extra_text else add_text).strip("，")
    return {
        "answers": answers,
        "extra_text": extra_text,
        "explicit_values_keys": [str(k) for k in values.keys()] if isinstance(values, dict) else [],
        "needs_confirm": [],
        "stage": "answered",
    }


# --------------------------------------------------------------------------- #
# 节点 7：respond —— 组装回填数据 + 写审计（全图唯一有副作用的地方）
# --------------------------------------------------------------------------- #
async def respond(state: ChatState) -> Dict[str, Any]:
    schema = _schema_from_state(state)
    filled = dict(state.get("filled") or {})
    skipped = _issues(state.get("skipped") or [])
    rejected = _issues(state.get("rejected") or [])
    low_conf = _issues(state.get("low_conf") or [])
    ambiguous = _candidates(state.get("ambiguous") or [])
    missing = _issues(state.get("missing") or [])
    attachments = _issues(state.get("attachments") or [])

    data = FillData(
        formKey=state.get("form_key"),
        formTitle=state.get("form_title"),
        routePath=state.get("route_path"),
        schemaVersion=int(state.get("schema_version") or 0),
        schemaStatus=state.get("schema_status") or None,
        schemaSource=state.get("schema_source") or None,
        fields=filled,
        confidence=dict(state.get("confidence") or {}),
        skipped=skipped,
        rejected=rejected,
        lowConfidence=low_conf,
        ambiguousFields=ambiguous,
        missing=missing,
        labels=dict(state.get("labels") or {}),
        attachments=attachments,
        engine=state.get("engine") or "offline",
        degraded=bool(state.get("degraded")),
        # 只有「多候选且一个都没填成」才算歧义，与 /fill 的判定保持一致
        ambiguous=bool(ambiguous) and not filled,
    )
    data.message = summarize(
        filled,
        skipped,
        rejected,
        low_conf,
        ambiguous,
        missing,
        state.get("degrade_reason"),
        attachments,
    )

    # 审计：只在此处写，且只写字段名/结论，不写值（pii_log 已在 logging 层兜底）
    audit.log_fill(
        user=state.get("user_key") or "-",
        trace_id=state.get("trace_id") or "-",
        form_key=state.get("form_key") or "-",
        engine=data.engine,
        elapsed_ms=0,
        filled=list(filled.keys()),
        rejected=[item.field for item in rejected],
        missing=[item.field for item in missing],
        low=[item.field for item in low_conf],
        skipped=[item.field for item in skipped],
        degraded=data.degraded,
    )

    return {
        "stage": "done",
        "message": data.message,
        "pending_question": None,
        "result": data.model_dump(),
    }


# --------------------------------------------------------------------------- #
# 节点 8：revise —— 回填后的修正指令（FR12 / FR15）
# --------------------------------------------------------------------------- #
async def revise(state: ChatState) -> Dict[str, Any]:
    """在已给出结论的会话上执行一句「手机号改成 X」/「第二笔数量改成 8 吨」。

    只改目标字段（或目标明细行的那一格），其余 state 全部不动；绝不重跑整表抽取。
    入口由 runner.resume 在「会话没有待答问题」时按 looks_like_revision 分流进来。
    """
    schema = _schema_from_state(state)
    if schema is None:
        return {
            "stage": "no_form",
            "message": "表单不存在或已下线，请刷新页面后重试",
            "revision_text": "",
        }

    if _turn(state) >= get_settings().session_max_turns:
        return {
            "revision_text": "",
            "stage": "done",
            "message": "会话过长，请新开会话（已达 %d 轮上限）" % get_settings().session_max_turns,
        }

    text = (state.get("revision_text") or "").strip()
    filled = dict(state.get("filled") or {})
    labels = dict(state.get("labels") or {})
    outcome = apply_revision(schema, filled, text, labels)

    result = dict(state.get("result") or {})
    result["revision"] = {
        "applied": outcome.changes,
        "rejected": [item.model_dump() for item in outcome.rejected],
    }
    result["message"] = outcome.message

    patch: Dict[str, Any] = {
        "revision_text": "",
        "message": outcome.message,
        "stage": "done",
        "turn": _turn(state) + 1,
        "revision": result["revision"],
        "result": result,
    }
    if outcome.changes:
        result["fields"] = filled
        result["labels"] = labels
        confidence = dict(state.get("confidence") or {})
        for change in outcome.changes:
            confidence[change["prop"]] = 1.0
        patch.update(
            {
                "filled": filled,
                "labels": labels,
                "confidence": confidence,
            }
        )
    return patch


# --------------------------------------------------------------------------- #
# 条件边
# --------------------------------------------------------------------------- #
def route_entry(state: ChatState) -> str:
    """入口分流：带修正文本 → revise；否则走正常的 understand。"""
    return "revise" if (state.get("revision_text") or "").strip() else "understand"


def route_after_validate(state: ChatState) -> str:
    """判定之后往哪走：需要确认 → confirm；有缺口 → 追问；都齐了 → 出结论。"""
    if state.get("stage") == "no_form":
        return "respond"
    if state.get("needs_confirm"):
        return "confirm"
    if (state.get("missing") or state.get("low_conf") or state.get("ambiguous")) and _turn(
        state
    ) < get_settings().session_max_turns:
        return "ask_missing"
    return "respond"


def route_after_understand(state: ChatState) -> str:
    return "respond" if state.get("stage") == "no_form" else "load_schema"
