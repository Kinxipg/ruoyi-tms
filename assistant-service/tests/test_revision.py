"""v2 FR12 / FR15：回填后的修正指令（只改目标字段，不重跑整表解析）。"""

import asyncio
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from app.graph.runner import ChatRunner, ChatSessionClosed
from app.graph.store import SessionStore
from app.models import ChatRequest
from app.services.registry import get_registry
from app.services.revision import apply_revision, looks_like_revision

VALID_ID = "11010519491231002X"
LICENSE_NO = "D370200123456"
FULL_TEXT = (
    "张伟，手机 13800138000，身份证 " + VALID_ID + "，"
    "驾驶证号 " + LICENSE_NO + "，准驾车型 C1，有效期 2029-08-31"
)


def run(coro):
    return asyncio.run(coro)


class _MemoryStore(SessionStore):
    """内存 store，但跳过 open()（测试不碰真实后端）。"""

    def __init__(self) -> None:
        super().__init__()
        self.backend = "memory"
        self.backend_effective = "memory"
        self.ttl_seconds = 3600
        self._saver = None

    @property
    def ready(self) -> bool:  # noqa: D102
        return True

    @property
    def saver(self) -> Any:  # noqa: D102
        if self._saver is None:
            self._saver = InMemorySaver()
        return self._saver


# --------------------------------------------------------------------------- #
# 纯函数：入口判断 + 目标定位
# --------------------------------------------------------------------------- #
def test_looks_like_revision_gate():
    assert looks_like_revision("手机号改成 13900002222")
    assert looks_like_revision("把第二笔数量改为 8 吨")
    assert not looks_like_revision("还有吗")
    assert not looks_like_revision("今天天气怎么样")


def test_apply_revision_scalar_only_touches_target_field():
    schema = get_registry().get("driver")
    filled = {
        "driverName": "张伟",
        "phone": "13800138000",
        "idCard": VALID_ID,
        "licenseNo": LICENSE_NO,
        "licenseType": "C1",
        "licenseExpire": "2029-08-31",
    }
    before = dict(filled)
    outcome = apply_revision(schema, filled, "手机号改成 13900002222")
    assert len(outcome.changes) == 1
    assert outcome.changes[0]["prop"] == "phone"
    assert filled["phone"] == "13900002222"
    assert {k: v for k, v in filled.items() if k != "phone"} == {
        k: v for k, v in before.items() if k != "phone"
    }
    assert not outcome.rejected
    assert "已更新 1 项" in outcome.message


def test_apply_revision_row_target_only_touches_that_row():
    schema = get_registry().get("order")
    rows = [
        {"goodsName": "32%液碱", "planQty": 20, "unit": "吨"},
        {"goodsName": "片碱", "planQty": 5, "unit": "袋"},
    ]
    filled = {"customerName": "华东化工有限公司", "orderDetailList": [dict(r) for r in rows]}
    outcome = apply_revision(schema, filled, "第二笔数量改成 8 吨")
    assert len(outcome.changes) == 1
    change = outcome.changes[0]
    assert change["kind"] == "row" and change["rowIndex"] == 1 and change["key"] == "planQty"
    assert float(filled["orderDetailList"][1]["planQty"]) == 8.0
    assert filled["orderDetailList"][0] == rows[0], "第一行不允许被改动"
    assert filled["customerName"] == "华东化工有限公司"


def test_apply_revision_rejects_invalid_value_without_changing():
    schema = get_registry().get("driver")
    filled = {"phone": "13800138000"}
    outcome = apply_revision(schema, filled, "手机号改成 还没想好")
    assert not outcome.changes
    assert outcome.rejected and outcome.rejected[0].field == "phone"
    assert filled["phone"] == "13800138000"
    assert outcome.message.startswith("没有改成")


def test_apply_revision_unknown_field_says_so():
    schema = get_registry().get("driver")
    filled = {"phone": "13800138000"}
    outcome = apply_revision(schema, filled, "银行卡号改成 6222000000")
    assert not outcome.changes
    assert outcome.rejected
    assert "没找到" in outcome.message


# --------------------------------------------------------------------------- #
# 端到端：会话已 done 后用 resume 说「手机号改成 X」
# --------------------------------------------------------------------------- #
def test_runner_resume_revision_after_done_does_not_close_session():
    async def scenario():
        runner = ChatRunner(_MemoryStore())
        first = await runner.start(ChatRequest(text=FULL_TEXT, formKey="driver"))
        assert first.status == "done" and first.fillData is not None
        before = dict(first.fillData.fields)
        revised = await runner.resume(first.sessionId, {"type": "text", "text": "手机号改成 13900002222"})
        # 再来一句普通文本仍必须按原语义 409（不破坏既有约定）
        try:
            await runner.resume(first.sessionId, {"text": "还有吗"})
            closed = False
        except ChatSessionClosed:
            closed = True
        return first, before, revised, closed

    first, before, revised, closed = run(scenario())
    assert revised.status == "done" and revised.fillData is not None
    assert revised.fillData.fields["phone"] == "13900002222"
    assert {k: v for k, v in revised.fillData.fields.items() if k != "phone"} == {
        k: v for k, v in before.items() if k != "phone"
    }
    assert revised.fillData.revision is not None
    assert len(revised.fillData.revision["applied"]) == 1
    assert revised.turn >= first.turn
    assert closed is True
