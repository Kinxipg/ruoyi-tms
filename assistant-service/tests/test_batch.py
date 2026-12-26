"""跨表单批量填报（v2 增强）回归：拆分规则 / 逐条 FillData / 跨表单拆分 / 鉴权。"""

import os
import sys

from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.main import app  # noqa: E402
from app.services.batch_service import split_records  # noqa: E402
from app.settings import get_settings  # noqa: E402

client = TestClient(app)


def _headers():
    return {"X-Assistant-Key": get_settings().internal_key}


def _post(text, **extra):
    body = {"text": text}
    body.update(extra)
    return client.post("/api/v1/assistant/batch", json=body, headers=_headers())


def test_split_records_newline_and_number_prefix():
    text = "1. 司机张伟，手机13800001111\n2. 司机李娜，手机13900002222"
    parts = split_records(text)
    assert len(parts) == 2
    assert parts[0].startswith("司机张伟")
    assert parts[1].startswith("司机李娜")


def test_split_records_semicolon_and_inline_number():
    assert len(split_records("司机张伟，13800001111；司机李娜，13900002222")) == 2
    assert len(split_records("1. 司机张伟，13800001111 2. 司机李娜，13900002222")) == 2


def test_split_records_repeated_driver_keyword():
    parts = split_records("司机张伟，手机13800001111，司机李娜，手机13900002222")
    assert len(parts) == 2
    assert "张伟" in parts[0] and "李娜" in parts[1]


def test_split_records_single_record():
    assert len(split_records("司机张伟，手机13800001111")) == 1
    assert split_records("   ") == []


def test_batch_endpoint_returns_one_record_per_line():
    text = (
        "1. 司机张伟，手机13800001111，身份证330203199001011236，A2驾照，浙B12345\n"
        "2. 司机李娜，手机13900002222，身份证330203199201012345，C1驾照，浙B54321"
    )
    response = _post(text)
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    data = body["data"]
    assert data["total"] == 2 and len(data["records"]) == 2
    assert data["crossForm"] is False
    assert [r["index"] for r in data["records"]] == [1, 2]
    assert data["records"][0]["fill"]["formKey"] == "driver"
    assert data["records"][0]["fill"]["fields"].get("driverName") == "张伟"
    assert data["records"][1]["fill"]["fields"].get("driverName") == "李娜"
    # 每条 record 都带原始片段，方便前端展示「第 N 条」
    assert "张伟" in data["records"][0]["text"]


def test_batch_endpoint_cross_form_split_same_sentence():
    text = (
        "司机张伟，手机13800001111，身份证330203199001011236，A2驾照，浙B12345，"
        "同时新增车辆浙B12345，黄牌，重型厢式货车，9米6，载重25吨"
    )
    response = _post(text)
    data = response.json()["data"]
    assert data["crossForm"] is True
    assert data["total"] >= 2
    keys = [r["fill"]["formKey"] for r in data["records"]]
    assert "driver" in keys and "vehicle" in keys
    vehicle = next(r for r in data["records"] if r["fill"]["formKey"] == "vehicle")
    assert vehicle["fill"]["fields"].get("plateNo") == "浙B12345"


def test_batch_endpoint_with_form_key_forces_all_records():
    text = "司机张伟，手机13800001111\n司机李娜，手机13900002222"
    response = _post(text, formKey="driver")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["total"] == 2
    assert all(r["fill"]["formKey"] == "driver" for r in data["records"])


def test_batch_endpoint_empty_text_is_400():
    response = _post("")
    assert response.status_code == 200
    assert response.json()["code"] == 400


def test_batch_endpoint_requires_internal_key():
    response = client.post("/api/v1/assistant/batch", json={"text": "司机张伟，手机13800001111"})
    assert response.status_code == 401
