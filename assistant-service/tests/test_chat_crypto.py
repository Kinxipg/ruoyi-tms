"""会话加密：落盘是密文、出参是明文。

这一层必须单独测死，因为它的失败方式是「静默的」——功能全对，只是磁盘上
多了一份明文身份证号，跑测试看不出来，出事时才知道。
"""

import asyncio

from langgraph.checkpoint.memory import InMemorySaver

from app.graph.build import build_graph
from app.graph.crypto import is_sealed, open_state, open_text, seal_dict_all, seal_text
from app.graph.state import empty_state
from app.graph.store import SessionStore
from app.graph.runner import ChatRunner

VALID_ID = "11010519491231002X"
LICENSE_NO = "D370200123456"
FULL_TEXT = (
    "张伟，手机 13800138000，身份证 " + VALID_ID + "，"
    "驾驶证号 " + LICENSE_NO + "，准驾车型 C1，有效期 2029-08-31"
)


def run(coro):
    return asyncio.run(coro)


def _config(sid: str):
    return {"configurable": {"thread_id": sid}}


# --------------------------------------------------------------------------- #
# 编解码本身
# --------------------------------------------------------------------------- #
def test_seal_and_open_roundtrip():
    token = seal_text(VALID_ID)
    assert token.startswith("enc:v1:")
    assert VALID_ID not in token
    assert open_text(token) == VALID_ID


def test_seal_is_idempotent():
    """同一格被加密两次就会解不开，所以必须幂等。"""
    once = seal_text(VALID_ID)
    assert seal_text(once) == once


def test_open_with_wrong_key_returns_empty_not_garbage():
    token = seal_text("13800138000", secret="key-a")
    # key 换了：宁可当「无值」，也绝不返回半截乱码（那会被当成真实字段回填）
    assert open_text(token, secret="key-b") == ""


def test_seal_dict_all_covers_current_values():
    sealed = seal_dict_all({"driverName": "王老五", "phone": "13800138000"})
    assert all(is_sealed(v) for v in sealed.values())
    assert open_state({"current_values": sealed})["current_values"]["phone"] == "13800138000"


# --------------------------------------------------------------------------- #
# 落盘实测：checkpoint 里必须是密文
# --------------------------------------------------------------------------- #
def test_checkpoint_stores_ciphertext_not_plaintext():
    async def scenario():
        graph = build_graph(InMemorySaver())
        cfg = _config("thread-crypto")
        await graph.ainvoke(
            {"text": FULL_TEXT, "original_text": FULL_TEXT, "form_key": "driver", "turn": 0},
            cfg,
        )
        return await graph.aget_state(cfg)

    snap = run(scenario())
    values = dict(snap.values)
    # 用户原话整段加密（里面含身份证/手机号）
    assert is_sealed(values["original_text"])
    assert VALID_ID not in values["original_text"]
    # 敏感字段的值加密
    assert is_sealed(values["filled"]["idCard"])
    assert values["filled"]["idCard"] != VALID_ID
    # 非敏感字段保持明文（否则排查问题成了看乱码）
    assert not is_sealed(values["filled"]["licenseNo"])


def test_runner_returns_plaintext_but_stores_ciphertext():
    """对外契约不变：前端拿到的是明文；磁盘上是密文。"""

    class _Store(SessionStore):
        def __init__(self):  # 不碰真实数据库
            super().__init__()
            self.backend = "memory"
            self.backend_effective = "memory"

        @property
        def saver(self):
            if self._saver is None:
                self._saver = InMemorySaver()
            return self._saver

        async def open(self):
            return None

        async def touch(self, *a, **kw):
            return None

        async def snapshot_meta(self, session_id):
            return {"session_id": session_id, "turn": 1, "updated_at": "2026-01-01T00:00:00"}

        async def delete(self, session_id):
            return None

    store = _Store()
    runner = ChatRunner(store)

    from app.models import ChatRequest

    reply = run(runner.start(ChatRequest(text=FULL_TEXT, formKey="driver"), user_key="u1"))
    assert reply.fillData is not None
    assert reply.fillData.fields["idCard"] == VALID_ID

    snap = run(runner.snapshot(reply.sessionId))
    assert snap is not None
    assert snap["fillData"]["fields"]["idCard"] == VALID_ID

    raw = run(runner.graph.aget_state(runner._config(reply.sessionId)))
    assert is_sealed(raw.values["original_text"])

# --------------------------------------------------------------------------- #
# 多轮 + 真落库：resume 载荷也不能明文落盘
#
# 这条是"杀进程实测"逼出来的：state 全部加密之后，磁盘上仍有明文身份证，
# 因为 LangGraph 会把 `Command(resume=...)` 的载荷原样写进表 `checkpoint_writes`
# （框架行为，不归我们 state 的加密管）。所以 resume 载荷必须同样加密。
# --------------------------------------------------------------------------- #
def test_resume_payload_is_not_plaintext_on_disk(tmp_path, monkeypatch):
    import os

    from app import settings as settings_module
    from app.models import ChatRequest

    settings = settings_module.get_settings()
    db_path = str(tmp_path / "resume.sqlite")
    monkeypatch.setattr(settings, "state_backend", "sqlite", raising=False)
    monkeypatch.setattr(settings, "state_sqlite_path", db_path, raising=False)

    store = SessionStore()
    runner = ChatRunner(store)

    async def scenario():
        await store.open()
        first = await runner.start(
            ChatRequest(text="张伟，手机 13800138000", formKey="driver", currentValues={"carrierId": "1001"}),
            user_key="u1",
        )
        assert first.status == "need_input"
        second = await runner.resume(
            first.sessionId,
            {"type": "text", "text": "身份证 " + VALID_ID + "，驾驶证号 " + LICENSE_NO + "，准驾车型 C1"},
            user_key="u1",
        )
        assert second.status == "done"
        assert second.fillData.fields["idCard"] == VALID_ID
        await store.close()

    run(scenario())

    blobs = b""
    for path in [db_path, db_path + "-wal", db_path + "-shm"]:
        if os.path.exists(path):
            with open(path, "rb") as fh:
                blobs += fh.read()
    assert VALID_ID.encode() not in blobs, "resume 载荷里的明文身份证落盘了"
    assert b"13800138000" not in blobs
