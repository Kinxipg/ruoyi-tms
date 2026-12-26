"""数据源 / 字典检索（v2 FR18 的 datasource、dict 两类字段）。

为什么放在侧车而不是让模型自己「记住」承运商：
- 承运商、车辆、司机、订单都是本系统里的权威数据，模型只能给出「用户说的是哪一家」的线索，
  最终落库的必须是主键（carrier_id / vehicle_id / dict_value），否则就是编造。
- 所以这里做的是「把自然语言线索解析成一批候选项」，解析结果为空就是查不到，
  不允许猜、不允许造（FR18 红线：查不到请用户手工选或先去新增）。

边界：
- 只读，且表名/列名全部来自代码里的 ProviderSpec 白名单，绝不拼接用户输入；
- 关键词一律走参数绑定；通配符在入参处转义，避免用户输入 "%" 把整表拖出来；
- 数据库不可用 → 抛 LookupUnavailable，由调用方降级成「需人工选择」，不 500、不猜。
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger("assistant.lookup")

# 单次检索最多回几个候选：给前端下拉/澄清用，太多等于没帮用户缩小范围
DEFAULT_LIMIT = 8
CACHE_TTL_SECONDS = 30.0
CACHE_MAX_ENTRIES = 512

# 省市区级联数据源（FR13）：静态行政区划数据，直接读仓库内的 pca-code 数据，
# 不查数据库、也不出网关——行政区划是公共只读数据，不涉及业务数据权限。
REGION_PROVIDERS = ("region:province", "region:city", "region:district")
_REGION_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "regions.json")
_REGION_CACHE = None

# 允许的表名/列名形状（ProviderSpec 是代码常量，这里再兜一层，防止有人从 YAML 传表名进来）
_IDENT_RE = None  # 延迟编译，避免 import 期多余工作


def _ident_ok(name: str) -> bool:
    import re

    global _IDENT_RE
    if _IDENT_RE is None:
        _IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
    return bool(_IDENT_RE.match(str(name or "")))


class LookupError_(Exception):
    """检索相关的基类异常（命名带下划线避免和内置冲突）。"""


class LookupUnknown(LookupError_):
    """声明了不存在的 provider：属于配置错误，应当在发布时被 schema 校验/测试挡住。"""


class LookupUnavailable(LookupError_):
    """数据源暂时不可用（库连不上/超时）：调用方必须降级而不是编造。"""


class LookupForbidden(LookupUnavailable):
    """当前用户对该数据源没有查看权限（401/403）：如实告知无权限，不得当作 0 条候选。"""


@dataclass(frozen=True)
class LookupOption:
    """一个候选项：value 落库，label 给人看。"""

    value: Any
    label: str
    extra: Dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        data = {"value": self.value, "label": self.label}
        if self.extra:
            data["extra"] = dict(self.extra)
        return data


@dataclass(frozen=True)
class ProviderSpec:
    """一张「可检索表」的声明式描述（列名全部是代码常量）。"""

    key: str
    table: str
    value_column: str
    label_column: str
    search_columns: Tuple[str, ...]
    display_columns: Tuple[Tuple[str, bool], ...] = ()  # (列名, 是否脱敏)
    where: Tuple[str, ...] = ("del_flag = '0'",)
    # 级联：父字段选中的值等于本表的哪一列（例如车辆按 carrier_id 过滤）
    parent_column: Optional[str] = None
    # 固定过滤：字典表按 dict_type 过滤，scope 由字段声明里的 dictType 传入
    scope_column: Optional[str] = None
    order_column: Optional[str] = None
    limit: int = DEFAULT_LIMIT


# ---------------------------------------------------------------------------
# Provider 白名单：新增数据源只加一条，不改检索逻辑
# ---------------------------------------------------------------------------
PROVIDERS: Dict[str, ProviderSpec] = {
    "carrier": ProviderSpec(
        key="carrier",
        table="tms_carrier",
        value_column="carrier_id",
        label_column="carrier_name",
        search_columns=("carrier_name", "carrier_code", "contact_person"),
        display_columns=(("carrier_code", False), ("contact_person", False)),
        order_column="carrier_name",
    ),
    "vehicle": ProviderSpec(
        key="vehicle",
        table="tms_vehicle",
        value_column="vehicle_id",
        label_column="plate_no",
        search_columns=("plate_no", "vehicle_type", "owner_name"),
        display_columns=(("vehicle_type", False), ("owner_name", False)),
        parent_column="carrier_id",
        order_column="plate_no",
    ),
    "driver": ProviderSpec(
        key="driver",
        table="tms_driver",
        value_column="driver_id",
        label_column="driver_name",
        search_columns=("driver_name", "phone", "license_no"),
        display_columns=(("phone", True),),
        parent_column="carrier_id",
        order_column="driver_name",
    ),
    "order": ProviderSpec(
        key="order",
        table="tms_order",
        value_column="order_id",
        label_column="order_no",
        search_columns=("order_no", "customer_name"),
        display_columns=(("customer_name", False),),
        order_column="order_no",
    ),
    "shipment": ProviderSpec(
        key="shipment",
        table="tms_shipment",
        value_column="shipment_id",
        label_column="shipment_no",
        search_columns=("shipment_no", "driver_name", "plate_no"),
        display_columns=(("driver_name", False), ("plate_no", False)),
        order_column="shipment_no",
    ),
    "dept": ProviderSpec(
        key="dept",
        table="sys_dept",
        value_column="dept_id",
        label_column="dept_name",
        search_columns=("dept_name",),
        parent_column="parent_id",
        order_column="dept_name",
    ),
    "post": ProviderSpec(
        key="post",
        table="sys_post",
        value_column="post_id",
        label_column="post_name",
        search_columns=("post_name", "post_code"),
        order_column="post_name",
    ),
    "user": ProviderSpec(
        key="user",
        table="sys_user",
        value_column="user_id",
        label_column="nick_name",
        search_columns=("nick_name", "user_name"),
        display_columns=(("user_name", False),),
        order_column="nick_name",
    ),
    "dict": ProviderSpec(
        key="dict",
        table="sys_dict_data",
        value_column="dict_value",
        label_column="dict_label",
        search_columns=("dict_label", "dict_value"),
        scope_column="dict_type",
        order_column="dict_sort",
        where=("status = '0'",),
    ),
}

# 级联行政区划数据源也纳入白名单（validate_schema 只认 PROVIDERS 里的 provider）。
# 它们不走 SQL：`_region_search` 直接从 app/data/regions.json 查。
for _region_provider in REGION_PROVIDERS:
    PROVIDERS[_region_provider] = ProviderSpec(
        key=_region_provider,
        table="region",
        value_column="name",
        label_column="name",
        search_columns=("name",),
    )


def _escape_like(keyword: str) -> str:
    """转义 LIKE 通配符：用户输入里的 % _ \\ 都当普通字符。"""
    text = str(keyword or "")
    for ch in ("\\", "%", "_"):
        text = text.replace(ch, "\\" + ch)
    return text


def _region_tree():
    """懒加载 pca-code 行政区划树（省 → 市 → 区县）。"""
    global _REGION_CACHE
    if _REGION_CACHE is None:
        import json

        with open(_REGION_FILE, encoding="utf-8") as fh:
            _REGION_CACHE = json.load(fh)
    return _REGION_CACHE


def _region_level(provider: str) -> int:
    return {"region:province": 0, "region:city": 1, "region:district": 2}.get(provider, -1)


def _region_name_match(name: str, keyword: str) -> bool:
    """行政区划名称支持「浙江」「浙江省」两种说法。"""
    name = str(name or "")
    keyword = str(keyword or "").strip()
    if not keyword:
        return True
    if keyword in name or name in keyword:
        return True
    for suffix in ("特别行政区", "自治区", "自治州", "地区", "省", "市", "区", "县", "旗"):
        if name.endswith(suffix) and keyword in name[: -len(suffix)]:
            return True
    return False


def _region_search(provider: str, keyword: str = "", limit: int = DEFAULT_LIMIT, parent_value: Any = None) -> List["LookupOption"]:
    """省市区三级级联检索。

    - region:province：在省级列表中按名称/代码找；
    - region:city：带 parent_value（省名或省代码）时只在该省下找；
    - region:district：带 parent_value（市名或市代码）时只在该市下找；父级未定则返回
      全部命中作候选（候选里带 province/city，前端点选后按显示写完整地名）。
    返回值 value 用中文全名（与页面 AddressUtils.parse 的结果一致），code 放 extra 供选择。
    """
    level = _region_level(provider)
    if level < 0:
        raise LookupUnknown("未知的数据源：%s" % provider)
    tree = _region_tree() or []
    kw = str(keyword or "").strip()
    parent = str(parent_value or "").strip()

    def _parent_ok(node: Dict[str, Any], parent_name: str) -> bool:
        return _region_name_match(node.get("name", ""), parent_name) or str(node.get("code", "")) == parent_name

    rows: List[Tuple[Any, str, Dict[str, Any]]] = []
    for prov in tree:
        if level == 0:
            if _region_name_match(prov.get("name", ""), kw):
                rows.append((prov.get("name"), prov.get("name"), {"code": prov.get("code", ""), "level": "province"}))
            continue
        if level == 1 and parent and not _parent_ok(prov, parent):
            continue
        for city in prov.get("children") or []:
            if level == 1:
                if _region_name_match(city.get("name", ""), kw):
                    rows.append((city.get("name"), city.get("name"),
                                 {"code": city.get("code", ""), "province": prov.get("name", ""), "level": "city"}))
                continue
            if parent and not _parent_ok(city, parent):
                continue
            for district in city.get("children") or []:
                if _region_name_match(district.get("name", ""), kw):
                    rows.append((district.get("name"), district.get("name"),
                                 {"code": district.get("code", ""), "province": prov.get("name", ""),
                                  "city": city.get("name", ""), "level": "district"}))

    # 精确命中优先，其次前缀命中，再其次包含
    def _score(item):
        name = str(item[0] or "")
        if not kw:
            return (2, 0, name)
        if name == kw or name == kw + "省" or name == kw + "市":
            return (0, len(name), name)
        if name.startswith(kw):
            return (1, len(name), name)
        return (2, len(name), name)

    rows.sort(key=_score)
    out: List["LookupOption"] = []
    for value, label, extra in rows[: max(1, min(int(limit or DEFAULT_LIMIT), 20))]:
        if level > 0 and extra.get("province"):
            label2 = "%s（%s%s）" % (label, extra.get("province", ""), ("·" + extra.get("city", "")) if extra.get("city") else "")
        else:
            label2 = label
        out.append(LookupOption(value=value, label=label2, extra=extra))
    return out


def _coerce_value(raw: Any) -> Any:
    """主键类列尽量还成 int，字典值（"0"、"LTL"）保持字符串。"""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return int(raw) if float(raw).is_integer() else raw
    text = str(raw)
    if text.isdigit() and str(int(text)) == text:
        return int(text)
    return text


def _mask_phone(value: Any) -> str:
    text = "" if value is None else str(value)
    if len(text) < 7:
        return text
    return text[:3] + "****" + text[-4:]


class OptionLookup:
    """检索入口：带 TTL 缓存、线程安全、只读。

    子类/替身（测试用）只要实现 `search` 即可；DB 相关逻辑集中在 `DbLookup`。
    """

    def search(
        self,
        provider: str,
        keyword: str = "",
        limit: int = DEFAULT_LIMIT,
        parent_value: Any = None,
        scope: Optional[str] = None,
    ) -> List[LookupOption]:
        raise NotImplementedError

    def describe(self) -> str:
        return self.__class__.__name__


class DbLookup(OptionLookup):
    """按 settings.db_* 直连 MySQL 的只读检索（与 schema_db 同一套连接参数）。"""

    def __init__(
        self,
        host: str,
        port: int,
        user: str,
        password: str,
        database: str,
        connect_timeout: int = 3,
    ) -> None:
        self._host = host
        self._port = int(port)
        self._user = user
        self._password = password
        self._database = database
        self._connect_timeout = connect_timeout
        self._cache: Dict[Tuple[Any, ...], Tuple[float, List[LookupOption]]] = {}
        self._lock = threading.Lock()
        self._warned = False

    def describe(self) -> str:
        return "%s:%s/%s" % (self._host, self._port, self._database)

    def _connect(self):
        import pymysql

        return pymysql.connect(
            host=self._host,
            port=self._port,
            user=self._user,
            password=self._password,
            database=self._database,
            charset="utf8mb4",
            connect_timeout=self._connect_timeout,
            read_timeout=self._connect_timeout,
            autocommit=True,
        )

    def _warn_once(self, err: Exception) -> None:
        with self._lock:
            if self._warned:
                logger.debug("数据源检索仍不可用：%s", err)
                return
            self._warned = True
        logger.warning(
            "数据源检索不可用，检索类字段将降级为「请手工选择」：%s（%s）", err, self.describe()
        )

    def _fetch(self, provider: str, keyword: str, limit: int, parent_value: Any, scope: Optional[str]):
        spec = PROVIDERS.get(provider)
        if spec is None:
            raise LookupUnknown("未知的数据源：%s" % provider)
        if provider in REGION_PROVIDERS:
            return _region_search(provider, keyword, limit, parent_value)
        for name in (spec.table, spec.value_column, spec.label_column, *spec.search_columns):
            if not _ident_ok(name):
                raise LookupUnknown("数据源 %s 的表/列名不合法：%r" % (provider, name))
        columns = [spec.value_column, spec.label_column]
        for column, _masked in spec.display_columns:
            if not _ident_ok(column):
                raise LookupUnknown("数据源 %s 的展示列不合法：%r" % (provider, column))
            if column not in columns:
                columns.append(column)

        where = list(spec.where)
        args: List[Any] = []
        if spec.scope_column:
            if not scope:
                raise LookupUnknown("数据源 %s 缺少 %s（字段未声明 dictType？）" % (provider, spec.scope_column))
            where.append("`%s` = %%s" % spec.scope_column)
            args.append(scope)
        if spec.parent_column and parent_value not in (None, ""):
            where.append("`%s` = %%s" % spec.parent_column)
            args.append(parent_value)

        like_clause = " OR ".join("`%s` LIKE %%s" % col for col in spec.search_columns)
        escaped = _escape_like(keyword)
        if escaped:
            where.append("(" + like_clause + ")")
            args.extend(["%" + escaped + "%"] * len(spec.search_columns))
        sql = (
            "SELECT "
            + ", ".join("`%s`" % c for c in columns)
            + " FROM `%s`" % spec.table
            + (" WHERE " + " AND ".join(where) if where else "")
        )
        order = "`%s`" % spec.order_column if spec.order_column else "`%s`" % spec.label_column
        if escaped:
            # 精确命中排前面：用户输「德邦」时别把「德邦冷链」排到「德邦物流」前
            sql += " ORDER BY CASE WHEN `%s` = %%s THEN 0 WHEN `%s` LIKE %%s THEN 1 ELSE 2 END, %s" % (
                spec.label_column,
                spec.label_column,
                order,
            )
            args.extend([keyword, keyword + "%"])
        else:
            sql += " ORDER BY " + order
        sql += " LIMIT %d" % max(1, min(int(limit or spec.limit), 20))

        conn = None
        try:
            conn = self._connect()
            with conn.cursor() as cursor:
                cursor.execute(sql, tuple(args))
                rows = list(cursor.fetchall())
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:  # pragma: no cover
                    pass

        options: List[LookupOption] = []
        for row in rows:
            value = _coerce_value(row[0])
            label = "" if row[1] is None else str(row[1]).strip()
            extra: Dict[str, Any] = {}
            for index, (column, masked) in enumerate(spec.display_columns, start=2):
                raw = row[index] if index < len(row) else None
                if raw in (None, ""):
                    continue
                text = str(raw).strip()
                extra[column] = _mask_phone(text) if masked else text
            if not label:
                continue
            # 展示名带上能区分同名项的信息，避免出现两个一模一样的下拉选项
            suffix = [str(v) for v in extra.values() if str(v) not in ("", "0")]
            display = label if not suffix else "%s（%s）" % (label, " · ".join(suffix))
            options.append(LookupOption(value=value, label=display, extra=extra))
        return options

    def search(
        self,
        provider: str,
        keyword: str = "",
        limit: int = DEFAULT_LIMIT,
        parent_value: Any = None,
        scope: Optional[str] = None,
    ) -> List[LookupOption]:
        key = (provider, str(keyword or "").strip(), int(limit or DEFAULT_LIMIT), str(parent_value or ""), str(scope or ""))
        now = time.time()
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > now:
                return list(hit[1])
        try:
            options = self._fetch(provider, str(keyword or "").strip(), limit, parent_value, scope)
        except LookupUnknown:
            raise
        except Exception as err:  # 连接失败 / SQL 错 / 表不存在
            self._warn_once(err)
            raise LookupUnavailable("数据源 %s 暂不可用" % provider) from err
        with self._lock:
            if len(self._cache) >= CACHE_MAX_ENTRIES:
                # 简单粗暴的容量控制：清掉整张表，比按 LRU 维护更不容易出错
                self._cache.clear()
            self._cache[key] = (now + CACHE_TTL_SECONDS, list(options))
        return options


class HttpLookup(OptionLookup):
    """经 Java 网关白名单端点检索（v2 红线 10：侧车不直连业务数据库）。

    - 每次请求携带 X-Assistant-Key（服务间认证）+ X-User-Token（当前用户登录 token）；
    - 网关再用该用户 token 调原业务列表接口，原生执行 @PreAuthorize 与数据权限；
    - 缓存 key 含当前用户身份摘要（token/user_key 的 SHA-256 前缀），不同用户绝不串缓存；
    - 401/403 返回 LookupForbidden，由上层提示「无权限请手工选择」，绝不当作 0 条候选；
    - region 为公共静态行政区划：优先走 Java 网关，网关网络不可达时回退本地静态文件（不涉及业务数据权限）。
    """

    def __init__(self, base_url: str, internal_key: str, timeout: float = 3.0) -> None:
        self._base_url = str(base_url or "http://127.0.0.1:8082").rstrip("/")
        self._internal_key = internal_key
        self._timeout = float(timeout)
        self._cache: Dict[Tuple[Any, ...], Tuple[float, List[LookupOption]]] = {}
        self._lock = threading.Lock()

    def describe(self) -> str:
        return "gateway:%s" % self._base_url

    def search(
        self,
        provider: str,
        keyword: str = "",
        limit: int = DEFAULT_LIMIT,
        parent_value: Any = None,
        scope: Optional[str] = None,
    ) -> List[LookupOption]:
        from . import user_context

        provider = str(provider or "").strip()
        if provider not in PROVIDERS:
            raise LookupUnknown("未知的数据源：%s" % provider)
        token = user_context.current_token()
        roles = user_context.current_roles()
        digest = user_context.identity_digest(token=token)
        key = (provider, str(keyword or "").strip(), int(limit or DEFAULT_LIMIT),
               str(parent_value or ""), str(scope or ""), digest)
        now = time.time()
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > now:
                return list(hit[1])
        try:
            options = self._fetch(provider, str(keyword or "").strip(), limit, parent_value, scope, token, roles)
        except LookupForbidden:
            raise
        except LookupUnavailable:
            if provider in REGION_PROVIDERS:
                return _region_search(provider, keyword, limit, parent_value)
            raise
        except Exception as err:  # 网关没起 / 超时 / 返回错误
            raise LookupUnavailable("数据源 %s 暂不可用" % provider) from err
        with self._lock:
            if len(self._cache) >= CACHE_MAX_ENTRIES:
                self._cache.clear()
            self._cache[key] = (now + CACHE_TTL_SECONDS, list(options))
        return options

    def _fetch(self, provider, keyword, limit, parent_value, scope, token, roles) -> List[LookupOption]:
        import httpx

        if provider not in PROVIDERS:
            raise LookupUnknown("未知的数据源：%s" % provider)
        if provider == "dict" and not scope:
            raise LookupUnknown("数据源 dict 缺少 dictType（字段未声明 dictType？）")
        if provider not in REGION_PROVIDERS and not token:
            raise LookupForbidden("缺少当前用户登录令牌，业务数据源不匿名检索")

        params = {
            "provider": provider,
            "keyword": keyword or "",
            "limit": max(1, min(int(limit or DEFAULT_LIMIT), 20)),
        }
        if parent_value not in (None, ""):
            params["parentValue"] = str(parent_value)
        if scope:
            params["scope"] = str(scope)
        url = self._base_url + "/tms/assistant/internal/lookup"
        headers = {
            "X-Assistant-Key": self._internal_key,
            "Accept": "application/json",
            "X-Trace-Id": user_trace_id(),
        }
        if token:
            headers["X-User-Token"] = token
            headers["Authorization"] = token if token.lower().startswith("bearer ") else "Bearer " + token
        if roles:
            headers["X-User-Roles"] = ",".join(roles)

        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.get(url, params=params, headers=headers)
        except Exception as exc:
            if provider in REGION_PROVIDERS:
                return _region_search(provider, keyword, limit, parent_value)
            raise LookupUnavailable("数据源 %s 网关不可达" % provider) from exc

        if resp.status_code in (401, 403):
            try:
                body = resp.json()
            except Exception:
                body = {}
            if body.get("code") in (401, 403) or resp.status_code == 403:
                raise LookupForbidden(str(body.get("msg") or "当前账号无该数据源查看权限"))
            raise LookupForbidden("当前账号无该数据源查看权限，请重新登录")
        if resp.status_code >= 400:
            raise LookupUnavailable("数据源 %s 网关返回 HTTP %s" % (provider, resp.status_code))
        try:
            payload = resp.json()
        except Exception as exc:
            raise LookupUnavailable("lookup 网关响应非 JSON") from exc
        if isinstance(payload, dict) and payload.get("code") in (401, 403):
            raise LookupForbidden(str(payload.get("msg") or "当前账号无该数据源查看权限"))
        if not isinstance(payload, dict) or payload.get("code") != 200:
            raise LookupUnavailable("lookup 网关 code=%s" % (payload or {}).get("code"))
        data = payload.get("data") or {}
        if not isinstance(data, dict):
            raise LookupUnavailable("lookup 网关 data 结构异常")
        options: List[LookupOption] = []
        for item in data.get("options") or []:
            if not isinstance(item, dict):
                continue
            label = str(item.get("label") or "").strip()
            if not label:
                continue
            extra = item.get("extra") or {}
            if not isinstance(extra, dict):
                extra = {"detail": extra}
            options.append(LookupOption(value=_coerce_value(item.get("value")), label=label, extra=extra))
        return options


def user_trace_id() -> str:
    from . import user_context

    return user_context.current_trace_id()


class NullLookup(OptionLookup):
    """显式关闭检索（测试/离线演示）：任何检索都当作「查不到」。"""

    def search(self, provider, keyword="", limit=DEFAULT_LIMIT, parent_value=None, scope=None):
        return []

    def describe(self) -> str:
        return "disabled"


_LOOKUP: Optional[OptionLookup] = None
_LOOKUP_LOCK = threading.Lock()


def build_lookup(settings: Any) -> OptionLookup:
    """按配置构造检索器。

    红线 10：默认（且生产强制）走 Java 网关白名单端点，Python 永不直连业务库检索。
    只有测试显式设置 ASSISTANT_ALLOW_DIRECT_DB_LOOKUP=1 且 gateway_base_url 置空时才构造 DbLookup。
    """
    gateway = (getattr(settings, "gateway_base_url", "") or "http://127.0.0.1:8082").strip()
    allow_db = str(os.environ.get("ASSISTANT_ALLOW_DIRECT_DB_LOOKUP", "0")).strip() == "1"
    if gateway and not (allow_db and not getattr(settings, "gateway_base_url", "")):
        return HttpLookup(
            base_url=gateway,
            internal_key=getattr(settings, "internal_key", ""),
            timeout=float(getattr(settings, "gateway_lookup_timeout", 3.0)),
        )
    if not allow_db:
        return HttpLookup(base_url="http://127.0.0.1:8082", internal_key=getattr(settings, "internal_key", ""))
    return DbLookup(
        host=getattr(settings, "db_host", "127.0.0.1"),
        port=getattr(settings, "db_port", 3307),
        user=getattr(settings, "db_user", "root"),
        password=getattr(settings, "db_password", ""),
        database=getattr(settings, "db_name", "ry-vue"),
        connect_timeout=int(getattr(settings, "db_connect_timeout", 3)),
    )


def get_lookup() -> OptionLookup:
    """进程内单例（测试用 set_lookup 替换）。"""
    global _LOOKUP
    if _LOOKUP is None:
        with _LOOKUP_LOCK:
            if _LOOKUP is None:
                from app.settings import get_settings

                _LOOKUP = build_lookup(get_settings())
    return _LOOKUP


def set_lookup(lookup: Optional[OptionLookup]) -> None:
    """替换/清空单例（测试夹具用）。"""
    global _LOOKUP
    with _LOOKUP_LOCK:
        _LOOKUP = lookup


def provider_keys() -> Iterable[str]:
    return tuple(PROVIDERS.keys())
