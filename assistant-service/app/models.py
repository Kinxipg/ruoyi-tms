"""请求 / 响应数据契约（与 Java 网关、前端 mixin 对齐）。"""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class FillRequest(BaseModel):
    """助手填报请求。"""

    # formKey 优先，formType 为阶段一/旧版字段名，保留兼容
    formKey: Optional[str] = None
    formType: Optional[str] = None
    text: str = Field(..., description="用户输入的自然语言")
    currentValues: Dict[str, Any] = Field(default_factory=dict, description="表单当前值，用于只填空字段")
    requestId: Optional[str] = None
    sessionId: Optional[str] = None
    traceId: Optional[str] = None
    # 版本 pin（阶段二 v2 P0）：不传则按 online/灰度解析，传了就用该版本（排障/回归用）
    schemaVersion: Optional[int] = None

    def resolved_form_key(self) -> Optional[str]:
        for raw in (self.formKey, self.formType):
            if raw and raw.strip():
                return raw.strip()
        return None


class FieldIssue(BaseModel):
    """字段级问题（拒绝 / 跳过 / 低置信 / 缺失）。"""

    field: str
    label: str
    value: Optional[str] = None
    reason: str = ""
    confidence: Optional[float] = None


class FormCandidate(BaseModel):
    """歧义时给用户点选的候选表单。"""

    formKey: str
    formTitle: str
    score: float
    routePath: Optional[str] = None
    reason: Optional[str] = None


class FieldCandidate(BaseModel):
    """字段级多候选（如准驾车型 A2 / B2）。"""

    field: str
    label: str
    options: List[str]
    # 与 options 一一对应的可回填值：数据源候选 label!=value，前端点选必须写 value
    optionValues: List[Any] = []
    # 与 options 一一对应的附加信息（级联省/市、脱敏提示等），供点选后一次性补齐父子级联
    optionExtras: List[Dict[str, Any]] = []
    # 候选过多被截断时给用户的提示（FR13：>8 条按相关度截断并提示说得更具体些）
    hint: Optional[str] = None


class FillData(BaseModel):
    formKey: Optional[str] = None
    formTitle: Optional[str] = None
    routePath: Optional[str] = None
    # 本次解析实际使用的 schema 版本 / 来源（db：管理端发布版，yaml：文件兜底）
    schemaVersion: int = 0
    schemaStatus: Optional[str] = None
    schemaSource: Optional[str] = None
    # 只包含：可填写 + 校验通过 + 置信度达标 + 表单当前为空 的字段
    fields: Dict[str, Any] = Field(default_factory=dict)
    skipped: List[FieldIssue] = Field(default_factory=list)
    rejected: List[FieldIssue] = Field(default_factory=list)
    lowConfidence: List[FieldIssue] = Field(default_factory=list)
    ambiguousFields: List[FieldCandidate] = Field(default_factory=list)
    missing: List[FieldIssue] = Field(default_factory=list)
    confidence: Dict[str, float] = Field(default_factory=dict)
    # 检索类字段的「人话」映射：prop -> 命中项显示名（前端 toast/结果卡展示用，值本身是业务 id）
    labels: Dict[str, str] = Field(default_factory=dict)
    # 附件类字段：需要用户自己上传的格子，助手只提示、不产出地址
    attachments: List[FieldIssue] = Field(default_factory=list)
    ambiguous: bool = False
    candidates: List[FormCandidate] = Field(default_factory=list)
    # v2 FR12：修正指令的精确落表指令（kind=field 的 prop/value；kind=row 的 rowIndex/key/value）
    # 只有「回填后修正」的响应才带这个字段，普通 /fill、/chat 为 None
    revision: Optional[Dict[str, Any]] = None
    engine: str = "offline"
    elapsedMs: int = 0
    degraded: bool = False
    message: Optional[str] = None


class FillResponse(BaseModel):
    code: int = 200
    msg: str = "ok"
    data: Optional[FillData] = None


