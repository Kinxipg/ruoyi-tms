"""OCR 拍照识别（M5）单元测试。

原则：这些测试**不需要装 rapidocr / 不需要真图推理**——
引擎是懒加载的，测试直接用假的文本块替换 `detect_blocks`，
验证的是「切分 → 精炼 → 同一套校验 → 出参结构」这条我们自己的逻辑。
真实识别率由 `evals/ocr_eval.py` 用合成图评测（见 docs/ocr-report.md）。
"""

from __future__ import annotations

import io
import os
import time
from pathlib import Path
from typing import Iterator, List

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import ocr_service
from app.services.registry import get_registry
from app.settings import get_settings

OCR = "/api/v1/assistant/ocr"


def _block(text: str, y: float = 0.0, x: float = 60.0, score: float = 0.99) -> ocr_service.OcrBlock:
    return ocr_service.OcrBlock(text=text, score=score, y=y, x=x, height=24.0, width=240.0)


def _driver_blocks(score: float = 0.99) -> List[ocr_service.OcrBlock]:
    return [
        _block("机动车驾驶证", y=30, x=240, score=score),
        _block("姓名 张三", y=110, score=score),
        _block("公民身份号码 330102199003074562", y=175, score=score),
        _block("准驾车型 B2", y=240, score=score),
        _block("有效期限 2019-01-01至2029-08-31", y=305, score=score),
        _block("证号 330102199003074562", y=370, score=score),
    ]


def _png_bytes() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (60, 40), (240, 240, 240)).save(buffer, format="PNG")
    return buffer.getvalue()


# --------------------------------------------------------------------------- #
# 切分与精炼
# --------------------------------------------------------------------------- #
def test_split_blocks_inline_labels_map_to_real_props() -> None:
    schema = get_registry().get("driver")
    found = ocr_service.split_blocks(_driver_blocks(), schema)

    assert found["driverName"].value == "张三"
    assert found["idCard"].value == "330102199003074562"
    assert found["licenseType"].value == "B2"
    assert found["licenseExpire"].value == "2029-08-31"  # 多个日期取"有效期至"那个
    # 证号 归到 licenseNo，不能抢走身份证号
    assert found["licenseNo"].value == "330102199003074562"


def test_split_blocks_label_alone_uses_block_below() -> None:
    schema = get_registry().get("vehicle")
    blocks = [
        _block("号牌号码", y=100, x=60),
        _block("浙A12345", y=130, x=60),
        _block("所有人 李四", y=190, x=60),
    ]
    found = ocr_service.split_blocks(blocks, schema)

    assert found["plateNo"].value == "浙A12345"
    assert found["ownerName"].value == "李四"


def test_split_blocks_ignores_text_without_anchor() -> None:
    schema = get_registry().get("driver")
    found = ocr_service.split_blocks([_block("中华人民共和国"), _block("请妥善保管")], schema)

    assert found == {}


def test_refine_extracts_id_from_noisy_text() -> None:
    assert ocr_service._refine("idCard", "身 份 证: 33010219900307456X (长期)") == "33010219900307456X"


def test_refine_normalizes_phone_and_plate() -> None:
    assert ocr_service._refine("phone", "138-0013-8000") == "13800138000"
    assert ocr_service._refine("plateNo", "浙 A·12345") == "浙A12345"


def test_refine_drops_unparsable_date() -> None:
    # 认不出日期就返回空串 → 该字段不会被填，交给人工补
    assert ocr_service._refine("licenseExpire", "长期有效") == ""


# --------------------------------------------------------------------------- #
# 服务层
# --------------------------------------------------------------------------- #
def test_process_rejects_unknown_form() -> None:
    with pytest.raises(ocr_service.OcrInputError):
        ocr_service.process(_png_bytes(), "not-a-form")


def test_process_reports_blurry_image(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocr_service, "detect_blocks", lambda data: [])

    with pytest.raises(ocr_service.OcrInputError) as error:
        ocr_service.process(_png_bytes(), "driver")

    assert "拍清楚" in str(error.value)


