"""Schema 注册表：DB 优先 + YAML 兜底，新增/改表单不必改代码、不必重启侧车。

两级来源：
1. 数据库 `tms_form_schema`（权威源，管理端发布版本 / 灰度）；
2. `schemas_data/*.yaml`（文件兜底 + 出厂默认，DB 里没有该 form_key 时生效）。

解析优先级（resolve）：显式版本 pin > 用户命中灰度 > online > 高版本 gray > YAML。
缓存语义：文件签名每次比对（便宜）；数据库按指纹轮询（默认 30s，见 settings），
因此「管理端发布 → 侧车生效」最坏一个轮询周期，全程无需重启。
"""

import logging
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, NamedTuple, Optional

import yaml

from .schema_db import LIVE_STATUS, NullSchemaStore, in_gray, rows_to_index

logger = logging.getLogger("assistant.registry")

# v2（FR18）在 8 种基础类型上扩了四类「需要外部数据/结构化」的字段：
# - datasource：候选值来自业务 API（承运商、车辆、司机、客户…），LLM 只输出显示名，id 由检索确定
# - dict：候选值来自 sys_dict 字典（FR16），同样只让 LLM 说人话
# - array：明细行数组（FR15），每行是一组子字段
# - attachment：附件字段（FR14），由上传通道填 URL，识别结果写进 extractTo 指向的文本字段
BASE_TYPES = {"text", "phone", "idcard", "date", "number", "select", "textarea", "plate"}
ALLOWED_TYPES = BASE_TYPES | {"datasource", "dict", "array", "attachment"}


@dataclass
class SchemaField:
    prop: str
    label: str
    type: str = "text"
    required: bool = False
    sensitive: bool = False
    fillable: bool = True
    hint: str = ""
    enum: List[str] = field(default_factory=list)
    pattern: Optional[str] = None
    max_len: Optional[int] = None

    # ---- v2 扩展声明（按类型生效，未声明时保持 None/空，避免污染既有出参） ----
    provider: Optional[str] = None  # datasource：提供方标识（carrier/vehicle/driver/customer/region:province…）
    parent: Optional[str] = None  # 级联：上级字段 prop，检索时带 parentValue
    dict_type: Optional[str] = None  # dict：sys_dict 字典类型
    items: List["SchemaField"] = field(default_factory=list)  # array：行内子字段（不允许再嵌套 array）
    accept: Optional[str] = None  # attachment：允许的 MIME/扩展名
    extract_to: Optional[str] = None  # attachment：识别结果写回哪个文本字段
    recognizer: Optional[str] = None  # attachment：识别器（idcard/license/…）
    aliases: List[str] = field(default_factory=list)  # 字段别名（如 materialName / packMethod）
    default_value: Optional[Any] = None  # 仅在某条件满足时补的默认（不预填进表单 currentValues）

    def as_dict(self) -> Dict[str, Any]:
        data = {
            "prop": self.prop,
            "label": self.label,
            "type": self.type,
            "required": self.required,
            "sensitive": self.sensitive,
            "fillable": self.fillable,
            "hint": self.hint,
            "enum": list(self.enum),
        }
        if self.pattern:
            data["pattern"] = self.pattern
        if self.max_len:
            data["maxLen"] = self.max_len
        # 只有声明过的扩展键才出现：老前端拿到的仍是原样 8 键结构
        if self.provider:
            data["provider"] = self.provider
        if self.parent:
            data["parent"] = self.parent
        if self.dict_type:
            data["dictType"] = self.dict_type
        if self.items:
            data["items"] = [item.as_dict() for item in self.items]
        if self.accept:
            data["accept"] = self.accept
        if self.extract_to:
            data["extractTo"] = self.extract_to
        if self.recognizer:
            data["recognizer"] = self.recognizer
        if self.aliases:
            data["aliases"] = list(self.aliases)
        if self.default_value is not None:
            data["defaultValue"] = self.default_value
        return data


