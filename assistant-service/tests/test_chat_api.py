"""M1 多轮会话 HTTP 契约测试（走 FastAPI 全链路，内存后端）。

重点不是"能返回 200"，而是三条容易出错、出事就是事故的边界：
1. 会话 ID 形态校验（不允许把任意字符串当 thread_id 塞进 checkpointer）；
2. 会话消失/已结束时的状态码（404/409），前端据此决定"重开"还是"收尾"；
3. 鉴权与参数校验的错误文案（用户看到的是人话，不泄露实现）。
"""

from typing import Any, Dict, Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.settings import get_settings

CHAT = "/api/v1/assistant/chat"
VALID_ID = "11010519491231002X"
LICENSE_NO = "D370200123456"
FULL_TEXT = (
    "张伟，手机 13800138000，身份证 " + VALID_ID + "，"
    "驾驶证号 " + LICENSE_NO + "，准驾车型 C1，有效期 2029-08-31"
)


@pytest.fixture()
def client() -> Iterator[TestClient]:
    """每个用例独立的 app 生命周期：lifespan 会 open/close 存储并重建图。"""
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def headers() -> Dict[str, str]:
    return {"X-Assistant-Key": get_settings().internal_key}


def _start(client: TestClient, headers: Dict[str, str], text: str, **extra: Any):
    body = {"text": text}
    body.update(extra)
    return client.post(CHAT, json=body, headers=headers)


# --------------------------------------------------------------------------- #
# 鉴权与参数
# --------------------------------------------------------------------------- #
def test_chat_requires_internal_key(client: TestClient):
    resp = client.post(CHAT, json={"text": "张伟"})
    assert resp.status_code == 401
    assert resp.json()["detail"] == "内部调用密钥无效"


def test_chat_rejects_empty_text(client: TestClient, headers: Dict[str, str]):
    resp = client.post(CHAT, json={"text": "   "}, headers=headers)
    assert resp.status_code == 400
    assert "请输入" in resp.json()["detail"]


def test_chat_rejects_too_long_text(client: TestClient, headers: Dict[str, str]):
    resp = client.post(CHAT, json={"text": "张" * (get_settings().max_text + 1)}, headers=headers)
    assert resp.status_code == 400
    assert "过长" in resp.json()["detail"]


def test_chat_rejects_malformed_session_id(client: TestClient):
    # 形态不符在路由层就被拦掉（422），根本进不了 checkpointer
    resp = client.post(CHAT + "/../../etc/passwd/resume", json={"answer": {"text": "x"}})
    assert resp.status_code in (404, 422)


def test_resume_unknown_session_returns_404(client: TestClient, headers: Dict[str, str]):
    resp = client.post(CHAT + "/s-0123456789ab/resume", json={"answer": {"text": "x"}}, headers=headers)
    assert resp.status_code == 404
    assert "会话不存在" in resp.json()["detail"]


def test_snapshot_unknown_session_returns_404(client: TestClient, headers: Dict[str, str]):
    resp = client.get(CHAT + "/s-0123456789ab", headers=headers)
    assert resp.status_code == 404


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def test_single_shot_text_returns_filled_fields(client: TestClient, headers: Dict[str, str]):
    resp = _start(client, headers, FULL_TEXT, formKey="driver")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "done"
    assert body["question"] is None
    assert body["fillData"]["fields"]["licenseType"] == "C1"
    assert body["fillData"]["missing"] == []
    assert body["sessionId"].startswith("s-")
    assert body["elapsedMs"] >= 0


def test_multi_turn_ask_and_answer(client: TestClient, headers: Dict[str, str]):
    first = _start(client, headers, "张伟，手机 13800138000", formKey="driver").json()
    assert first["status"] == "need_input"
    assert first["question"]["type"] == "missing_fields"
    props = {f["prop"] for f in first["question"]["fields"]}
    assert {"idCard", "licenseType"} <= props

    sid = first["sessionId"]
    second = client.post(
        CHAT + "/" + sid + "/resume",
        json={
            "answer": {
                "text": "身份证 " + VALID_ID + "，驾驶证号 " + LICENSE_NO
                        + "，准驾车型 C1，有效期 2029-08-31"
            }
        },
        headers=headers,
    ).json()
    assert second["status"] == "done"
    assert second["turn"] > first["turn"]
    assert second["fillData"]["fields"]["driverName"] == "张伟"

    # 会话已出结论 → 再恢复必须 409，而不是悄悄重跑
    again = client.post(CHAT + "/" + sid + "/resume", json={"answer": {"text": "还有吗"}}, headers=headers)
    assert again.status_code == 409

    # 快照能拿到结论（前端刷新页面恢复现场）
    snap = client.get(CHAT + "/" + sid, headers=headers).json()
    assert snap["data"]["status"] == "done"
    assert snap["data"]["fillData"]["fields"]["driverName"] == "张伟"


def test_invalid_supplied_value_is_asked_again(client: TestClient, headers: Dict[str, str]):
    """用户补的必填值不合法 → 必须重新追问，而不是悄悄丢掉当"填完了"。"""
    first = _start(client, headers, "张伟", formKey="driver").json()
    sid = first["sessionId"]
    payload = {
        "answer": {
            "values": {
                "driverName": "张伟",
                "phone": "13800138000",
                "idCard": VALID_ID,
                "licenseNo": LICENSE_NO,
                "licenseType": "Z9",
                "carrierId": "1",
            }
        }
    }
    second = client.post(CHAT + "/" + sid + "/resume", json=payload, headers=headers).json()
    assert second["status"] == "need_input"
    asked = {f["prop"] for f in second["question"]["fields"]}
    assert "licenseType" in asked
    # 合法值照常落库，不因为有一个字段出错就整轮丢弃
    assert "phone" not in asked


def test_delete_session_then_resume_404(client: TestClient, headers: Dict[str, str]):
    first = _start(client, headers, "张伟", formKey="driver").json()
    sid = first["sessionId"]
    deleted = client.delete(CHAT + "/" + sid, headers=headers).json()
    assert deleted["data"]["closed"] is True
    assert client.post(CHAT + "/" + sid + "/resume", json={"answer": {"text": "x"}}, headers=headers).status_code == 404
    # 再删一次：幂等，closed=False
    assert client.delete(CHAT + "/" + sid, headers=headers).json()["data"]["closed"] is False


def test_unknown_form_falls_back_to_manual_input(client: TestClient, headers: Dict[str, str]):
    """表单不存在/下线：给一句人话，绝不崩、绝不替用户乱填。"""
    body = _start(client, headers, "随便说点什么", formKey="not_a_form").json()
    assert body["status"] in ("need_input", "done")
    assert body["fillData"] is None or not body["fillData"]["fields"]


def test_internal_detail_exposes_chat_state(client: TestClient, headers: Dict[str, str]):
    data = client.get("/internal/detail", headers=headers).json()
    assert data["chat"]["enabled"] is True
    assert data["chat"]["stateBackend"] in ("memory", "sqlite", "postgres")
    assert data["chat"]["stateReady"] is True
    assert data["chat"]["ttlSeconds"] > 0
