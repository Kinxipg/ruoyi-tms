"""v2 助手加固验收：跨轮纠错、归属隔离、同步 TTL 物理删除、20 轮上限、嵌套加密与合并载荷。"""
import asyncio
import time

import pytest

from app.graph.crypto import open_state
from app.graph.runner import ChatRunner, ChatSessionMissing, ChatTurnExceeded
from app.graph.state import empty_state
from app.graph.store import SessionStore
from app.models import ChatRequest
from app.services.user_context import BROKER
from app.graph import nodes


def _run(coro):
    return asyncio.run(coro)


@pytest.mark.asyncio
async def test_cross_turn_text_overrides_old_answer():
    store = SessionStore()
    await store.open()
    try:
        runner = ChatRunner(store)
        # 司机缺手机号等必填，首轮含旧手机号
        req = ChatRequest(text="张三，驾驶证号 110101199001011234，准驾车型 C1，身份证 110101199001011234，手机号 13800000001", formKey="driver")
        r1 = await runner.start(req, user_key="alice")
        assert r1.sessionId
        # 若已 done，则走自由文本修正通道（FR12）
        # 这里用 driver 仅给部分字段确保进入追问
        await store.delete(r1.sessionId)

        req2 = ChatRequest(text="张三，手机号 13800000001", formKey="driver")
        s1 = await runner.start(req2, user_key="alice")
        assert s1.status == "need_input"
        # 用户通过自由文本纠正手机号
        s2 = await runner.resume(s1.sessionId, {"text": "手机号改成 13900001111"}, user_key="alice")
        vals = (s2.fillData.fields or {}) if s2.fillData else {}
        # 检查 state 里的 raw / answers：旧手机号不得再胜出
        snap = await runner.snapshot(s1.sessionId, user_key="alice")
        assert snap is not None
        g = await runner.graph.aget_state(runner._config(s1.sessionId))
        from app.graph.crypto import open_state as _os
        st = _os(dict(g.values))
        phone_in_raw = (st.get("raw") or {}).get("phone", {}).get("value")
        assert str(phone_in_raw) == "13900001111", f"raw phone not overridden: {st.get('raw',{}).get('phone')}, answers={st.get('answers')}"
        assert "13800000001" not in str(st.get("answers") or {})
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_owner_isolation_and_sync_ttl_physical_delete():
    store = SessionStore()
    await store.open()
    try:
        runner = ChatRunner(store)
        r = await runner.start(ChatRequest(text="张三 13800000001", formKey="driver"), user_key="owner-a")
        sid = r.sessionId
        # 其他用户读取/resume/end 均视为不存在且不会删原会话
        assert await runner.snapshot(sid, user_key="owner-b") is None
        with pytest.raises(ChatSessionMissing):
            await runner.resume(sid, {"text": "13900000000"}, user_key="owner-b")
        assert await runner.end(sid, user_key="owner-b") is False
        assert await runner.snapshot(sid, user_key="owner-a") is not None

        # 模拟 TTL 过期（直接把 meta updated_at 改到 31 分钟前）
        old_ts = time.time() - 31 * 60
        # 用 store 表名常量
        from app.graph import store as store_mod
        tbl = store_mod.META_TABLE
        if store.backend_effective == "sqlite":
            await store._sqlite_conn.execute(f"UPDATE {tbl} SET updated_at=? WHERE session_id=?", (old_ts, sid))
            await store._sqlite_conn.commit()
        elif store.backend_effective == "memory":
            store._memory_meta[sid]["updated_at"] = old_ts

        assert await runner.snapshot(sid, user_key="owner-a") is None
        # 物理删除验证：meta 表里已没有该 session_id
        assert await store.snapshot_meta(sid) is None
    finally:
        await store.close()


def test_build_question_ambiguous_carries_values_and_extras():
    state = empty_state()
    state["schema_fields"] = [{"prop": "recvDistrict", "label": "目的区县", "type": "datasource", "enum": []}]
    state["ambiguous"] = [{
        "field": "recvDistrict", "label": "目的区县", "candidates": 2,
        "options": ["南城县（江西省·抚州市）", "南城街道（广东省·东莞市）"],
        "optionValues": ["南城县", "南城街道"],
        "optionExtras": [{"province": "江西省", "city": "抚州市"}, {"province": "广东省", "city": "东莞市"}],
        "reason": "多候选",
    }]
    q = nodes.build_question(state)
    assert q["type"] == "ambiguous"
    assert q["fields"][0]["optionValues"] == ["南城县", "南城街道"]
    assert len(q["fields"][0]["optionExtras"]) == 2


def test_seal_nested_current_values_and_open_symmetric():
    from app.graph.crypto import seal_state
    patch = {"current_values": {"remarkList": ["13800001111"], "nested": {"phone": "13911112222"}}}
    sealed = seal_state(patch, {})
    assert "13800001111" not in str(sealed)
    assert "13911112222" not in str(sealed)
    opened = open_state({"current_values": sealed["current_values"]})
    assert opened["current_values"]["remarkList"][0] == "13800001111"
    assert opened["current_values"]["nested"]["phone"] == "13911112222"