@dataclass
class Schema:
    form_key: str
    title: str
    route_path: str = ""
    keywords: List[str] = field(default_factory=list)
    fields: List[SchemaField] = field(default_factory=list)
    # 来源可观测性：version>0 表示来自数据库版本，source 标注 yaml/db
    version: int = 0
    status: str = ""
    source: str = "yaml"

    def field_map(self) -> Dict[str, SchemaField]:
        return {f.prop: f for f in self.fields}

    def fillable_fields(self) -> List[SchemaField]:
        return [f for f in self.fields if f.fillable]

    def required_fields(self) -> List[SchemaField]:
        return [f for f in self.fields if f.required]

    def datasource_fields(self) -> List[SchemaField]:
        """需要外部检索的字段（datasource 与 dict 共用一条检索链）。"""
        return [f for f in self.fields if f.type in ("datasource", "dict")]

    def array_fields(self) -> List[SchemaField]:
        return [f for f in self.fields if f.type == "array"]

    def attachment_fields(self) -> List[SchemaField]:
        return [f for f in self.fields if f.type == "attachment"]

    def as_view(self) -> Dict[str, Any]:
        return {
            "formKey": self.form_key,
            "title": self.title,
            "routePath": self.route_path,
            "keywords": list(self.keywords),
            "version": self.version,
            "status": self.status,
            "source": self.source,
            # 字段视图与内部契约同源（as_dict），避免「前端拿到的类型/扩展键与后端不一致」
            "fields": [f.as_dict() for f in self.fields],
        }


class VersionedSchema(NamedTuple):
    """数据库版本记录：解析后的 Schema + 行元数据。"""

    schema: Schema
    status: str
    gray_ratio: int
    version: int


def _parse_field(item: Dict[str, Any], nested: bool = False) -> Optional[SchemaField]:
    """把一条 YAML 字段声明转成 SchemaField（items 递归一层，不允许再嵌套 array）。"""
    if not isinstance(item, dict):
        return None
    prop = str(item.get("prop") or "").strip()
    if not prop:
        return None
    field_type = str(item.get("type") or "text").strip().lower()
    if field_type not in ALLOWED_TYPES:
        field_type = "text"
    if nested and field_type in ("array", "attachment"):
        # 明细行里再套数组/附件属于未定义语义，直接降级为文本，避免运行时出现不可渲染的结构
        field_type = "text"
    items: List[SchemaField] = []
    if field_type == "array":
        for sub in item.get("items") or []:
            parsed = _parse_field(sub, nested=True)
            if parsed is not None:
                items.append(parsed)
        if not items:
            # 声明了 array 却没有子字段：退化成文本，宁可不填也不能产出空对象
            field_type = "text"
    if field_type == "datasource" and not str(item.get("provider") or "").strip():
        field_type = "text"
    if field_type == "dict" and not str(item.get("dictType") or item.get("dict_type") or item.get("dict") or "").strip():
        field_type = "text"
    return SchemaField(
        prop=prop,
        label=str(item.get("label") or prop),
        type=field_type,
        required=bool(item.get("required", False)),
        sensitive=bool(item.get("sensitive", field_type in ("idcard", "phone"))),
        # attachment 只能由上传通道写入，默认不可由文本抽取填充（红线：LLM 不编文件地址）
        fillable=bool(item.get("fillable", field_type != "attachment")),
        hint=str(item.get("hint") or ""),
        enum=[str(x) for x in (item.get("enum") or [])],
        pattern=item.get("pattern"),
        max_len=item.get("maxLen") if item.get("maxLen") is not None else item.get("max_len"),
        provider=(str(item.get("provider")).strip() if item.get("provider") else None),
        parent=(str(item.get("parent")).strip() if item.get("parent") else None),
        dict_type=(
            str(item.get("dictType") or item.get("dict_type") or item.get("dict")).strip()
            if (item.get("dictType") or item.get("dict_type") or item.get("dict"))
            else None
        ),
        items=items,
        accept=(str(item.get("accept")).strip() if item.get("accept") else None),
        extract_to=(
            str(item.get("extractTo") or item.get("extract_to")).strip()
            if (item.get("extractTo") or item.get("extract_to"))
            else None
        ),
        recognizer=(str(item.get("recognizer")).strip() if item.get("recognizer") else None),
        aliases=[str(x).strip() for x in (item.get("aliases") or []) if str(x).strip()],
        default_value=item.get("defaultValue", item.get("default_value")),
    )


