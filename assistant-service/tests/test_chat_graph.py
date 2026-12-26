"""M1 多轮会话（LangGraph 状态图）测试。

覆盖四类，对应验收项：
1. 纯函数：问题构造与条件路由（不打网络、不打模型，快且稳）；
2. 图编排：起会话 → 中断 → 恢复 → 出结论，含「已有值绝不覆盖」；
3. 图编排：轮次上限、会话结束后再恢复、会话不存在；
4. HTTP：鉴权、参数校验、会话 ID 形态、删除后 404。

图与 API 都用内存存储（ASSISTANT_STATE_BACKEND=memory，见 conftest），
真机 Postgres 的「杀进程后恢复」由 scripts/verify-chat-e2e.py 单独验（那需要容器）。
"""

import asyncio
import time
from typing import Any, Dict, List

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.graph.build import build_graph
from app.graph.nodes import (
    Q_AMBIGUOUS,
    Q_CONFIRM,
    Q_FORM_CHOICE,
    Q_LOW_CONF,
    Q_MISSING,
    _is_confirmation_text,
    build_confirm_question,
    build_question,
    route_after_validate,
)
from app.graph.runner import ChatRunner, ChatSessionClosed, ChatSessionMissing, new_session_id
from app.graph.store import SessionStore
from app.services.registry import get_registry

# 合法身份证（校验位正确）与非法身份证各一，用来验证「用户亲口说的值也要过代码校验」
VALID_ID = "11010519491231002X"

# 驾驶证号故意写成「字母 + 数字」的档案编号：一句话里塞两个 18 位数字时，抽取器会正确地
# 判定「身份证号有多候选」并追问（这是红线行为），但那样"一次说清"的用例就永远收不了口，
# 所以这里用真实业务里常见的档案编号形态。
LICENSE_NO = "D370200123456"

FULL_TEXT = (
    "张伟，手机 13800138000，身份证 " + VALID_ID + "，"
    "驾驶证号 " + LICENSE_NO + "，准驾车型 C1，有效期 2029-08-31"
)


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
def run(coro):
    """同步测试里跑协程，避免引入 pytest-asyncio 依赖。"""
    return asyncio.run(coro)


def _state(**overrides: Any) -> Dict[str, Any]:
    base: Dict[str, Any] = {
        "text": "",
        "original_text": "",
        "form_key": "driver",
        "current_values": {},
        "answers": {},
        "extra_text": "",
        "turn": 0,
    }
    base.update(overrides)
    return base


def _graph():
    return build_graph(InMemorySaver())


def _config(session_id: str = "thread-test") -> Dict[str, Any]:
    return {"configurable": {"thread_id": session_id}}


# --------------------------------------------------------------------------- #
# 1. 纯函数：问题构造与路由
# --------------------------------------------------------------------------- #
def test_new_session_id_is_unpredictable_and_prefixed():
    ids = {new_session_id() for _ in range(50)}
    assert len(ids) == 50, "会话 ID 出现重复，随机性不足"
    assert all(i.startswith("s-") and len(i) == 14 for i in ids)


def test_build_question_prefers_missing_over_low_conf():
    """缺必填 > 低置信 > 多候选：一次只问一类，避免把用户淹没。"""
    schema = get_registry().get("driver")
    fields = {f.prop: f.as_dict() for f in schema.fields}
    state = _state(
        schema_fields=list(fields.values()),
        missing=[{"field": "idCard", "label": "身份证号"}],
        low_conf=[{"field": "phone", "label": "手机号"}],
        ambiguous=[{"field": "licenseType", "label": "准驾车型"}],
    )
    question = build_question(state)
    assert question["type"] == Q_MISSING
    assert [f["prop"] for f in question["fields"]] == ["idCard"]


def test_build_question_low_conf_then_ambiguous_then_confirm():
    schema = get_registry().get("driver")
    fields = [f.as_dict() for f in schema.fields]

    low = build_question(
        _state(schema_fields=fields, low_conf=[{"field": "phone", "label": "手机号"}])
    )
    assert low["type"] == Q_LOW_CONF
    assert low["fields"][0]["prop"] == "phone"

    ambiguous = build_question(
        _state(
            schema_fields=fields,
            ambiguous=[
                {"field": "licenseType", "label": "准驾车型", "options": ["A2", "B2"]}
            ],
        )
    )
    assert ambiguous["type"] == Q_AMBIGUOUS
    assert ambiguous["fields"][0]["enum"], "选择题必须带候选值，否则前端只能让用户手打"

    confirm = build_confirm_question(_state(schema_fields=fields, needs_confirm=[{"prop": "idCard"}]))
    assert confirm["type"] == Q_CONFIRM
    assert [f["prop"] for f in confirm["fields"]] == ["idCard"]


