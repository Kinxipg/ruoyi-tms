"""会话状态存储：LangGraph checkpointer + 会话元数据（TTL 清理的唯一入口）。

为什么不自己写会话表：
- 一轮对话在图上会**反复被中断/恢复**，每次恢复都要把 state 精确还原到「interrupt 之前」；
  这正是 checkpointer 的职责（原子追加 + 按 checkpoint_id 回放）。
- 换存储只应该改这一个文件：`postgres`（答辩态）/ `sqlite`（无 Docker 兜底）/ `memory`（测试）。

三个后端的取舍：
- postgres：唯一满足「Java 重启/侧车重启后会话仍在」的实现，也是用户选定的方案。
- sqlite：本机没起 Docker 时的降级路径，行为一致（同为 LangGraph 官方 saver）。
- memory：**测试专用**，进程退出即失，绝不允许出现在生产配置里（启动会告警）。

⚠️ Windows 关键约束：postgres 后端依赖 psycopg 异步，而 psycopg 异步**不支持**
ProactorEventLoop。侧车必须用 `scripts/run-assistant.py` 启动（显式 SelectorEventLoop），
否则启动即 `psycopg.InterfaceError`。sqlite/memory 后端没有这个限制。
"""

import logging
import os
import re
import time
from typing import Any, Dict, List, Optional

from ..settings import get_settings

logger = logging.getLogger("assistant.store")

META_TABLE = "tms_session_meta"


def _mask_dsn(dsn: str) -> str:
    """日志里打印 DSN 必须抹掉口令：postgresql://user:pwd@host/db → user:***@host/db。"""
    return re.sub(r"(://[^:/@]+:)[^@]*(@)", r"\1***\2", dsn or "")


