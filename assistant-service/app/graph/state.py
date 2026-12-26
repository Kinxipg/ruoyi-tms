"""多轮会话的状态定义（LangGraph ChatState）。

设计约束（很重要，改之前先读）：
1. **这里只能放可 JSON 序列化的纯数据**。checkpointer 会把每一轮的 state 落库
   （postgres / sqlite），塞进 `Schema` 对象、ORM 句柄、协程只会让恢复失败或体积爆炸。
   需要 schema 定义时按 `form_key + schema_version` 重新从注册表取——注册表是进程内缓存，
   取值是毫秒级，且天然幂等（同一版本号永远解析出同一份定义）。
2. `answers` 是**累积**的：用户在多轮里亲口给出的值一直留在 state 里，每轮重新参与判定。
   这样「先给 A 字段 → 再给 B 字段」不会把 A 丢掉，也不需要任何额外的合并逻辑。
3. 敏感值（身份证/手机号）按方案 M6 才做加密；M1 阶段先保证
   「不进日志、不进审计、只在 checkpointer 里」——日志脱敏已由 pii_log 兜底。
"""

from typing import Any, Dict, List, Optional

from typing_extensions import TypedDict


class ChatState(TypedDict, total=False):
    # ---- 输入（由 Java 网关透传，每轮可更新） ----
    text: str  # 本轮用户文本（extract 的输入 = original_text + extra_text 拼接）
    original_text: str  # 首轮完整文本，重放时用它 + extra_text 重建
    extra_text: str  # 多轮累积的补充文本（用户选择「直接再打一段话」）
    extra_processed_len: int  # extra_text 中已单独增量抽取过的字符数（防旧值重复覆盖）
    explicit_values_keys: List[str]  # 本轮用户通过结构化 values 明确给出的字段（优先于自由文本规则）
    form_key: Optional[str]  # 用户指定/上一轮沿用的表单
    schema_version: Optional[int]  # 版本 pin（排障/回归）
    current_values: Dict[str, Any]  # 前端表单当前已有值（只用于跳过，绝不覆盖）
    user_key: str  # 灰度路由用（同一用户稳定命中同一版本）

    # ---- schema ----
    form_title: Optional[str]
    route_path: Optional[str]
    schema_source: Optional[str]
    schema_status: Optional[str]
    schema_fields: List[Dict[str, Any]]  # [{prop,label,type,required,enum,hint,fillable,sensitive}]

    # ---- 抽取与判定 ----
    raw: Dict[str, Any]  # prop -> {value, confidence, candidates}（已脱敏前，绝不外发）
    answers: Dict[str, Any]  # 用户多轮亲口给出的值（累积）
    filled: Dict[str, Any]
    confidence: Dict[str, float]
    skipped: List[Dict[str, Any]]
    rejected: List[Dict[str, Any]]
    low_conf: List[Dict[str, Any]]
    ambiguous: List[Dict[str, Any]]
    missing: List[Dict[str, Any]]
    labels: Dict[str, str]  # 检索类字段：值 → 显示名（只放显示名，不放主键之外的隐私）
    attachments: List[Dict[str, Any]]  # 附件类字段：待用户上传的格子
    needs_confirm: List[Dict[str, Any]]  # 需人工确认的字段（中置信度/OCR 高风险，M5 接入）

    # ---- 会话控制 ----
    turn: int
    stage: str  # understood|extracted|validated|need_input|confirmed|done|failed
    pending_question: Optional[Dict[str, Any]]  # 前端渲染的中断载荷
    form_candidates: List[Dict[str, Any]]  # 表单歧义时的候选（用户点选）
    # v2 FR12：回填给出结论之后，用户再说一句「手机号改成 X」→ 走 revise 分支
    revision_text: str
    revision: Optional[Dict[str, Any]]  # 最近一次修正的变更清单（给前端精确落表用）
    engine: str
    degraded: bool
    degrade_reason: Optional[str]
    message: str
    trace_id: str
    result: Optional[Dict[str, Any]]  # respond 节点产出的 FillData 快照（runner 直接回给网关）


def empty_state() -> ChatState:
    """一轮新会话的初始状态（显式给默认值，避免节点里到处 `state.get(...) or {}`）。"""
    return ChatState(
        text="",
        original_text="",
        extra_text="",
        extra_processed_len=0,
        explicit_values_keys=[],
        form_key=None,
        schema_version=None,
        current_values={},
        user_key="",
        form_title=None,
        route_path=None,
        schema_source=None,
        schema_status=None,
        schema_fields=[],
        raw={},
        answers={},
        filled={},
        confidence={},
        skipped=[],
        rejected=[],
        low_conf=[],
        ambiguous=[],
        missing=[],
        labels={},
        attachments=[],
        needs_confirm=[],
        turn=0,
        stage="understood",
        pending_question=None,
        form_candidates=[],
        revision_text="",
        revision=None,
        engine="offline",
        degraded=False,
        degrade_reason=None,
        message="",
        trace_id="-",
        result=None,
    )