class BatchRequest(BaseModel):
    """跨表单批量填报请求（POST /api/v1/assistant/batch）。

    一段文本里含多行/多条记录时，逐条拆开、逐条走同一套 fill_form 流水线。
    formKey 给定时所有条目都按该表单处理；不给时每条自动识别（含跨表单拆分）。
    """

    formKey: Optional[str] = None
    formType: Optional[str] = None
    text: str = Field(..., description="多行/分号分隔的批量描述")
    currentValues: Dict[str, Any] = Field(default_factory=dict)
    requestId: Optional[str] = None
    schemaVersion: Optional[int] = None

    def resolved_form_key(self) -> Optional[str]:
        for raw in (self.formKey, self.formType):
            if raw and raw.strip():
                return raw.strip()
        return None


class BatchItem(BaseModel):
    """批量里的第 index 条（index 从 1 开始）。"""

    index: int
    text: str
    fill: FillData


class BatchData(BaseModel):
    total: int = 0
    records: List[BatchItem] = Field(default_factory=list)
    # 是否发生了「一条文本拆出多种表单」的跨表单拆分
    crossForm: bool = False
    message: str = ""


class BatchResponse(BaseModel):
    code: int = 200
    msg: str = "ok"
    data: Optional[BatchData] = None


class ChatRequest(BaseModel):
    """多轮会话起始请求（POST /api/v1/assistant/chat）。"""

    sessionId: Optional[str] = Field(default=None, description="不传则新建会话")
    formKey: Optional[str] = None
    text: str = Field(..., description="用户本轮的自然语言描述")
    currentValues: Dict[str, Any] = Field(default_factory=dict)
    schemaVersion: Optional[int] = None
    requestId: Optional[str] = None
    traceId: Optional[str] = None

    def resolved_form_key(self) -> Optional[str]:
        raw = (self.formKey or "").strip()
        return raw or None


class ChatResumeRequest(BaseModel):
    """恢复请求（POST /api/v1/assistant/chat/{sessionId}/resume）。

    answer 形态与中断载荷对应：
      {"type": "fields", "values": {"idCard": "3301...", "licenseType": "B2"}}
      {"type": "text",   "text": "身份证 3301...，准驾 B2"}
      {"type": "form",   "formKey": "driver"}
    """

    answer: Any = Field(default_factory=dict)
    requestId: Optional[str] = None
    traceId: Optional[str] = None


class ChatReply(BaseModel):
    """多轮会话一轮的对外结果（Java 网关直接透传给前端）。"""

    sessionId: str
    turn: int = 0
    # need_input：等用户继续回答；done：本轮已给出回填结论（不含提交动作）
    status: str = "done"
    stage: str = ""
    question: Optional[Dict[str, Any]] = None
    fillData: Optional[FillData] = None
    message: str = ""
    elapsedMs: int = 0
    traceId: Optional[str] = None
    # FR17：会话剩余时间 + 已收集必填进度（前端会话状态条用）
    expiresAt: Optional[float] = None
    requiredTotal: int = 0
    requiredCollected: int = 0


class SchemaFieldView(BaseModel):
    prop: str
    label: str
    type: str
    required: bool = False
    sensitive: bool = False
    fillable: bool = True
    hint: Optional[str] = None
    enum: List[str] = Field(default_factory=list)
    pattern: Optional[str] = None
    # v2（FR18）四类扩展字段的声明，未声明时不出现在响应里
    provider: Optional[str] = None
    parent: Optional[str] = None
    dictType: Optional[str] = None
    items: List[Dict[str, Any]] = Field(default_factory=list)
    accept: Optional[str] = None
    extractTo: Optional[str] = None
    recognizer: Optional[str] = None
    aliases: List[str] = Field(default_factory=list)
    defaultValue: Optional[Any] = None
    maxLen: Optional[int] = None


class SchemaView(BaseModel):
    formKey: str
    title: str
    routePath: Optional[str] = None
    keywords: List[str] = Field(default_factory=list)
    version: int = 0
    status: Optional[str] = None
    source: Optional[str] = None
    fields: List[SchemaFieldView] = Field(default_factory=list)


# ---- 内部中间结构 ----


class RawField(BaseModel):
    """抽取器（LLM 或规则引擎）产出的原始候选。"""

    value: Any = None
    confidence: float = 1.0
    candidates: List[str] = Field(default_factory=list)


RawExtraction = Dict[str, RawField]