def test_process_fills_through_same_validators(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocr_service, "detect_blocks", lambda data: _driver_blocks())
    result = ocr_service.process(_png_bytes(), "driver")

    assert result.data.fields["driverName"] == "张三"
    assert result.data.engine == "ocr"
    assert result.blocks == 6
    assert result.avg_score > 0.9
    assert result.needs_confirm == []
    # 不提交、不落盘：OCR 只是"另一种填值方式"
    assert result.stored_path is None
    payload = result.data.model_dump()
    assert "submit" not in payload


def test_process_flags_low_confidence_blocks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocr_service, "detect_blocks", lambda data: _driver_blocks(score=0.42))
    result = ocr_service.process(_png_bytes(), "driver")

    flagged = {item["field"] for item in result.needs_confirm}
    assert "driverName" in flagged
    assert "建议人工核对" in result.data.message


def test_process_reports_rejected_value_for_manual_fix(monkeypatch: pytest.MonkeyPatch) -> None:
    blocks = _driver_blocks()
    blocks[3] = _block("准驾车型 Z9", y=240)  # 非法枚举值
    monkeypatch.setattr(ocr_service, "detect_blocks", lambda data: blocks)

    result = ocr_service.process(_png_bytes(), "driver")

    assert "licenseType" not in result.data.fields
    reasons = {item["field"]: item["reason"] for item in result.needs_confirm}
    assert "licenseType" in reasons
    assert "格式校验" in reasons["licenseType"]


def test_purge_expired_only_removes_old_files(tmp_path: Path) -> None:
    fresh = tmp_path / "fresh.png"
    stale = tmp_path / "stale.png"
    fresh.write_bytes(b"x")
    stale.write_bytes(b"x")
    old = time.time() - 10 * 86400
    os.utime(stale, (old, old))

    removed = ocr_service.purge_expired(days=7, root=str(tmp_path))

    assert removed == 1
    assert fresh.exists()
    assert not stale.exists()


# --------------------------------------------------------------------------- #
# 接口层
# --------------------------------------------------------------------------- #
@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def test_ocr_requires_internal_key(client: TestClient) -> None:
    resp = client.post(OCR, files={"file": ("id.png", _png_bytes(), "image/png")})
    assert resp.status_code in (401, 403)


def test_ocr_rejects_non_image(client: TestClient) -> None:
    resp = client.post(
        OCR,
        files={"file": ("a.txt", b"hello", "text/plain")},
        headers={"X-Assistant-Key": get_settings().internal_key},
    )
    assert resp.status_code == 400
    assert "jpg / png" in resp.json()["msg"]


def test_ocr_returns_fill_data(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocr_service, "detect_blocks", lambda data: _driver_blocks())

    resp = client.post(
        OCR,
        params={"formKey": "driver"},
        files={"file": ("id.png", _png_bytes(), "image/png")},
        headers={"X-Assistant-Key": get_settings().internal_key},
    )

    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["fields"]["driverName"] == "张三"
    assert body["needsConfirm"] == []
    assert body["ocr"]["blocks"] == 6
    assert body["ocr"]["stored"] is False
    # 与 /fill、/chat 同一套出参：missing/lowConfidence/rejected 都在
    for key in ("fields", "missing", "rejected", "lowConfidence", "engine", "elapsedMs"):
        assert key in body


def test_ocr_degrades_when_engine_missing(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(data: bytes):
        raise ocr_service.OcrUnavailable("rapidocr 未安装")

    monkeypatch.setattr(ocr_service, "detect_blocks", boom)

    resp = client.post(
        OCR,
        files={"file": ("id.png", _png_bytes(), "image/png")},
        headers={"X-Assistant-Key": get_settings().internal_key},
    )

    assert resp.status_code == 503
    assert resp.json()["data"]["degraded"] is True
    assert "手工录入" in resp.json()["msg"]