class SessionStore:
    """会话存储门面。生命周期由 FastAPI lifespan 控制（open/close）。"""

    def __init__(self) -> None:
        settings = get_settings()
        self.backend: str = settings.state_backend
        self.dsn: str = settings.state_dsn
        self.sqlite_path: str = settings.state_sqlite_path
        self.pool_size: int = settings.state_pool_size
        self.ttl_seconds: int = settings.session_ttl_seconds

        self._saver: Any = None
        self._pool: Any = None
        self._sqlite_conn: Any = None
        self._memory_meta: Dict[str, Dict[str, Any]] = {}
        self._opened: bool = False
        # 实际生效的后端（postgres 连不上时降级为 sqlite，这里记录真相，供 /internal/detail 暴露）
        self.backend_effective: str = ""
        # 最近一次打开失败的原因（排障用；只含异常文本，不含用户数据）
        self.last_error: str = ""

    # ------------------------------------------------------------------ #
    # 生命周期
    # ------------------------------------------------------------------ #
    async def open(self) -> None:
        if self._opened:
            return
        if self.backend == "postgres":
            try:
                await self._open_postgres()
            except Exception as exc:  # noqa: BLE001 - 连不上就必须降级，不能让整个侧车起不来
                self.last_error = f"{type(exc).__name__}: {exc}"[:300]
                logger.error(
                    "Postgres checkpointer 初始化失败（%s），降级为 sqlite。"
                    "答辩/演示前请确认容器 tms-agent-pg 在跑：%s",
                    exc,
                    _mask_dsn(self.dsn),
                )
                await self._close_quietly()
                await self._open_sqlite()
        elif self.backend == "memory":
            await self._open_memory()
            logger.warning("会话后端 = memory：仅用于测试，进程退出即丢会话，生产禁止使用！")
        else:
            await self._open_sqlite()
        self._opened = True
        logger.info("会话存储就绪：requested=%s effective=%s", self.backend, self.backend_effective)

    async def _open_postgres(self) -> None:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import AsyncConnectionPool

        self._pool = AsyncConnectionPool(
            conninfo=self.dsn,
            max_size=self.pool_size,
            open=False,
            kwargs={
                "autocommit": True,
                "prepare_threshold": 0,
                "row_factory": dict_row,
            },
        )
        await self._pool.open(wait=True, timeout=10)
        self._saver = AsyncPostgresSaver(self._pool)
        await self._saver.setup()  # 建 checkpoints/checkpoint_blobs/checkpoint_writes/checkpoint_migrations
        async with self._pool.connection() as conn:
            await conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {META_TABLE} (
                    session_id  TEXT PRIMARY KEY,
                    user_key    TEXT,
                    form_key    TEXT,
                    turn        INTEGER DEFAULT 0,
                    created_at  DOUBLE PRECISION NOT NULL,
                    updated_at  DOUBLE PRECISION NOT NULL
                )
                """
            )
            await conn.execute(
                f"CREATE INDEX IF NOT EXISTS idx_{META_TABLE}_updated ON {META_TABLE} (updated_at)"
            )
        self.backend_effective = "postgres"

    async def _open_sqlite(self) -> None:
        import aiosqlite
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        path = self.sqlite_path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        self._sqlite_conn = await aiosqlite.connect(path)
        await self._sqlite_conn.execute("PRAGMA journal_mode=WAL")
        await self._sqlite_conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {META_TABLE} (
                session_id  TEXT PRIMARY KEY,
                user_key    TEXT,
                form_key    TEXT,
                turn        INTEGER DEFAULT 0,
                created_at  REAL NOT NULL,
                updated_at  REAL NOT NULL
            )
            """
        )
        await self._sqlite_conn.commit()
        self._saver = AsyncSqliteSaver(self._sqlite_conn)
        await self._saver.setup()
        self.backend_effective = "sqlite"

    async def _open_memory(self) -> None:
        from langgraph.checkpoint.memory import InMemorySaver

        self._saver = InMemorySaver()
        self._memory_meta = {}
        self.backend_effective = "memory"

    async def _close_quietly(self) -> None:
        try:
            if self._pool is not None:
                await self._pool.close()
        except Exception:  # pragma: no cover
            pass
        try:
            if self._sqlite_conn is not None:
                await self._sqlite_conn.close()
        except Exception:  # pragma: no cover
            pass
        self._pool = None
        self._sqlite_conn = None
        self._saver = None

    async def close(self) -> None:
        await self._close_quietly()
        self._opened = False

    # ------------------------------------------------------------------ #
    # 访问器
    # ------------------------------------------------------------------ #
    @property
    def saver(self) -> Any:
        if self._saver is None:
            raise RuntimeError("SessionStore 尚未初始化（lifespan 里忘调 open()？）")
        return self._saver

    @property
    def ready(self) -> bool:
        return self._opened and self._saver is not None

    # ------------------------------------------------------------------ #
    # 元数据：touch / sweep / delete
    # ------------------------------------------------------------------ #
    async def touch(
        self,
        session_id: str,
        user_key: str = "",
        form_key: Optional[str] = None,
        turn: int = 0,
    ) -> None:
        """登记/刷新会话活跃时间（TTL 判定的唯一依据）。"""
        now = time.time()
        backend = self.backend_effective
        if backend == "postgres":
            async with self._pool.connection() as conn:
                await conn.execute(
                    f"""
                    INSERT INTO {META_TABLE} (session_id, user_key, form_key, turn, created_at, updated_at)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (session_id) DO UPDATE
                       SET updated_at = EXCLUDED.updated_at,
                           turn       = GREATEST({META_TABLE}.turn, EXCLUDED.turn),
                           form_key   = COALESCE(EXCLUDED.form_key, {META_TABLE}.form_key)
                    """,
                    (session_id, user_key, form_key, turn, now, now),
                )
        elif backend == "sqlite":
            await self._sqlite_conn.execute(
                f"""
                INSERT INTO {META_TABLE} (session_id, user_key, form_key, turn, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    turn       = MAX({META_TABLE}.turn, excluded.turn),
                    form_key   = COALESCE(excluded.form_key, {META_TABLE}.form_key)
                """,
                (session_id, user_key, form_key, turn, now, now),
            )
            await self._sqlite_conn.commit()
        else:
            item = self._memory_meta.get(session_id) or {
                "session_id": session_id,
                "created_at": now,
                "turn": 0,
            }
            item.update(
                {
                    "user_key": user_key,
                    "form_key": form_key or item.get("form_key"),
                    "turn": max(int(item.get("turn") or 0), int(turn or 0)),
                    "updated_at": now,
                }
            )
            self._memory_meta[session_id] = item

    async def list_expired(self, now: Optional[float] = None) -> List[str]:
        cutoff = (now or time.time()) - self.ttl_seconds
        backend = self.backend_effective
        if backend == "postgres":
            async with self._pool.connection() as conn:
                cur = await conn.execute(
                    f"SELECT session_id FROM {META_TABLE} WHERE updated_at < %s", (cutoff,)
                )
                rows = await cur.fetchall()
            return [row["session_id"] for row in rows]
        if backend == "sqlite":
            cur = await self._sqlite_conn.execute(
                f"SELECT session_id FROM {META_TABLE} WHERE updated_at < ?", (cutoff,)
            )
            rows = await cur.fetchall()
            return [row[0] for row in rows]
        return [sid for sid, item in self._memory_meta.items() if float(item.get("updated_at", 0)) < cutoff]

    async def delete(self, session_id: str) -> None:
        """删会话：先删 checkpoint 线程，再删元数据（顺序反了会留下无主 checkpoint）。"""
        try:
            await self.saver.adelete_thread(session_id)
        except Exception as exc:  # noqa: BLE001 - 会话可能本来就不存在
            logger.debug("删除 checkpoint 线程失败（可忽略）：%s", exc)
        backend = self.backend_effective
        if backend == "postgres":
            async with self._pool.connection() as conn:
                await conn.execute(f"DELETE FROM {META_TABLE} WHERE session_id = %s", (session_id,))
        elif backend == "sqlite":
            await self._sqlite_conn.execute(
                f"DELETE FROM {META_TABLE} WHERE session_id = ?", (session_id,)
            )
            await self._sqlite_conn.commit()
        else:
            self._memory_meta.pop(session_id, None)

    async def sweep(self, now: Optional[float] = None) -> int:
        """清理过期会话，返回清理条数。由后台任务每 sweep_seconds 调一次。

        `now` 只为测试注入假时间用（真跑时永远是 None → time.time()）：
        TTL 逻辑不能靠"等 30 分钟"来验证，那样没人会跑第二次。
        """
        try:
            expired = await self.list_expired(now)
        except Exception as exc:  # noqa: BLE001 - 清理失败不能影响主链路
            logger.warning("过期会话扫描失败：%s", exc)
            return 0
        cleaned = 0
        for session_id in expired:
            try:
                await self.delete(session_id)
                cleaned += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("删除过期会话失败 session=%s：%s", session_id[:8], exc)
        if cleaned:
            logger.info("已清理 %d 个过期会话（TTL=%ss）", cleaned, self.ttl_seconds)
        return cleaned

    async def snapshot_meta(self, session_id: str) -> Optional[Dict[str, Any]]:
        """给 `GET /chat/{id}` 用：会话是否存在 + 最后活跃时间。"""
        backend = self.backend_effective
        if backend == "postgres":
            async with self._pool.connection() as conn:
                cur = await conn.execute(
                    f"SELECT session_id, user_key, form_key, turn, created_at, updated_at"
                    f" FROM {META_TABLE} WHERE session_id = %s",
                    (session_id,),
                )
                row = await cur.fetchone()
            return dict(row) if row else None
        if backend == "sqlite":
            cur = await self._sqlite_conn.execute(
                f"SELECT session_id, user_key, form_key, turn, created_at, updated_at"
                f" FROM {META_TABLE} WHERE session_id = ?",
                (session_id,),
            )
            row = await cur.fetchone()
            if not row:
                return None
            keys = ("session_id", "user_key", "form_key", "turn", "created_at", "updated_at")
            return dict(zip(keys, row))
        return self._memory_meta.get(session_id)


_store: Optional[SessionStore] = None


def get_store() -> SessionStore:
    """进程内单例：FastAPI lifespan 里 open()，测试里可替换。"""
    global _store
    if _store is None:
        _store = SessionStore()
    return _store


def reset_store() -> None:
    """测试用：丢掉单例，让下一个用例拿到干净实例。"""
    global _store
    _store = None