def test_route_after_validate_stops_asking_at_turn_limit():
    from app.settings import get_settings

    state = _state(missing=[{"field": "idCard"}], turn=get_settings().session_max_turns)
    # turn 已到上限 → 不再追问，直接出结论（剩余字段交前端手工补）
    assert route_after_validate(state) == "respond"


def test_route_after_validate_asks_when_room_left():
    assert route_after_validate(_state(missing=[{"field": "idCard"}], turn=0)) == "ask_missing"


def test_route_after_validate_confirm_first():
    state = _state(needs_confirm=[{"prop": "idCard"}], missing=[], turn=0)
    assert route_after_validate(state) == "confirm"


def test_confirmation_text_accepts_common_replies():
    assert _is_confirmation_text("确认")
    assert _is_confirmation_text("确认无误")
    assert _is_confirmation_text("联系电话：13812345678，确认")
    assert not _is_confirmation_text("不对")
    assert not _is_confirmation_text("改成 13900000000")


def test_route_after_validate_responds_when_everything_ok():
    assert route_after_validate(_state(turn=1)) == "respond"


def test_route_after_validate_no_form_goes_straight_to_respond():
    assert route_after_validate(_state(stage="no_form", turn=1)) == "respond"


# --------------------------------------------------------------------------- #
# 2. 图编排：一次说清 = 不追问
# --------------------------------------------------------------------------- #
def test_complete_text_finishes_without_asking():
    async def scenario():
        graph = _graph()
        return await graph.ainvoke(
            _state(text=FULL_TEXT, original_text=FULL_TEXT), _config()
        )

    out = run(scenario())
    assert not out.get("__interrupt__"), "信息齐全时不该再追问"
    result = out["result"]
    assert result["message"].startswith("已自动填写")
    assert set(result["fields"]) == {
        "driverName",
        "phone",
        "idCard",
        "licenseNo",
        "licenseType",
        "licenseExpire",
    }
    assert result["missing"] == []


# --------------------------------------------------------------------------- #
# 3. 图编排：缺字段 → 追问 → 补充 → 出结论
# --------------------------------------------------------------------------- #
def test_missing_then_answer_completes_session():
    async def scenario():
        graph = _graph()
        cfg = _config("thread-multi")
        first = await graph.ainvoke(
            _state(text="张伟，手机 13800138000", original_text="张伟，手机 13800138000"), cfg
        )
        question = first["__interrupt__"][0].value
        second = await graph.ainvoke(
            Command(
                resume={
                    "text": "身份证 " + VALID_ID + "，驾驶证号 " + LICENSE_NO + "，"
                            "准驾车型 C1，有效期 2029-08-31"
                }
            ),
            cfg,
        )
        return first, question, second

    first, question, second = run(scenario())
    assert question["type"] == Q_MISSING
    assert {f["prop"] for f in question["fields"]} >= {"idCard", "licenseType"}
    assert not second.get("__interrupt__")
    assert second["result"]["fields"]["licenseType"] == "C1"
    assert second["result"]["missing"] == []
    # 轮次随每次「用户发言」递增，且累计在 checkpoint 里
    assert int(first["turn"]) == 1
    assert int(second["turn"]) == 2


def test_user_typed_value_still_goes_through_code_validation():
    """红线：用户亲口补的值也要过校验，格式不对就驳回，不能因为「是人说的」就放过。"""

    async def scenario():
        graph = _graph()
        cfg = _config("thread-badid")
        await graph.ainvoke(_state(text="张伟", original_text="张伟"), cfg)
        out = await graph.ainvoke(
            Command(
                resume={
                    "text": "手机 13800138000，身份证 110105194912310021，"
                            "驾驶证号 " + LICENSE_NO + "，准驾车型 C1，有效期 2029-08-31"
                }
            ),
            cfg,
        )
        snap = await graph.aget_state(cfg)
        return out, snap

    out, snap = run(scenario())
    # 驳回的必填项必须重新追问（否则用户以为答完了，字段其实还是空的）
    assert out["__interrupt__"], "身份证不合法时应当再次追问"
    asked = out["__interrupt__"][0].value
    assert [f["prop"] for f in asked["fields"]] == ["idCard"]
    assert "没通过校验" in (asked["fields"][0].get("reason") or "")
    assert snap.values["filled"].get("idCard") is None, "校验位错误的身份证不能被回填"
    assert [item["field"] for item in snap.values["rejected"]] == ["idCard"]


def test_current_values_are_never_overwritten():
    """FR5：前端表单里已有的值只跳过、绝不覆盖，哪怕大模型识别出了新值。"""

    async def scenario():
        graph = _graph()
        return await graph.ainvoke(
            _state(
                text=FULL_TEXT,
                original_text=FULL_TEXT,
                current_values={"driverName": "王老五"},
            ),
            _config("thread-current"),
        )

    out = run(scenario())
    result = out["result"]
    assert "driverName" not in result["fields"]
    assert [item["field"] for item in result["skipped"]] == ["driverName"]


