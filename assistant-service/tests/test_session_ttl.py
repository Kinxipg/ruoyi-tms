"""TTL：30 分钟不动的会话必须被**物理删除**，不是"标记过期"。

这一条是需求里的硬指标（会话流失效 + 隐私留存最短期），所以测试不看接口返回，
而是直接去 SQLite 文件里数：checkpoint 行有没有少、明文有没有留。
"""

import asyncio
import glob
import os
import time

import pytest

from app import settings as settings_module
from app.graph.runner import ChatRunner, ChatSessionMissing
from app.graph.store import SessionStore
from app.models import ChatRequest

VALID_ID = "11010519491231002X"
LICENSE_NO = "D370200123456"
FULL_TEXT = (
    "张伟，手机 13800138000，身份证 " + VALID_ID + "，"
    "驾驶证号 " + LICENSE_NO + "，准驾车型 C1，有效期 2029-08-31"
)


def run(coro):
    return asyncio.run(coro)


@pytest.fixture()
def sqlite_store(tmp_path, monkeypatch):
    settings = settings_module.get_settings()
    db_path = str(tmp_path / "session.sqlite")
    monkeypatch.setattr(settings, "state_backend", "sqlite", raising=False)
    monkeypatch.setattr(settings, "state_sqlite_path", db_path, raising=False)
    monkeypatch.setattr(settings, "session_ttl_seconds", 1800, raising=False)
    return SessionStore(), db_path


def test_expired_session_is_physically_deleted(sqlite_store):
    store, db_path = sqlite_store

    async def scenario():
        await store.open()
        runner = ChatRunner(store)
        reply = await runner.start(ChatRequest(text=FULL_TEXT, formKey="driver"), user_key="u1")
        sid = reply.sessionId

        # 会话活着：checkpoint 在、元数据在
        assert (await store.snapshot_meta(sid)) is not None
        state_before = await runner.graph.aget_state(runner._config(sid))
        assert state_before.values

        # 假时间推进到 TTL 之后（不真等 30 分钟）
        cleaned = await store.sweep(now=time.time() + store.ttl_seconds + 60)
        assert cleaned == 1

        # 元数据没了
        assert (await store.snapshot_meta(sid)) is None
        # checkpoint 线程也没了：再 resume 必须当作"会话不存在"，而不是"已结束"
        state_after = await runner.graph.aget_state(runner._config(sid))
        assert not state_after.values
        with pytest.raises(ChatSessionMissing):
            await runner.resume(sid, {"text": "还在吗"})
        await store.close()
        return db_path

    db_path = run(scenario())

    # 文件里不该留下任何明文个人数据（加密 + 删除双保险）
    blobs = b""
    for path in [db_path, db_path + "-wal", db_path + "-shm"]:
        if os.path.exists(path):
            with open(path, "rb") as fh:
                blobs += fh.read()
    assert VALID_ID.encode() not in blobs
    assert b"13800138000" not in blobs


def test_active_session_survives_sweep(sqlite_store):
    """没过期的会话不能被误杀：TTL 判定用 updated_at，不是创建时间。"""
    store, _ = sqlite_store

    async def scenario():
        await store.open()
        runner = ChatRunner(store)
        reply = await runner.start(ChatRequest(text="张伟", formKey="driver"), user_key="u1")
        assert await store.sweep(now=time.time()) == 0
        assert (await store.snapshot_meta(reply.sessionId)) is not None
        await store.close()

    run(scenario())


def test_sweep_is_safe_when_nothing_expired(sqlite_store):
    store, _ = sqlite_store

    async def scenario():
        await store.open()
        assert await store.sweep() == 0
        assert await store.sweep() == 0
        await store.close()

    run(scenario())


def test_no_stray_sqlite_files_after_close(sqlite_store, tmp_path):
    """关库要干净：WAL 文件收尾，避免下次启动读到旧日志。"""
    store, db_path = sqlite_store

    async def scenario():
        await store.open()
        await store.close()

    run(scenario())
    assert os.path.exists(db_path)
    assert not glob.glob(str(tmp_path / "*.sqlite-journal"))
