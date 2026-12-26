"""表单 Schema 的数据库来源（阶段二 v2 P0）。

职责与边界：
- 数据库 tms_form_schema 是权威源，`schemas_data/*.yaml` 退为「文件兜底 + 出厂默认」。
- 本模块只读：侧车永远不写 tms_form_schema，所有写操作走 Java 管理端（版本快照 + 状态流转）。
- pymysql 是可选依赖：未安装 / 连不上 / SQL 报错时一律降级为「仅 YAML」，
  并且告警只打一次，绝不让填报接口因为库不可用而 500。

灰度语义（与 registry.resolve 配合）：
- 同一 form_key 允许多条记录，status ∈ {online, gray, offline}（draft 不参与线上解析）。
- gray_ratio 表示「该版本覆盖的流量百分比」，按 sha256(form_key:user) % 100 落桶，稳定可复现。
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading
from typing import Any, Dict, List, NamedTuple, Optional

logger = logging.getLogger("assistant.registry")

# 参与线上解析的状态（draft 只在管理端预览）
LIVE_STATUS = ("online", "gray")

# 表名只允许合法标识符（来自配置，仍做一次校验）
_TABLE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


def _fmt_time(value: Any) -> str:
    """把 update_time 统一成 'YYYY-mm-dd HH:MM:SS' 字符串（None → 空串）。"""
    if not value:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value).strip()


class SchemaRow(NamedTuple):
    """tms_form_schema 的一行（只取解析需要的列）。"""

    schema_id: int
    form_key: str
    title: str
    version: int
    status: str
    gray_ratio: int
    yaml_text: str
    update_time: str


def gray_bucket(form_key: str, user_key: str) -> int:
    """稳定落桶：同一 (表单, 用户) 永远得到同一桶位，便于复现与排障。"""
    seed = "%s:%s" % (form_key or "", user_key or "")
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % 100


def in_gray(form_key: str, user_key: str, ratio: int) -> bool:
    """user 是否命中灰度（ratio<=0 恒不命中，>=100 恒命中）。"""
    if not user_key:
        return False
    ratio = max(0, min(100, int(ratio or 0)))
    if ratio <= 0:
        return False
    if ratio >= 100:
        return True
    return gray_bucket(form_key, user_key) < ratio


class SchemaDbStore:
    """tms_form_schema 只读访问（每次调用短连接，低频、无连接池负担）。"""

    def __init__(
        self,
        host: str,
        port: int,
        user: str,
        password: str,
        database: str,
        table: str = "tms_form_schema",
        connect_timeout: int = 3,
    ) -> None:
        self._host = host
        self._port = int(port)
        self._user = user
        self._password = password
        self._database = database
        self._table = table
        self._connect_timeout = connect_timeout
        self._warned = False
        self._lock = threading.Lock()

    # ---------- 基础设施 ----------
    def _connect(self):
        import pymysql  # 延迟导入：未安装时由调用方降级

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
                logger.debug("schema DB 仍不可用：%s", err)
                return
            self._warned = True
        logger.warning(
            "表单 Schema 数据库不可用，已降级为「仅 YAML 文件」：%s（数据库配置 %s@%s:%s/%s）",
            err,
            self._user,
            self._host,
            self._port,
            self._database,
        )

    def _query(self, sql: str, args: Optional[tuple] = None) -> List[tuple]:
        conn = None
        try:
            conn = self._connect()
            with conn.cursor() as cursor:
                # args 为 None 时不传，避免 pymysql 对 SQL 里的 % 做二次格式化
                if args:
                    cursor.execute(sql, args)
                else:
                    cursor.execute(sql)
                return list(cursor.fetchall())
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:  # pragma: no cover - 关闭失败不影响主流程
                    pass

    @property
    def describe(self) -> str:
        return "%s:%s/%s.%s" % (self._host, self._port, self._database, self._table)

    @property
    def _table_ref(self) -> str:
        """反引号表名（配置项只能是合法标识符，避免注入）。"""
        name = str(self._table or "").strip()
        if not _TABLE_NAME_RE.match(name):
            raise ValueError("非法的 schema 表名：%r" % (name,))
        return "`" + name + "`"

    # ---------- 读 ----------
    def signature(self) -> str:
        """轻量变更指纹：条数 + 最近更新时间，用于判定是否需要重载。"""
        rows = self._query(
            "SELECT COUNT(*), IFNULL(MAX(update_time), '') FROM "
            + self._table_ref
            + " WHERE del_flag = '0'"
        )
        count, latest = rows[0] if rows else (0, "")
        return "%s:%s" % (count, _fmt_time(latest))

    def fetch_rows(self) -> List[SchemaRow]:
        """取所有参与线上解析的版本（不含 draft、不含已删除）。"""
        placeholders = ",".join(["%s"] * len(LIVE_STATUS))
        sql = (
            "SELECT schema_id, form_key, IFNULL(form_title, ''), version, status, gray_ratio, "
            "yaml_content, IFNULL(update_time, '') FROM "
            + self._table_ref
            + " WHERE del_flag = '0' AND status IN ("
            + placeholders
            + ") ORDER BY form_key, version DESC"
        )
        rows = self._query(sql, tuple(LIVE_STATUS))
        result: List[SchemaRow] = []
        for row in rows:
            yaml_text = row[6]
            if isinstance(yaml_text, bytes):
                yaml_text = yaml_text.decode("utf-8", errors="replace")
            result.append(
                SchemaRow(
                    schema_id=int(row[0]),
                    form_key=str(row[1]).strip(),
                    title=str(row[2] or ""),
                    version=int(row[3]),
                    status=str(row[4] or "").lower(),
                    gray_ratio=int(row[5] or 0),
                    yaml_text=str(yaml_text or ""),
                    update_time=_fmt_time(row[7]),
                )
            )
        return result

    def ping(self) -> bool:
        try:
            self._query("SELECT 1")
            return True
        except Exception as err:  # pragma: no cover - 环境相关
            self._warn_once(err)
            return False


class NullSchemaStore:
    """显式关闭数据库来源时使用的空实现。"""

    describe = "disabled"

    def signature(self) -> str:
        return "disabled"

    def fetch_rows(self) -> List[SchemaRow]:
        return []

    def ping(self) -> bool:
        return True


def build_store(settings: Any) -> Any:
    """按配置构造 store；ASSISTANT_DB_ENABLED=0 时返回 NullSchemaStore。"""
    if not getattr(settings, "db_enabled", True):
        return NullSchemaStore()
    return SchemaDbStore(
        host=getattr(settings, "db_host", "127.0.0.1"),
        port=getattr(settings, "db_port", 3307),
        user=getattr(settings, "db_user", "root"),
        password=getattr(settings, "db_password", ""),
        database=getattr(settings, "db_name", "ry-vue"),
        table=getattr(settings, "db_schema_table", "tms_form_schema"),
        connect_timeout=int(getattr(settings, "db_connect_timeout", 3)),
    )


def rows_to_index(rows: List[SchemaRow]) -> Dict[str, List[SchemaRow]]:
    """按 form_key 分组，版本号降序（高版本优先）。"""
    index: Dict[str, List[SchemaRow]] = {}
    for row in rows:
        index.setdefault(row.form_key, []).append(row)
    for items in index.values():
        items.sort(key=lambda r: r.version, reverse=True)
    return index