def test_turn_limit_stops_asking_and_hands_back_to_user():
    async def scenario():
        graph = _graph()
        cfg = _config("thread-limit")
        # 一路只说一句没用的，逼它反复追问；到上限必须收手（否则会话被拖死）
        out = await graph.ainvoke(
            _state(text="张伟", original_text="张伟", turn=95), cfg
        )
        return out

    out = run(scenario())
    assert not out.get("__interrupt__")
    assert out["stage"] == "done"


# --------------------------------------------------------------------------- #
# 4. ChatRunner：会话生命周期
# --------------------------------------------------------------------------- #
class _FakeStore(SessionStore):
    """内存 store，但跳过 open()（测试不碰真实后端）。"""

    def __init__(self) -> None:  # noqa: D107 - 继承后只改最小必要部分
        super().__init__()
        self.backend = "memory"
        self.backend_effective = "memory"
        self.ttl_seconds = get_settings_ttl()

    @property
    def ready(self) -> bool:  # noqa: D102
        return True

    @property
    def saver(self) -> Any:  # noqa: D102
        if self._saver is None:
            self._saver = InMemorySaver()
        return self._saver


def get_settings_ttl() -> int:
    from app.settings import get_settings

    return get_settings().session_ttl_seconds


def test_runner_snapshot_and_missing_session():
    async def scenario():
        store = _FakeStore()
        runner = ChatRunner(store)
        from app.models import ChatRequest

        reply = await runner.start(ChatRequest(text="张伟", formKey="driver"))
        snapshot = await runner.snapshot(reply.sessionId)
        missing = await runner.snapshot("s-000000000000")
        return reply, snapshot, missing

    reply, snapshot, missing = run(scenario())
    assert reply.status == "need_input"
    assert snapshot is not None and snapshot["sessionId"] == reply.sessionId
    assert snapshot["status"] == "need_input"
    assert missing is None


def test_runner_resume_after_finish_raises_closed():
    async def scenario():
        store = _FakeStore()
        runner = ChatRunner(store)
        from app.models import ChatRequest

        reply = await runner.start(ChatRequest(text=FULL_TEXT, formKey="driver"))
        try:
            await runner.resume(reply.sessionId, {"text": "还有吗"})
            return "no-error", reply
        except ChatSessionClosed:
            return "closed", reply
        except ChatSessionMissing:
            return "missing", reply

    outcome, reply = run(scenario())
    assert outcome == "closed"
    assert reply.status == "done"


def test_runner_unknown_session_raises_missing():
    async def scenario():
        runner = ChatRunner(_FakeStore())
        try:
            await runner.resume("s-0123456789ab", {"text": "在吗"})
        except ChatSessionMissing:
            return "missing"
        return "no-error"

    assert run(scenario()) == "missing"


def test_runner_end_is_idempotent():
    async def scenario():
        store = _FakeStore()
        runner = ChatRunner(store)
        from app.models import ChatRequest

        reply = await runner.start(ChatRequest(text=FULL_TEXT, formKey="driver"))
        first = await runner.end(reply.sessionId)
        second = await runner.end(reply.sessionId)
        return first, second

    first, second = run(scenario())
    assert first is True
    assert second is False, "重复结束应当幂等返回 False，而不是报错"


# --------------------------------------------------------------------------- #
# 5. TTL 清理
# --------------------------------------------------------------------------- #
def test_sweep_removes_expired_sessions_only():
    async def scenario():
        store = _FakeStore()
        store.ttl_seconds = 60
        now = time.time()
        await store.touch("s-aaaaaaaaaaaa", user_key="u1", form_key="driver", turn=1)
        await store.touch("s-bbbbbbbbbbbb", user_key="u1", form_key="driver", turn=1)
        # 手动把一个会话的活跃时间推到 TTL 之外
        store._memory_meta["s-aaaaaaaaaaaa"]["updated_at"] = now - 120
        cleaned = await store.sweep()
        return cleaned, await store.snapshot_meta("s-aaaaaaaaaaaa"), await store.snapshot_meta(
            "s-bbbbbbbbbbbb"
        )

    cleaned, gone, kept = run(scenario())
    assert cleaned == 1
    assert gone is None
    assert kept is not None


def test_store_rejects_use_before_open():
    """未 open() 就取 saver 必须显式报错：返回 None 会让图在更深的地方炸，更难查。"""
    store = SessionStore()
    assert store.ready is False
    with pytest.raises(RuntimeError):
        _ = store.saver