def validate_schema(schema: Schema) -> List[str]:
    """结构校验：返回错误清单（空 = 合法）。

    这些规则在「加载时」只告警不拒绝（线上不能因为一份新 YAML 写错就把整张表单下掉），
    但在测试与管理端发布接口里会被当成硬门禁。
    """
    errors: List[str] = []
    seen: set = set()
    field_map = schema.field_map()
    for index, item in enumerate(schema.fields):
        if item.prop in seen:
            errors.append("字段重复：%s" % item.prop)
        seen.add(item.prop)
        if item.type == "array":
            if not item.items:
                errors.append("字段 %s：array 必须声明 items" % item.prop)
            for sub in item.items:
                if sub.type == "array":
                    errors.append("字段 %s：明细行内不允许再嵌套 array" % item.prop)
        if item.type == "attachment":
            target = item.extract_to
            if target:
                target_def = field_map.get(target)
                if target_def is None:
                    errors.append("字段 %s：extractTo 指向不存在的字段 %s" % (item.prop, target))
                elif target_def.type in ("array", "attachment"):
                    errors.append("字段 %s：extractTo 只能指向文本类字段" % item.prop)
        if item.parent:
            parent_def = field_map.get(item.parent)
            if parent_def is None:
                errors.append("字段 %s：parent 指向不存在的字段 %s" % (item.prop, item.parent))
            elif parent_def.type not in ("datasource", "dict", "select", "text"):
                errors.append("字段 %s：parent 必须是可枚举/文本字段" % item.prop)
            elif schema.fields.index(parent_def) > index:
                errors.append("字段 %s：parent 必须声明在子字段之前（级联按声明顺序检索）" % item.prop)
        import re as _re

        from .lookup import PROVIDERS as _LOOKUP_PROVIDERS

        if not _re.match(r"^[A-Za-z][A-Za-z0-9_]{0,63}$", item.prop or ""):
            errors.append("字段名 %r 非法（须字母开头的字母/数字/下划线）" % item.prop)
        if item.type == "datasource" and (not item.provider or item.provider not in _LOOKUP_PROVIDERS):
            errors.append("字段 %s：provider %r 不在白名单内" % (item.prop, item.provider))
        if item.type == "dict" and not item.dict_type:
            errors.append("字段 %s：type=dict 必须声明非空 dictType" % item.prop)
        for alias in item.aliases or []:
            if alias in field_map and alias != item.prop:
                errors.append("字段 %s：别名 %s 与其他字段名冲突" % (item.prop, alias))
        if item.extract_to and field_map.get(item.extract_to) is not None:
            if field_map[item.extract_to].type not in ("text", "textarea", "phone", "idcard", "plate", "date", "number"):
                errors.append("字段 %s：extractTo 只能指向文本类字段" % item.prop)
        if item.type == "datasource" and item.enum:
            # datasource 的候选词应由 provider 的数据源给出（enum 是写死的假候选）；
            # dict 则允许用 enum 做「认词」提示，最终值仍按 dictType 查字典（FR16）。
            errors.append("字段 %s：datasource 与静态 enum 不应同时声明" % item.prop)
    return errors


def parse_schema(raw: Dict[str, Any], filename: str = "") -> Optional[Schema]:
    """把 YAML 文本解析出的字典转成 Schema（文件与数据库共用同一套规则）。"""
    form_key = str(raw.get("formKey") or raw.get("form_key") or "").strip()
    if not form_key:
        return None
    fields: List[SchemaField] = []
    for item in raw.get("fields") or []:
        parsed = _parse_field(item)
        if parsed is None:
            continue
        fields.append(parsed)
    schema = Schema(
        form_key=form_key,
        title=str(raw.get("title") or form_key),
        route_path=str(raw.get("routePath") or raw.get("route_path") or ""),
        keywords=[str(x) for x in (raw.get("keywords") or [])],
        fields=fields,
    )
    for message in validate_schema(schema):
        # 只告警：坏声明在字段层面已被降级成 text，整张表单仍然可用
        logger.warning("Schema %s 结构告警：%s", form_key, message)
    return schema


def parse_yaml_text(text: str, label: str = "") -> Optional[Schema]:
    """解析 YAML 正文；非法 YAML 或缺少 formKey 时返回 None（由调用方决定是否告警）。"""
    try:
        raw = yaml.safe_load(text) or {}
    except yaml.YAMLError as err:
        logger.warning("Schema YAML 解析失败（%s）：%s", label, err)
        return None
    if not isinstance(raw, dict):
        logger.warning("Schema YAML 结构非法（%s）：顶层必须是对象", label)
        return None
    schema = parse_schema(raw, label)
    if schema is None:
        logger.warning("Schema YAML 缺少 formKey（%s），已忽略", label)
    return schema


class SchemaRegistry:
    """双源注册表：数据库版本优先，YAML 文件兜底。"""

    # 文件签名比对只是 listdir + getmtime（微秒级），每次 reload 都做，
    # 保持阶段一「改 YAML 立即生效」的语义，不要加时间窗。
    FILE_CHECK_SECONDS = 0.0

    def __init__(
        self,
        schema_dir: str,
        store: Optional[Any] = None,
        poll_seconds: float = 30.0,
        ttl_seconds: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._dir = os.path.abspath(schema_dir)
        self._lock = threading.RLock()
        self._clock = clock

        # 文件源
        self._file_schemas: Dict[str, Schema] = {}
        self._file_signature: str = ""
        self._file_checked_at: float = 0.0

        # 数据库源
        self._store = store if store is not None else NullSchemaStore()
        self._db_index: Optional[Dict[str, List[VersionedSchema]]] = None
        self._db_signature: str = ""
        self._db_checked_at: float = 0.0
        self._db_loaded_at: float = 0.0
        self._db_error: str = ""
        self._poll_seconds = max(0.0, float(poll_seconds))
        self._ttl_seconds = max(0.0, float(ttl_seconds))

    # ---------- 文件源 ----------
    def _signature_of(self) -> str:
        parts = []
        if os.path.isdir(self._dir):
            for name in sorted(os.listdir(self._dir)):
                if name.endswith((".yaml", ".yml")):
                    path = os.path.join(self._dir, name)
                    parts.append("%s:%d" % (name, int(os.path.getmtime(path))))
        return "|".join(parts)

    def _load_files(self) -> None:
        schemas: Dict[str, Schema] = {}
        for name in sorted(os.listdir(self._dir)) if os.path.isdir(self._dir) else []:
            if not name.endswith((".yaml", ".yml")):
                continue
            path = os.path.join(self._dir, name)
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    schema = parse_yaml_text(handle.read(), name)
            except OSError as err:
                logger.warning("读取 Schema 文件失败（%s）：%s", name, err)
                continue
            if schema:
                schema.source = "yaml"
                schemas[schema.form_key] = schema
        self._file_schemas = schemas

    # ---------- 数据库源 ----------
    def _load_db(self, force: bool) -> None:
        store = self._store
        if store is None or isinstance(store, NullSchemaStore):
            self._db_index = {}
            return
        try:
            signature = store.signature()
        except Exception as err:  # 库不可用：保留上一次可用数据，绝不抛给接口
            self._db_error = str(err)
            if self._db_index is None:
                self._db_index = {}
            return
        if not force and signature == self._db_signature and self._db_index is not None:
            return
        try:
            rows = store.fetch_rows()
        except Exception as err:
            self._db_error = str(err)
            if self._db_index is None:
                self._db_index = {}
            return
        index: Dict[str, List[VersionedSchema]] = {}
        for row_key, rows_of_key in rows_to_index(list(rows)).items():
            parsed: List[VersionedSchema] = []
            for row in rows_of_key:
                if str(row.status or "").lower() not in LIVE_STATUS:
                    # 防御：正常 SQL 已过滤 draft/offline，这里再兜一层，避免误发布
                    continue
                schema = parse_yaml_text(row.yaml_text, "%s@v%s(%s)" % (row.form_key, row.version, row.status))
                if schema is None:
                    continue
                if schema.form_key != row_key:
                    logger.warning(
                        "表单 %s v%s 的 YAML formKey=%s 与记录不一致，已忽略该版本",
                        row_key,
                        row.version,
                        schema.form_key,
                    )
                    continue
                schema.version = int(row.version)
                schema.status = row.status
                schema.source = "db"
                if not schema.title:
                    schema.title = row.title or schema.form_key
                parsed.append(
                    VersionedSchema(
                        schema=schema,
                        status=row.status,
                        gray_ratio=int(row.gray_ratio or 0),
                        version=int(row.version),
                    )
                )
            if parsed:
                index[row_key] = parsed
        self._db_index = index
        self._db_signature = signature
        self._db_loaded_at = self._clock()
        self._db_error = ""

    def _maybe_reload_db(self, force: bool) -> None:
        now = self._clock()
        if not force and self._db_index is not None:
            if (now - self._db_checked_at) < self._poll_seconds:
                return
            if (now - self._db_loaded_at) > self._ttl_seconds and self._ttl_seconds > 0:
                force = True
        self._db_checked_at = now
        self._load_db(force=force or self._db_index is None)

    # ---------- 对外 ----------
    def reload(self, force: bool = False) -> None:
        """刷新缓存。force=True 会跳过轮询间隔（管理端发布后主动预热用）。"""
        with self._lock:
            now = self._clock()
            if force or (now - self._file_checked_at) >= self.FILE_CHECK_SECONDS:
                self._file_checked_at = now
                signature = self._signature_of()
                if force or signature != self._file_signature:
                    self._file_signature = signature
                    self._load_files()
            self._maybe_reload_db(force)

    def resolve(
        self, form_key: Optional[str], user_key: Optional[str] = None, version: Optional[int] = None
    ) -> Optional[Schema]:
        """按「版本 pin > 灰度 > online > 高版本 gray > YAML」解析出实际生效的 Schema。"""
        key = (form_key or "").strip()
        if not key:
            return None
        self.reload()
        records = self._db_index.get(key) or []
        picked: Optional[Schema] = None
        if records:
            if version is not None:
                for record in records:
                    if record.version == int(version):
                        picked = record.schema
                        break
            if picked is None:
                online = [r for r in records if r.status == "online"]
                grays = [r for r in records if r.status == "gray" and r.gray_ratio > 0]
                for record in grays:
                    if in_gray(key, user_key or "", record.gray_ratio):
                        picked = record.schema
                        break
                if picked is None and online:
                    picked = online[0].schema
                if picked is None and grays:
                    picked = grays[0].schema
        if picked is None:
            picked = self._file_schemas.get(key)
        return picked

    # 兼容旧签名：get(form_key) 等价于 resolve 的 online/兜底结果
    def get(self, form_key: Optional[str], user_key: Optional[str] = None, version: Optional[int] = None):
        return self.resolve(form_key, user_key=user_key, version=version)

    def all_schemas(self, user_key: Optional[str] = None) -> List[Schema]:
        self.reload()
        keys = sorted(set(self._db_index or {}) | set(self._file_schemas))
        result: List[Schema] = []
        for key in keys:
            schema = self.resolve(key, user_key=user_key)
            if schema is not None:
                result.append(schema)
        return result

    def keys(self) -> List[str]:
        self.reload()
        return sorted(set(self._db_index or {}) | set(self._file_schemas))

    def versions(self, form_key: str) -> List[Dict[str, Any]]:
        """列出版本（排障 / 管理端核对侧车实际看到的内容用）。"""
        self.reload()
        records = (self._db_index or {}).get((form_key or "").strip()) or []
        return [
            {
                "version": record.version,
                "status": record.status,
                "grayRatio": record.gray_ratio,
                "fieldCount": len(record.schema.fields),
            }
            for record in records
        ]

    def score_text(self, text: str, user_key: Optional[str] = None) -> List[Dict[str, Any]]:
        """按关键词命中数给候选表单打分（0~1），用于「未指定表单」时的路由与歧义判定。"""
        lowered = (text or "").lower()
        scored: List[Dict[str, Any]] = []
        for schema in self.all_schemas(user_key=user_key):
            hits = [kw for kw in schema.keywords if kw and kw.lower() in lowered]
            if not hits:
                continue
            score = min(0.95, 0.45 + 0.2 * len(hits))
            scored.append(
                {
                    "formKey": schema.form_key,
                    "formTitle": schema.title,
                    "routePath": schema.route_path,
                    "score": round(score, 2),
                    "reason": "命中关键词：" + "、".join(hits[:4]),
                }
            )
        scored.sort(key=lambda item: item["score"], reverse=True)
        return scored

    # ---------- 可观测性 ----------
    def describe(self) -> Dict[str, Any]:
        self.reload()
        return {
            "schemaDir": self._dir,
            "fileSchemas": sorted(self._file_schemas),
            "dbSchemas": sorted(self._db_index or {}),
            "dbSource": getattr(self._store, "describe", "none"),
            "dbSignature": self._db_signature,
            "dbError": self._db_error,
            "pollSeconds": self._poll_seconds,
        }

    def refresh(self, force: bool = True) -> None:
        """管理端发布/下线后按需预热（也用于验收脚本缩短等待）。"""
        self.reload(force=force)


_REGISTRY: Optional[SchemaRegistry] = None
_REGISTRY_LOCK = threading.Lock()


def build_registry() -> SchemaRegistry:
    """按配置装配注册表（唯一入口，测试可直接构造 SchemaRegistry）。"""
    from ..settings import get_settings
    from .schema_db import build_store

    cfg = get_settings()
    return SchemaRegistry(
        schema_dir=cfg.schema_dir,
        store=build_store(cfg),
        poll_seconds=cfg.schema_db_poll_seconds,
        ttl_seconds=cfg.schema_db_ttl_seconds,
    )


def get_registry() -> SchemaRegistry:
    """进程内单例注册表（首次访问时按配置加载，DB 不可用自动降级为 YAML）。"""
    global _REGISTRY
    if _REGISTRY is None:
        with _REGISTRY_LOCK:
            if _REGISTRY is None:
                _REGISTRY = build_registry()
    return _REGISTRY


def validate_schema_text(yaml_text: str) -> List[str]:
    """发布/保存草稿前的硬校验入口：返回错误列表，非空即不允许发布。

    与 parse_schema 的运行期容错不同，这里直接检查原始 YAML dict，任何非法 type、
    非法 provider、缺失 dictType 等都不会被悄悄降级后漏检。
    """
    import yaml as _yaml

    try:
        raw = _yaml.safe_load(yaml_text or "") or {}
    except Exception as exc:
        return ["YAML 语法错误：%s" % exc.__class__.__name__]
    if not isinstance(raw, dict):
        return ["Schema 顶层必须是对象"]
    errors: List[str] = []
    if not str(raw.get("formKey") or raw.get("form_key") or "").strip():
        errors.append("缺少 formKey")
    prop_set: set = set()
    for item in raw.get("fields") or []:
        if not isinstance(item, dict):
            errors.append("字段定义必须是对象")
            continue
        prop = str(item.get("prop") or "").strip()
        ft = str(item.get("type") or "text").strip().lower()
        if not prop:
            errors.append("存在未声明 prop 的字段")
        if prop in prop_set:
            errors.append("字段重复：%s" % prop)
        prop_set.add(prop)
        if ft not in ALLOWED_TYPES:
            errors.append("字段 %s：不支持的 type %s" % (prop, ft))
        if ft == "datasource" and not str(item.get("provider") or "").strip():
            errors.append("字段 %s：datasource 必须声明 provider" % prop)
        if ft == "dict" and not str(item.get("dictType") or item.get("dict_type") or item.get("dict") or "").strip():
            errors.append("字段 %s：dict 必须声明非空 dictType（或别名 dict）" % prop)
        if ft == "array" and not item.get("items"):
            errors.append("字段 %s：array 必须声明 items" % prop)
    parsed = parse_yaml_text(yaml_text, "validate")
    if parsed is None and yaml_text.strip():
        # 解析为 None 且上面未捕获具体原因
        if not any("字段重复" in e or "缺少 formKey" in e for e in errors):
            errors.append("YAML 解析失败或 formKey 非法")
    elif parsed is not None:
        for msg in validate_schema(parsed):
            if msg not in errors:
                errors.append(msg)
    return errors
